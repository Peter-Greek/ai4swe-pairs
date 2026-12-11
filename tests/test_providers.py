import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from ai4swe import prompts
from ai4swe.providers import Provider, ProviderError, action_schema, request_json
from ai4swe.schema import Model


@pytest.mark.parametrize("provider,data,expected", [
    ("ollama", {"model": "test", "message": {"content": '{"type":"done","summary":"ok"}'},
                "prompt_eval_count": 11, "eval_count": 7, "prompt_eval_cached_count": 4}, (11, 7, 4)),
    ("openai", {"id": "resp_test", "model": "test", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": '{"type":"done","summary":"ok"}'}]}],
                "usage": {"input_tokens": 11, "output_tokens": 7, "input_tokens_details": {"cached_tokens": 4}}}, (11, 7, 4)),
    ("anthropic", {"id": "msg_test", "model": "test", "content": [{"type": "text", "text": '{"type":"done","summary":"ok"}'}],
                   "usage": {"input_tokens": 11, "output_tokens": 7, "cache_creation_input_tokens": 2,
                             "cache_read_input_tokens": 4}}, (17, 7, 4)),
])
def test_real_wire_protocol_and_native_usage(provider, data, expected, monkeypatch):
    # This test's server returns fixed local JSON; it never contacts an LLM.
    monkeypatch.setattr("ai4swe.providers.begin_inference", lambda *args: 60)
    monkeypatch.setattr("ai4swe.providers.finish_inference", lambda *args: None)
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            requests.append((self.path, json.loads(self.rfile.read(int(self.headers["Content-Length"]))), dict(self.headers)))
            payload = json.dumps(data).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setenv("AI4SWE_TEST_KEY", "synthetic-key-never-a-real-secret")
    model = Model("test", provider, "test", "test", base_url=f"http://127.0.0.1:{server.server_port}",
                  key_env="AI4SWE_TEST_KEY" if provider != "ollama" else "",
                  input_usd_per_million=1, output_usd_per_million=2)
    try:
        reply = Provider(model).complete([{"role": "system", "content": "JSON"},
                                          {"role": "user", "content": '{"tools":{"code.test":{}}}'}], 128, 5, 42)
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)
    assert (reply.input_tokens, reply.output_tokens, reply.cache_tokens) == expected
    assert reply.actual_usd is None
    assert reply.estimated_usd == (expected[0] + expected[1] * 2) / 1e6
    assert len(requests) == 1
    path, payload, headers = requests[0]
    assert path == {"ollama": "/api/chat", "openai": "/responses", "anthropic": "/messages"}[provider]
    if provider == "openai":
        assert payload["store"] is False and payload["max_output_tokens"] == 128
    elif provider == "anthropic":
        assert payload["system"] == "JSON"
        assert len(payload["messages"]) == 1
    else:
        assert payload["options"]["num_predict"] == 128
        assert payload["stream"] is False
        assert "oneOf" in payload["format"]


def test_decoding_schema_matches_role_and_task_tools():
    messages = [{"role": "system", "content": prompts.LEADER},
                {"role": "user", "content": '{"tools":{"files.read":{"path":"relative path"}}}'}]
    leader = action_schema(messages)
    assert {o["properties"]["type"]["const"] for o in leader["oneOf"]} == {"delegate", "done"}
    messages[0]["content"] = prompts.WORKER
    worker = action_schema(messages)
    assert {o["properties"]["type"]["const"] for o in worker["oneOf"]} == {"tool", "report"}
    assert worker["oneOf"][0]["properties"]["name"]["const"] == "files.read"


def test_transport_error_does_not_echo_url_credentials_or_response_body():
    with pytest.raises(ProviderError, match="no automatic retry"):
        request_json("http://127.0.0.1:1", timeout=0.1)


def test_missing_hosted_key_fails_before_request(monkeypatch):
    monkeypatch.delenv("AI4SWE_MISSING_KEY", raising=False)
    model = Model("a", "openai", "test", "test", key_env="AI4SWE_MISSING_KEY")
    with pytest.raises(ProviderError, match="missing environment"):
        Provider(model).complete([], 100, 1, 1)
