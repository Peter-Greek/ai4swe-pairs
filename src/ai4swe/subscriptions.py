"""Subscription CLI transports. Models return data; CLI tools never implement task actions.

No credential is copied or read by this module. Installed clients own authentication.
The deliberately narrow model allowlist is a pilot, not a reproducible model-weight pin.
"""
from __future__ import annotations

import json
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .providers import ProviderError, Reply, action_schema
from .schema import Model, write_json

PROFILE = "subscription-calibration-v1"
REASONING_PROFILE = "subscription-reasoning-v1"
TARGETS = {
    "codex-subscription": ("terra", "gpt-6.1-terra", "openai-gpt-6.1"),
    "claude-subscription": ("haiku", "claude-haiku-5-5", "anthropic-claude-5.5"),
    "google-subscription": ("hydrogen", "gemini-4-hydrogen", "google-gemini-4"),
}
CATALOG = {
    **{mid: (provider, name, family) for provider, (mid, name, family) in TARGETS.items()},
    "luna": ("codex-subscription", "gpt-6-luna", "openai-gpt-6"),
    "sol": ("codex-subscription", "gpt-6.1-sol", "openai-gpt-6.1"),
    "opus": ("claude-subscription", "claude-opus-5-5", "anthropic-claude-5.5"),
    "argon": ("google-subscription", "gemini-4-argon", "google-gemini-4"),
}
MODEL_ORDER = ("luna", "sol", "haiku", "opus", "hydrogen", "argon")
EFFORTS = ("low", "medium", "high")
DENY = [f"{action}(*)" for action in
        ("command", "read_file", "write_file", "read_url", "execute_url", "mcp", "unsandboxed")]
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
CODE_MODE_DISABLED_WARNING = (
    "Code Mode is unavailable because code-mode host is disabled. Code mode will fail closed; "
    "enable `features.code_mode_host` and install `codex-code-mode-host`."
)


def models(effort="low"):
    return tuple(Model(mid, provider, name, family, base_url="https://subscription.invalid",
                       context=65536, effort=effort, revision="mutable-subscription-alias")
                 for provider, (mid, name, family) in TARGETS.items())


def reasoning_models(names=MODEL_ORDER, efforts=EFFORTS):
    if not names or len(set(names)) != len(names) or set(names) - CATALOG.keys():
        raise ValueError("Select unique model names from the subscription catalog")
    if not efforts or len(set(efforts)) != len(efforts) or set(efforts) - set(EFFORTS):
        raise ValueError("Select unique efforts from low, medium, high")
    return tuple(Model(f"{name}-{effort}", CATALOG[name][0], CATALOG[name][1], CATALOG[name][2],
                       base_url="https://subscription.invalid", context=65536, effort=effort,
                       revision="mutable-subscription-alias") for name in names for effort in efforts)


def executable(provider):
    home = Path.home()
    if provider == "codex-subscription":
        # The npm command can shadow a newer desktop runtime and receive an
        # older model catalog for the very same account. Prefer the running app's
        # binary, then its explicit PATH entry/single installed desktop binary.
        desktop = (home / "AppData/Local/OpenAI/Codex/bin").resolve()
        for value in (os.environ.get("CODEX_APP_RUNTIME_CLI_PATH"), shutil.which("codex.exe")):
            if not value:
                continue
            candidate = Path(value).resolve()
            if candidate.name.lower() == "codex.exe" and candidate.is_relative_to(desktop) and candidate.is_file():
                return candidate
        bundled = list(desktop.glob("*/codex.exe"))
        if len(bundled) == 1:
            return bundled[0].resolve()
        if len(bundled) > 1:
            raise ProviderError("Multiple desktop Codex runtimes; the active binary could not be identified")
        paths = list((home / "AppData/Roaming/npm/node_modules/@openai").glob("**/codex.exe"))
        if len(paths) != 1:
            raise ProviderError("Expected exactly one installed native Codex executable")
        path = paths[0]
    elif provider == "claude-subscription":
        path = home / "AppData/Roaming/npm/node_modules/@anthropic-ai/claude-code/bin/claude.exe"
    elif provider == "google-subscription":
        path = home / "AppData/Local/agy/bin/agy.exe"
    else:
        raise ProviderError("Not a subscription CLI provider")
    if not path.is_file():
        raise ProviderError(f"Subscription CLI is not installed: {provider}")
    return path.resolve()


def sha(path):
    import hashlib
    with Path(path).open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def safe_env():
    # Retain OS/runtime paths and the clients' normal account stores, never API keys,
    # proxy overrides, provider routing overrides, or inherited agent/session handles.
    keep = {"systemroot", "windir", "path", "pathext", "comspec", "temp", "tmp",
            "userprofile", "homedrive", "homepath", "appdata", "localappdata", "programdata",
            "programfiles", "programfiles(x86)", "number_of_processors", "processor_architecture"}
    env = {k: v for k, v in os.environ.items() if k.lower() in keep}
    env.update({"PYTHONIOENCODING": "utf-8", "NO_COLOR": "1", "CI": "1",
                "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1", "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1"})
    return env


def metadata_run(argv, timeout=20):
    try:
        result = subprocess.run([str(x) for x in argv], capture_output=True, text=True,
                                encoding="utf-8", errors="replace", timeout=timeout,
                                env=safe_env(), creationflags=NO_WINDOW)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ProviderError(f"CLI metadata probe failed ({type(exc).__name__}); no inference sent") from None
    if result.returncode:
        raise ProviderError("CLI metadata probe returned nonzero; no inference sent")
    return result.stdout


def codex_account(exe):
    """Read native account/quota RPCs only. Never create a thread or submit a turn."""
    process = subprocess.Popen([str(exe), "app-server", "--stdio"], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
                               encoding="utf-8", env=safe_env(), creationflags=NO_WINDOW)
    events = queue.Queue()

    def reader():
        for line in process.stdout:
            events.put(line)

    thread = threading.Thread(target=reader, daemon=True)
    thread.start()

    def send(value):
        process.stdin.write(json.dumps(value) + "\n")
        process.stdin.flush()

    answers = {}
    try:
        send({"id": 1, "method": "initialize", "params": {
            "clientInfo": {"name": "ai4swe-calibration", "version": "0.1.0"},
            "capabilities": {"experimentalApi": True}}})
        end = time.monotonic() + 20
        while time.monotonic() < end and len(answers) < 3:
            if process.poll() is not None:
                break
            try:
                data = json.loads(events.get(timeout=0.25))
            except queue.Empty:
                continue
            if data.get("error"):
                raise ProviderError("Codex account/quota metadata RPC failed")
            if data.get("id") == 1:
                send({"method": "initialized"})
                send({"id": 2, "method": "account/read", "params": {"refreshToken": False}})
                send({"id": 3, "method": "account/rateLimits/read"})
                send({"id": 4, "method": "model/list", "params": {"includeHidden": True, "limit": 100}})
            elif data.get("id") in (2, 3, 4):
                answers[data["id"]] = data.get("result", {})
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=5)
        thread.join(timeout=2)
        process.stdin.close()
        process.stdout.close()
    if len(answers) != 3:
        raise ProviderError("Codex subscription quota could not be verified; no inference sent")
    account = answers[2].get("account") or {}
    quota = answers[3].get("rateLimits") or {}
    # Do not persist email/account UUIDs, reset-credit IDs, or any auth material.
    return {"auth_type": account.get("type"), "plan": account.get("planType"),
            "quota": {k: quota.get(k) for k in ("primary", "secondary", "credits", "spendControlReached")},
            "available_models": [m.get("model") or m.get("id") for m in answers[4].get("data", [])]}


def check_codex_account(account, max_used_percent=80):
    if type(max_used_percent) is not int or not 80 <= max_used_percent <= 95:
        raise ProviderError("Codex quota ceiling must preserve at least 5% headroom")
    if account.get("auth_type") != "chatgpt" or account.get("plan") not in {"plus", "pro"}:
        raise ProviderError("Codex requires a verified personal ChatGPT subscription")
    q = account.get("quota") or {}
    credits = q.get("credits") or {}
    if credits.get("hasCredits") is not False or credits.get("unlimited") is not False:
        raise ProviderError("Codex paid credit overflow cannot be excluded; route blocked")
    if q.get("spendControlReached"):
        raise ProviderError("Codex spend control reached")
    for name in ("primary", "secondary"):
        used = (q.get(name) or {}).get("usedPercent")
        if isinstance(used, bool) or not isinstance(used, (int, float)) or not 0 <= used < max_used_percent:
            raise ProviderError(f"Codex reached its {max_used_percent}% quota ceiling or quota is unknown; route stopped")


def check_google_customizations():
    """Fail before launch if startup hooks/plugins/MCP could escape the tool deny rules."""
    home = Path.home()
    files = [home / ".gemini/config/hooks.json", home / ".agents/hooks.json",
             home / ".gemini/config/mcp_config.json"]
    for path in files:
        if path.exists() and path.read_text(encoding="utf-8-sig").strip() not in {"", "{}"}:
            raise ProviderError("Google global hooks/MCP configuration needs isolation; route blocked")
    for path in (home / ".gemini/antigravity-cli/plugins", home / ".gemini/extensions",
                 home / ".agents/plugins"):
        if path.exists() and any(path.iterdir()):
            raise ProviderError("Google global plugins need isolation; route blocked")


def identity(model):
    if os.environ.get('AI4SWE_SUBSCRIPTION_VM'):
        from .vm_clients import identity as vm_identity
        return vm_identity(model)
    exe = executable(model.provider)
    version = metadata_run([exe, "--version"]).strip()
    if model.provider == "codex-subscription":
        account = codex_account(exe)
        check_codex_account(account)
        if model.model not in account["available_models"]:
            raise ProviderError("Requested Codex model is absent from the account's native catalog; no fallback")
    elif model.provider == "claude-subscription":
        auth = json.loads(metadata_run([exe, "auth", "status"]))
        config = json.loads((Path.home() / ".claude.json").read_text(encoding="utf-8-sig"))
        user = config.get("oauthAccount") or {}
        if not (auth.get("loggedIn") is True and auth.get("authMethod") == "claude.ai"
                and auth.get("apiProvider") == "firstParty" and user.get("hasExtraUsageEnabled") is False
                and user.get("billingType") == "stripe_subscription"
                and config.get("cachedExtraUsageDisabledReason") == "org_level_disabled"):
            raise ProviderError("Claude subscription/disabled extra usage could not be verified")
        account = {"auth_type": "claude.ai", "extra_usage_enabled": False,
                   "extra_usage_disabled_reason": "org_level_disabled",
                   "profile_fetched_at": user.get("profileFetchedAt")}
    else:
        check_google_customizations()
        available = metadata_run([exe, "models"])
        if model.model + "-" + model.effort not in available:
            raise ProviderError("Requested Google model/effort is unavailable; no fallback")
        settings = Path.home() / ".gemini/antigravity-cli/settings.json"
        config = json.loads(settings.read_text(encoding="utf-8-sig")) if settings.exists() else {}
        if config.get("modelProvider") or config.get("customModelsConfig") or config.get("gcp"):
            raise ProviderError("Google custom/API/Cloud routing is configured; route blocked")
        account = {"route": "native signed-in account", "use_g1_credits_override": False,
                   "auth_verification": "catalog accessible; first response must confirm availability"}
    return {"provider": model.provider, "requested_model": model.model, "effort": model.effort,
            "executable": str(exe), "executable_sha256": sha(exe), "cli_version": version,
            "account": account, "tools": "disabled/denied", "billing": "subscription-only",
            "temperature_and_seed_control": False, "hard_output_token_limit": False,
            "model_revision": "mutable alias; no immutable weights/snapshot supplied by CLI"}


def validate_profile(model, permit):
    from .safety import SafetyError
    if sys.platform != "win32":
        raise SafetyError("Subscription CLI resource containment has only been enabled on Windows")
    expanded = permit.get("profile") == REASONING_PROFILE
    allowed = {(p, n) for p, n, _ in CATALOG.values()} if expanded else {(p, t[1]) for p, t in TARGETS.items()}
    if ((model.provider, model.model) not in allowed or model.effort not in (EFFORTS if expanded else ("low", "medium"))
            or model.key_env or model.base_url != "https://subscription.invalid"
            or model.input_usd_per_million is not None or model.output_usd_per_million is not None
            or permit.get("billing") != "subscription-only"):
        raise SafetyError("Subscription calibration only permits the pinned account/model routes; no API fallback")
    if expanded and permit.get("isolation_profile") != "stateless-cli-v1":
        raise SafetyError("Reasoning studies require the stateless CLI isolation profile")
    frozen = permit.get("cli_identities", {}).get(model.id) or {}
    if frozen.get('transport') == 'vm':
        from .vm_clients import validate
        validate(model, permit)
        return
    exe = executable(model.provider)
    if frozen.get("executable") != str(exe) or frozen.get("executable_sha256") != sha(exe):
        raise SafetyError("Subscription CLI changed after arming")
    import psutil
    if psutil.virtual_memory().available < 8 * 1024**3:
        raise SafetyError("Less than 8 GiB free RAM; subscription calibration stopped")
    if shutil.disk_usage(Path(permit["cli_runs"]).parent).free < 20 * 1024**3:
        raise SafetyError("Less than 20 GiB free disk; subscription calibration stopped")


def command(model, exe, prompt, folder, max_output, system="Return the next benchmark action as JSON.", strict=False,
            response_schema=None):
    """Return argv/stdin. Never build a shell command from model or task text."""
    if model.provider == "claude-subscription":
        argv = [str(exe), "--print", "--model", model.model, "--effort", model.effort,
                "--safe-mode", "--restricted", "--tools", "", "--strict-mcp-config",
                "--mcp-config", '{"mcpServers":{}}', "--permission-mode", "default",
                "--permission-prompts", "none", "--no-session-persistence", "--output-format", "json",
                "--max-turns", "1", "--setting-sources", "", "--settings", '{"autoMemoryEnabled":false}',
                "--system-prompt-snapshot", "off", "--system-prompt", system]
        if response_schema is not None:
            argv += ['--json-schema', json.dumps(response_schema)]
            argv[argv.index('--system-prompt') + 1] += ('\nThe available StructuredOutput tool is an in-memory '
                'JSON formatter, not an execution tool. Call it directly to return the requested object. '
                'All file and test operations remain external JSON requests.')
            argv[argv.index('--max-turns') + 1] = '2'
            argv[argv.index('--output-format') + 1] = 'stream-json'
            argv += ['--verbose']
        return argv, prompt
    if model.provider == "codex-subscription":
        argv = [str(exe), "exec", "--model", model.model, "--ignore-user-config", "--ignore-rules",
                "--sandbox", "read-only", "--ephemeral", "--skip-git-repo-check", "--json", "--color", "never"]
        config = {"model_reasoning_effort": model.effort, "model_reasoning_summary": "none",
                  "web_search": "disabled", "approval_policy": "never", "project_doc_max_bytes": 0,
                  "apps._default.enabled": False, "memories.generate_memories": False,
                  "memories.use_memories": False, "history.persistence": "none"}
        for feature in ("shell_tool", "multi_agent", "view_image", "image_generation", "apps", "hooks",
                        "plugins", "remote_plugin", "browser_use", "browser_use_external", "in_app_browser",
                        "code_mode", "code_mode_host", "skill_search", "skill_mcp_dependency_install", "tool_suggest",
                        "memories", "external_agent_memory_import", "guardian_conversation_history_tools",
                        "guardian_native_multi_agent_history", "analytics_plan_history"):
            config["features." + feature] = False
        for key, value in config.items():
            argv += ["-c", key + "=" + json.dumps(value)]
        if response_schema is not None:
            write_json(folder / 'response-schema.json', response_schema)
            argv += ['--output-schema', str(folder / 'response-schema.json')]
        return argv + ["-"], prompt
    settings = {"permissions": {"allow": [], "ask": [], "deny": DENY}, "toolPermission": "strict",
                "agentMode": "",
                "allowNonWorkspaceAccess": False, "useG1Credits": False, "notifications": False,
                "statusLine": False, "title": False, "runningLightSpeed": "off", "historySize": 0}
    # Deny rules remain effective when slash expansion is disabled; plan mode alone does not.
    argv = [str(exe), "--model", model.model + "-" + model.effort, "--effort", model.effort,
            "--settings", json.dumps(settings), "--disable-slash-commands",
            "--output-format", "json", "--print", prompt]
    if strict:
        # Exactly one user message, then EOF. No resume and no persistent stream.
        argv = argv[:-4] + ["--input-format", "stream-json", "--output-format", "stream-json"]
        if response_schema is not None:
            argv += ['--json-schema', json.dumps(response_schema)]
        return argv, json.dumps({"event": "user", "message": {"content": prompt}}, ensure_ascii=False) + "\n"
    if len(subprocess.list2cmdline(argv)) > 28000:
        raise ProviderError("Google CLI prompt exceeds the safe Windows argument bound")
    return argv, ""


def claude_stream_result(stdout, response_schema=None):
    events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
    starts = [e for e in events if e.get('type') == 'system' and e.get('subtype') == 'init']
    results = [e for e in events if e.get('type') == 'result']
    if len(starts) != 1 or len(results) != 1 or events[-1] != results[0]:
        raise ProviderError('Claude image stream must contain one init and one terminal result')
    expected_tools = ['StructuredOutput'] if response_schema is not None else []
    if starts[0].get('tools') != expected_tools or starts[0].get('mcp_servers'):
        raise ProviderError('Claude image stream advertised native tools/MCP; stopped')
    formatting_calls, formatting_results, enforcement = [], [], []
    for index, event in enumerate(events):
        kind = event.get('type')
        if (kind == 'system' and event.get('subtype') == 'ui_invalidate'
                and event.get('event') == 'ui.render'
                and index < events.index(starts[0])
                and set(event) == {'type', 'subtype', 'event', 'uuid', 'session_id'}):
            continue  # Exact installed-client UI metadata, only before initialization.
        if (kind == 'system' and event.get('subtype') == 'thinking_tokens'
                and events.index(starts[0]) < index < events.index(results[0])
                and set(event) == {'type', 'subtype', 'estimated_tokens', 'estimated_tokens_delta', 'uuid', 'session_id'}
                and all(type(event[k]) is int and event[k] >= 0 for k in ('estimated_tokens', 'estimated_tokens_delta'))):
            continue  # Progress estimates never replace the final native usage counters.
        if kind == 'system' and event.get('subtype') == 'init' or kind in {'result', 'rate_limit_event'}:
            continue
        if kind in {'assistant', 'user'}:
            content = (event.get('message') or {}).get('content') or []
            if response_schema is not None and isinstance(content, list):
                for block in content:
                    if not isinstance(block, dict):
                        raise ProviderError('Malformed Claude structured content')
                    if (kind == 'assistant' and block.get('type') == 'tool_use'
                            and block.get('name') == 'StructuredOutput'
                            and isinstance(block.get('id'), str) and 0 < len(block['id']) <= 256
                            and isinstance(block.get('input'), dict)):
                        formatting_calls.append(block)
                    elif (kind == 'user' and block.get('type') == 'tool_result'
                            and block.get('content') == 'Structured output provided successfully'
                            and not block.get('is_error')):
                        formatting_results.append(block)
                    elif (kind == 'user' and block == {'type': 'text', 'text':
                            '[structured-output-enforce] You MUST call the StructuredOutput tool to complete this request. Call this tool now.'}
                            and not formatting_calls):
                        enforcement.append(block)
                    elif kind != 'assistant' or block.get('type') not in {'text', 'thinking', 'redacted_thinking'}:
                        raise ProviderError('Claude structured stream attempted a non-formatting tool/event')
                continue
            if isinstance(content, list) and all(isinstance(b, dict) and b.get('type') in {'text', 'thinking', 'redacted_thinking', 'image'} for b in content):
                continue
        raise ProviderError('Unexpected native Claude image stream tool/event; stopped')
    if response_schema is not None:
        if (len(formatting_calls) != 1 or len(formatting_results) != 1
                or formatting_results[0].get('tool_use_id') != formatting_calls[0]['id']
                or results[0].get('structured_output') != formatting_calls[0]['input']
                or len(enforcement) > 1 or results[0].get('num_turns') != 2 + len(enforcement)):
            raise ProviderError('Claude requires exactly one attested, in-memory formatting call')
    return results[0]


def claude_usage_limit(stdout):
    """Return the reset text only for Claude's proven zero-usage usage-limit refusal, else None.

    Matches the exact shape observed on Dec 3, 2026: one JSON result with HTTP 429 `usage_limit_reached`,
    no model usage, zero counters, zero cost, no denials and one turn. Any other shape returns None and
    keeps the conservative unknown-usage stop.
    """
    try:
        data = json.loads(stdout)
    except (TypeError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    usage = data.get('usage')
    counters = ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens', 'output_tokens')
    if not (data.get('type') == 'result' and data.get('is_error') is True and data.get('api_error_status') == 429
            and data.get('api_error') == 'usage_limit_reached' and data.get('api_error_type') == 'rate_limit_error'
            and data.get('api_error_origin') == 'first_party' and data.get('terminal_reason') == 'api_error'
            and data.get('modelUsage') == {} and data.get('permission_denials') == []
            and data.get('num_turns') == 1 and data.get('total_cost_usd') == 0
            and isinstance(usage, dict) and all(type(usage.get(k)) is int and usage[k] == 0 for k in counters)):
        return None
    text = data.get('result')
    if not isinstance(text, str) or not text.startswith("You've hit your ") or 'limit' not in text or len(text) > 300:
        return None
    return text


def terminal_usage(provider, stdout, requested_model, effort):
    """Recover accounting only. This never authorizes a failed response or tool event."""
    try:
        try:
            data = json.loads(stdout)
        except json.JSONDecodeError:
            data = None
        if provider == 'claude-subscription':
            if data is None:
                events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
                results = [e for e in events if e.get('type') == 'result']
                if len(results) != 1 or events[-1] != results[0]:
                    return None
                data = results[0]
            if data.get('type') != 'result' or set(data.get('modelUsage', {})) != {requested_model}:
                return None
            usage = data['usage']
            counts = [usage[k] for k in ('input_tokens', 'cache_creation_input_tokens', 'cache_read_input_tokens', 'output_tokens')]
            model_counts = data['modelUsage'][requested_model]
            if counts != [model_counts[k] for k in ('inputTokens', 'cacheCreationInputTokens', 'cacheReadInputTokens', 'outputTokens')]:
                return None
            if any(type(n) is not int or n < 0 for n in counts):
                return None
            return sum(counts[:3]), counts[3]
        events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        if provider == 'codex-subscription':
            if (sum(e.get('type') == 'thread.started' for e in events) != 1
                    or sum(e.get('type') == 'turn.started' for e in events) != 1
                    or sum(e.get('type') == 'turn.completed' for e in events) != 1
                    or events[-1].get('type') != 'turn.completed'):
                return None
            usage = events[-1]['usage']
        elif provider == 'google-subscription':
            starts = [e for e in events if e.get('event') == 'init']
            results = [e for e in events if e.get('event') == 'result']
            if (len(starts) != 1 or len(results) != 1 or events[-1] != results[0]
                    or starts[0].get('init', {}).get('model') != requested_model + '-' + effort):
                return None
            usage = results[0]['result']['usage']
        else:
            return None
        counts = (usage['input_tokens'], usage['output_tokens'])
        if any(type(n) is not int or n < 0 for n in counts):
            return None
        if provider == 'google-subscription':
            cached = usage.get('cache_read_tokens', 0)
            if type(cached) is not int or cached < 0:
                return None
            counts = (counts[0] + cached, counts[1])
        return counts if all(type(n) is int and n >= 0 for n in counts) else None
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        return None


def parse_reply(provider, stdout, requested_model, effort, strict=False, response_schema=None,
                recoverable_extra_turn=False):
    """Validate one native reply. `recoverable_extra_turn` is set by an opted-in caller only when the
    Claude argv disabled every native tool; a 2-turn reply is then charged but marked as a protocol
    violation instead of stopping the workflow."""
    if provider == "codex-subscription":
        events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        turn_started = False
        startup_warning = ""
        for event in events:
            if event.get("type") == "turn.started":
                turn_started = True
            item = event.get("item")
            if not item or item.get("type") in {"agent_message", "reasoning"}:
                continue
            # Newer clients emit this diagnostic before the model turn because
            # this profile deliberately removes their code-execution host. It
            # is not a tool call. Accept only the exact pre-turn diagnostic;
            # generic errors and the same message during execution still stop.
            if (not turn_started and not startup_warning and event.get("type") == "item.completed"
                    and item.get("type") == "error" and item.get("message") == CODE_MODE_DISABLED_WARNING):
                startup_warning = CODE_MODE_DISABLED_WARNING
                continue
            raise ProviderError("Unexpected native Codex tool/error event; calibration stopped")
        if any(e.get("type") in {"error", "turn.failed"} for e in events):
            raise ProviderError("Codex turn failed; no fallback/retry")
        usage = next((e.get("usage", {}) for e in reversed(events) if e.get("type") == "turn.completed"), {})
        texts = [e.get("item", {}).get("text", "") for e in events
                 if e.get("type") == "item.completed" and e.get("item", {}).get("type") == "agent_message"]
        if response_schema is not None:
            if (sum(e.get('type') == 'thread.started' for e in events) != 1
                    or sum(e.get('type') == 'turn.started' for e in events) != 1
                    or sum(e.get('type') == 'turn.completed' for e in events) != 1
                    or not texts or events[-1].get('type') != 'turn.completed'):
                raise ProviderError('Structured Codex requires one terminal native turn')
            text = texts[-1]  # Native schema constrains the final answer; prior commentary is not an action.
        else:
            text = ''.join(texts)
        session = next((e.get("thread_id", "") for e in events if e.get("type") == "thread.started"), "")
        return Reply(text, usage.get("input_tokens"), usage.get("output_tokens"), usage.get("cached_input_tokens"),
                     # Codex exec JSON does not attest the resolved model; leave it missing.
                     request_id=session, requested_model=requested_model, effort=effort, transport=provider,
                     native_turns=1,
                     transport_warning=startup_warning)
    if provider == "google-subscription" and strict:
        events = [json.loads(line) for line in stdout.splitlines() if line.strip()]
        starts = [e for e in events if e.get("event") == "init"]
        results = [e for e in events if e.get("event") == "result"]
        if len(starts) != 1 or len(results) != 1 or events[-1] != results[0]:
            raise ProviderError("Google stream must contain one fresh session and one terminal turn")
        for event in events:
            if event.get("event") not in {"init", "step_update", "result"}:
                raise ProviderError("Unexpected Google stream event; stopped")
            if event.get("event") == "step_update":
                step = event.get("step_update") or {}
                allowed_steps = {"user_input", "agent_response", "checkpoint", "thinking", "reasoning"}
                if response_schema is not None:
                    allowed_steps.add('finish')
                if (step.get("step_type") not in allowed_steps
                        or step.get("tool_info") or step.get("subagent_info") or step.get("error")):
                    raise ProviderError("Google attempted a native tool, agent or unknown step; stopped")
        echoed = starts[0].get("init", {}).get("model")
        if echoed != requested_model + "-" + effort:
            raise ProviderError("Google stream model selection differs from the frozen configuration")
        data = results[0]["result"]
        if response_schema is not None:
            completed = [e['step_update'] for e in events if e.get('event') == 'step_update'
                         and e['step_update'].get('state') == 'DONE']
            if (data.get('json_schema') != response_schema or data.get('num_turns') not in {1, 2}
                    or sum(s.get('step_type') == 'agent_response' for s in completed) != data['num_turns']
                    or sum(s.get('step_type') == 'user_input' for s in completed) != data['num_turns']
                    or any(e['step_update'].get('conversation_id') != starts[0].get('conversation_id')
                           for e in events if e.get('event') == 'step_update')):
                raise ProviderError('Google structured formatting stream was not attested/bounded')
    elif provider == 'claude-subscription' and response_schema is not None:
        data = claude_stream_result(stdout, response_schema)
    else:
        try:
            data = json.loads(stdout)
        except json.JSONDecodeError:
            if provider != 'claude-subscription' or not strict:
                raise
            data = claude_stream_result(stdout)
    if data.get("is_error") or data.get("error") or data.get("subtype", "success") != "success":
        raise ProviderError(f"{provider} returned a soft failure; no fallback/retry")
    usage = data.get("usage") or {}
    if response_schema is not None:
        structured = data.get('structured_output')
        if not isinstance(structured, dict):
            raise ProviderError('Native structured-output attestation missing; no action executed')
        response = json.dumps(structured, separators=(',', ':'), ensure_ascii=False)
    else:
        response = data.get('result', '') if provider == 'claude-subscription' else data.get('response', data.get('result', ''))
    if provider == "claude-subscription":
        violation = ""
        server_tools = usage.get('server_tool_use') or {}
        subagents = data.get('subagent_stats') or {}
        if (recoverable_extra_turn and strict and response_schema is None and data.get('num_turns') == 2
                and data.get('permission_denials') == [] and data.get('is_error') is False
                and data.get('subtype') == 'success' and isinstance(server_tools, dict)
                and all(v == 0 for v in server_tools.values()) and subagents.get('spawned', 0) == 0):
            # Tools were disabled in argv, nothing was denied and nothing ran: the reply is charged,
            # but its action is not accepted (the engine asks for a valid action instead).
            violation = 'claude-extra-native-turn'
        elif ((response_schema is None and data.get('num_turns') != 1)
                or (response_schema is not None and data.get('num_turns') not in {2, 3})
                or data.get("permission_denials")):
            raise ProviderError("Claude attempted extra native turns/tools; calibration stopped")
        model_usage = data.get("modelUsage") or {}
        if set(model_usage) != {requested_model}:
            raise ProviderError("Claude reported an unexpected/secondary model; stopped")
        inp = usage.get("input_tokens")
        if inp is not None:
            inp += usage.get("cache_creation_input_tokens", 0) + usage.get("cache_read_input_tokens", 0)
        return Reply(response, inp, usage.get("output_tokens"), usage.get("cache_read_input_tokens"),
                     model=requested_model, request_id=data.get("session_id", ""),
                     native_service_seconds=data.get("duration_api_ms", 0) / 1000,
                     native_turns=data.get('num_turns'),
                     requested_model=requested_model, effort=effort, transport=provider,
                     protocol_violation=violation)
    if data.get("status") != "SUCCESS" or data.get("num_turns") not in ({1, 2} if response_schema is not None else {1}):
        raise ProviderError("Google native turn failed or attempted extra turns/tools; stopped without resubmission")
    inp, cached = usage.get('input_tokens'), usage.get('cache_read_tokens', 0)
    if inp is not None:
        if type(inp) is not int or inp < 0 or type(cached) is not int or cached < 0:
            raise ProviderError('Invalid Google cache counter')
        inp += cached  # The native CLI's input_tokens excludes cache reads (unlike Codex).
    return Reply(response, inp,
                 usage.get("output_tokens"), usage.get("cache_read_tokens"), model=data.get("model", ""),
                 native_turn_seconds=data.get("duration_seconds"),
                 native_turns=data.get('num_turns'),
                 native_input_tokens=usage.get('input_tokens'),
                 request_id=data.get("conversation_id", ""), requested_model=requested_model,
                 effort=effort, transport=provider)


def complete(model, messages, max_output, timeout):
    if os.environ.get('AI4SWE_SUBSCRIPTION_VM'):
        from .vm_clients import complete as vm_complete
        return vm_complete(model, messages, max_output, timeout)
    from .isolation import invocation
    with invocation(model.provider) as launch:
        return _complete(model, messages, max_output, timeout, launch)


def _complete(model, messages, max_output, timeout, launch):
    from .safety import PERMIT_ENV
    from .sandbox import start_guarded
    deadline = time.monotonic() + min(timeout, 600)
    permit = json.loads(Path(os.environ[PERMIT_ENV]).read_text(encoding="utf-8"))
    fresh = identity(model)  # Recheck subscription routing/quota before every submission.
    if fresh["executable_sha256"] != permit["cli_identities"][model.id]["executable_sha256"]:
        raise ProviderError("CLI changed after arming")
    folder = Path(permit["cli_runs"]) / (model.id + "-" + uuid.uuid4().hex)
    folder.mkdir(parents=True, exist_ok=False)
    transport = ("You are a text-only participant in a controlled benchmark. CLI tools are disabled/denied. "
              "Respond with exactly ONE JSON action for the FINAL turn below, no Markdown or commentary. "
              "Tool actions are JSON DATA for the controller; never call the CLI's native tools. "
              "files.write and code.test are permitted JSON actions, executed only by our isolated controller. "
              f"Keep your output below {max_output} tokens. Seed/temperature are not controllable on this transport.\n")
    packet = {"conversation": messages}
    try:
        packet["next_action_schema"] = action_schema(messages)
    except (ValueError, KeyError, IndexError):
        pass  # Simple startup smoke has no task/tool packet.
    prompt = transport + json.dumps(packet, ensure_ascii=False)
    argv, stdin = command(model, fresh["executable"], prompt, folder, max_output,
                          messages[0]["content"] + "\n" + transport,
                          strict=permit.get("profile") == REASONING_PROFILE)
    write_json(folder / "request.json", {"messages": messages, "requested_output_tokens": max_output,
                                       "identity": fresh, "tools": "disabled/denied",
                                       "isolation_profile": launch["profile"], "isolation": launch["controls"]})
    stdout_path, stderr_path = folder / "stdout.json", folder / "stderr.txt"
    process = None
    job = None
    try:
        with stdout_path.open("wb") as out, stderr_path.open("wb") as err:
            # Worker waits for its packet on stdin. Job assignment precedes CLI startup.
            process, job = start_guarded([sys.executable, "-m", "ai4swe.subscription_worker"],
                                       stdin=subprocess.PIPE, stdout=out, stderr=err,
                                       env={**safe_env(), "PYTHONPATH": str(Path(__file__).parent.parent)},
                                       creationflags=NO_WINDOW, memory_bytes=2 * 1024**3,
                                       active_processes=6, cpu_rate=1500)
            packet = json.dumps({"argv": argv, "stdin": stdin, "cwd": str(launch["cwd"]), "env": launch["env"]}).encode()
            process.stdin.write(packet)
            process.stdin.close()
            while process.poll() is None:
                if (time.monotonic() >= deadline or Path(permit["stop_file"]).exists()
                        or stdout_path.stat().st_size + stderr_path.stat().st_size > 2_000_000):
                    raise ProviderError("CLI deadline/stop/output bound reached; delivery/usage unknown, no retry")
                time.sleep(0.1)
        if process.returncode:
            raise ProviderError(f"Subscription CLI exited {process.returncode}; see bounded private evidence; no retry")
        return parse_reply(model.provider, stdout_path.read_text(encoding="utf-8"), model.model, model.effort,
                           strict=permit.get("profile") == REASONING_PROFILE)
    finally:
        if job:
            job.close()  # Kills every owned descendant, including a hung native client.
        if process is not None and process.poll() is None:
            process.kill()
            process.wait(timeout=5)
