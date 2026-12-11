from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

from .safety import begin_inference, finish_inference
from .schema import Model


class ProviderError(RuntimeError):
    def __init__(self, message, *, native_usage=None, delivery=None):
        super().__init__(message)
        self.native_usage = native_usage
        self.delivery = delivery


class UsageLimitReached(ProviderError):
    """A proven zero-usage subscription usage-limit refusal (Claude HTTP 429 `usage_limit_reached`).

    Raised only when the run's permit opts in to provider pauses. The full call reservation stays
    charged to the model, the global unknown-usage flag is not set, and the provider is paused for the
    rest of the run. Every other refusal shape keeps the conservative unknown-usage stop.
    """
    def __init__(self, message, *, provider, detail):
        super().__init__(message, native_usage=None, delivery='refused-usage-limit')
        self.provider = provider
        self.detail = detail


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ProviderError("model endpoint redirects are disabled")


def action_schema(messages):
    """Constrain local decoding to the current role and task's available tools."""
    system = messages[0]["content"]
    leader = "You are the leader." in system
    worker = "You are the worker." in system
    tools = json.loads(messages[1]["content"])["tools"]

    def obj(properties):
        return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}

    options = []
    if leader:
        options.append(obj({"type": {"const": "delegate"}, "instruction": {"type": "string"}}))
    else:
        for name, arguments in tools.items():
            props = {k: {"type": "string", **({"enum": v} if isinstance(v, list) else {})} for k, v in arguments.items()}
            options.append(obj({"type": {"const": "tool"}, "name": {"const": name}, "arguments": obj(props)}))
    options.append(obj({"type": {"const": "report" if worker else "done"}, "summary": {"type": "string"}}))
    return {"oneOf": options}


def request_json(url, payload=None, headers=None, timeout=10):
    request = urllib.request.Request(url, data=None if payload is None else json.dumps(payload).encode(),
                                     headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.build_opener(NoRedirect, urllib.request.ProxyHandler({})).open(request, timeout=max(0.01, timeout)) as response:
            raw = response.read(8_000_001)
            if len(raw) > 8_000_000:
                raise ProviderError("provider response exceeded 8 MB")
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        # Deliberately omit response bodies/headers; gateways may echo credentials.
        raise ProviderError(f"provider HTTP {exc.code}; delivery/spend may be unknown; no automatic retry") from None
    except (OSError, ValueError) as exc:
        raise ProviderError(f"provider transport/JSON failure ({type(exc).__name__}); no automatic retry") from None


@dataclass
class Reply:
    text: str
    input_tokens: int | None
    output_tokens: int | None
    cache_tokens: int | None = None
    seconds: float = 0
    model: str = ""
    request_id: str = ""
    load_seconds: float | None = None
    estimated_usd: float | None = None
    actual_usd: float | None = None
    native_service_seconds: float | None = None
    native_turn_seconds: float | None = None
    native_turns: int | None = None
    native_input_tokens: int | None = None
    requested_model: str = ""
    effort: str | None = None
    transport: str = ""
    transport_warning: str = ""
    # Set only for an opted-in, charged reply whose action must not be executed (for example a
    # tool-disabled Claude reply that took 2 native turns). The engine logs a protocol error.
    protocol_violation: str = ""


class Provider:
    def __init__(self, model: Model):
        self.spec = model

    def identity(self):
        m = self.spec
        if m.provider.endswith("-subscription"):
            from .subscriptions import identity
            return identity(m)
        if m.provider == "ollama":
            tags = request_json(m.base_url.rstrip("/") + "/api/tags")
            match = next((x for x in tags.get("models", []) if x["name"] == m.model), None)
            if not match:
                raise ProviderError(f"Ollama model not installed: {m.model}")
            if m.revision and not match.get("digest", "").startswith(m.revision):
                raise ProviderError(f"model digest changed: {m.id}")
            info = request_json(m.base_url.rstrip("/") + "/api/show", {"model": m.model})
            return {"installed": match, "details": info.get("details"), "model_info": info.get("model_info"),
                    "capabilities": info.get("capabilities"), "parameters": info.get("parameters")}
        if not m.key_env or not os.environ.get(m.key_env):
            raise ProviderError(f"set {m.key_env or 'key_env in config'} for {m.id}")
        return {"provider": m.provider, "requested_model": m.model, "declared_revision": m.revision,
                "credential_present": True, "availability": "not probed; first inference may fail"}

    def complete(self, messages, max_output, timeout, seed) -> Reply:
        m = self.spec
        start = time.monotonic()
        headers = {}
        if m.key_env:
            key = os.environ.get(m.key_env)
            if not key:
                raise ProviderError(f"missing environment variable {m.key_env}")
            headers["Authorization"] = "Bearer " + key
        remaining = begin_inference(m, max_output)
        try:
            reply = self._complete(messages, max_output, min(timeout, remaining), seed, headers)
            for n in (reply.input_tokens, reply.output_tokens, reply.cache_tokens):
                if n is not None and (isinstance(n, bool) or not isinstance(n, int) or n < 0):
                    raise ProviderError("invalid native token counter")
        except BaseException as exc:
            usage = getattr(exc, 'native_usage', None)
            if isinstance(exc, UsageLimitReached):
                finish_inference(usage_limit={'provider': exc.provider, 'model_id': m.id, 'detail': exc.detail})
            elif (isinstance(usage, tuple) and len(usage) == 2
                    and all(type(n) is int and n >= 0 for n in usage)):
                finish_inference(*usage)  # A rejected action can still have terminal native accounting.
            else:
                finish_inference()  # Uncertain delivery is recorded and never retried.
            raise
        finish_inference(reply.input_tokens, reply.output_tokens)
        reply.seconds = time.monotonic() - start
        if (reply.input_tokens is not None and reply.output_tokens is not None
                and m.input_usd_per_million is not None and m.output_usd_per_million is not None):
            reply.estimated_usd = (reply.input_tokens * m.input_usd_per_million
                                   + reply.output_tokens * m.output_usd_per_million) / 1e6
        return reply

    def _complete(self, messages, max_output, timeout, seed, headers):
        m = self.spec
        if m.provider.endswith("-subscription"):
            from .subscriptions import complete
            return complete(m, messages, max_output, timeout)
        if m.provider == "ollama":
            payload = {"model": m.model, "messages": messages, "stream": False, "format": action_schema(messages),
                       "keep_alive": 0, "options": {"temperature": m.temperature, "num_ctx": m.context,
                                                      "num_predict": max_output, "seed": seed}}
            if m.think is not None:
                payload["think"] = m.think
            data = request_json(m.base_url.rstrip("/") + "/api/chat", payload, headers, timeout)
            reply = Reply(data.get("message", {}).get("content", ""), data.get("prompt_eval_count"),
                          data.get("eval_count"), data.get("prompt_eval_cached_count"),
                          model=data.get("model", ""), load_seconds=data.get("load_duration", 0) / 1e9)
        elif m.provider == "openai":
            # Responses API: no implicit server-side conversation or SDK retries.
            data = request_json(m.base_url.rstrip("/") + "/responses",
                                {"model": m.model, "input": messages, "max_output_tokens": max_output,
                                 "store": False}, headers, timeout)
            text = "".join(c.get("text", "") for item in data.get("output", [])
                           if item.get("type") == "message" for c in item.get("content", [])
                           if c.get("type") == "output_text")
            usage = data.get("usage") or {}
            reply = Reply(text, usage.get("input_tokens"), usage.get("output_tokens"),
                          (usage.get("input_tokens_details") or {}).get("cached_tokens"),
                          model=data.get("model", ""), request_id=data.get("id", ""))
        elif m.provider == "anthropic":
            key = os.environ.get(m.key_env, "")
            data = request_json(m.base_url.rstrip("/") + "/messages",
                                {"model": m.model, "system": messages[0]["content"],
                                 "messages": messages[1:], "max_tokens": max_output,
                                 "temperature": m.temperature},
                                {"x-api-key": key, "anthropic-version": "2023-06-01"}, timeout)
            usage = data.get("usage") or {}
            count = usage.get("input_tokens")
            if count is not None:
                count += usage.get("cache_creation_input_tokens", 0) + usage.get("cache_read_input_tokens", 0)
            reply = Reply("".join(x.get("text", "") for x in data.get("content", []) if x.get("type") == "text"),
                          count, usage.get("output_tokens"), usage.get("cache_read_input_tokens"),
                          model=data.get("model", ""), request_id=data.get("id", ""))
        else:
            raise ProviderError("scripted providers must be supplied explicitly by the synthetic demo")
        return reply
