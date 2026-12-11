"""No LLMs or UI automation: gates, accounting, preparation, and real WASI attack probes."""
import json
import os
from dataclasses import asdict, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai4swe import engine, overnight, providers, safety, sandbox
from ai4swe.demo import demo_batch
from ai4swe.environments import execute_checks, make_environment
from ai4swe.providers import Provider, ProviderError, Reply
from ai4swe.safety import PERMIT_ENV, SafetyError
from ai4swe.schema import Batch, Model, digest, plan, write_json
from ai4swe.tasks import TASKS


def forbidden(*args, **kwargs):
    raise AssertionError("Preparation/safety validation must not start inference, subprocesses, or host UI")


@pytest.fixture
def permit(tmp_path, monkeypatch):
    model = Model("test", "ollama", "fake-model-never-loaded", "test", base_url=overnight.MANAGED_URL)
    clock = datetime.now(UTC)
    ledger = tmp_path / "ledger.json"
    document = {"armed": True, "revoked": False, "not_before": (clock - timedelta(minutes=1)).isoformat(),
                "not_after": (clock + timedelta(hours=1)).isoformat(), "source_hash": "source", "sandbox_hash": digest({}),
                "allowed_models": [digest(asdict(model))], "stop_file": str(tmp_path / "stop"), "ledger": str(ledger),
                "max_requests": 3, "max_tokens": 50000}
    path = tmp_path / "permit.json"
    write_json(path, document)
    write_json(ledger, {"requests": 0, "tokens": 0, "unknown_usage": False})
    monkeypatch.setenv(PERMIT_ENV, str(path))
    monkeypatch.setattr(engine, "source_hash", lambda: "source")
    monkeypatch.setattr(sandbox, "readiness", lambda **kwargs: {})
    monkeypatch.setattr(providers, "request_json", forbidden)
    return model, document, path, ledger


@pytest.mark.parametrize("provider", ["ollama", "openai", "anthropic"])
def test_all_real_providers_fail_before_http_without_permit(monkeypatch, provider):
    monkeypatch.delenv(PERMIT_ENV, raising=False)
    monkeypatch.setenv("FAKE_TEST_KEY", "unused-fake-key")
    monkeypatch.setattr(providers, "request_json", forbidden)
    model = Model("test", provider, "fake-model", "test", key_env="FAKE_TEST_KEY" if provider != "ollama" else "")
    with pytest.raises(SafetyError, match="locked"):
        Provider(model).complete([], 100, 1, 42)


@pytest.mark.parametrize("change,match", [
    ({"armed": False}, "not armed"), ({"revoked": True}, "revoked"),
    ({"source_hash": "drift"}, "Implementation changed"), ({"sandbox_hash": "drift"}, "runtime changed"),
    ({"allowed_models": []}, "not authorized"), ({"max_requests": 0}, "budget"), ({"max_tokens": 0}, "budget"),
    ({"not_before": "2030-01-01T03:00:00-05:00", "not_after": "2030-01-01T11:00:00-05:00"}, "outside"),
    ({"not_before": "2020-01-01T03:00:00-05:00", "not_after": "2020-01-01T11:00:00-05:00"}, "outside"),
    ({"not_before": "2026-01-01T03:00:00", "not_after": "2026-01-01T11:00:00"}, "outside"),
])
def test_changed_or_inactive_permits_block_calls(permit, change, match):
    model, document, path, ledger = permit
    write_json(path, {**document, **change})
    with pytest.raises(SafetyError, match=match):
        Provider(model).complete([], 100, 1, 42)
    assert json.loads(ledger.read_text())["requests"] == 0


@pytest.mark.parametrize("change", [{"base_url": "http://127.0.0.1:11434"}, {"provider": "openai"},
                                     {"key_env": "FAKE_TEST_KEY"}, {"model": "another-model"}])
def test_endpoint_credentials_and_model_changes_are_not_authorized(permit, monkeypatch, change):
    model, _, _, _ = permit
    monkeypatch.setenv("FAKE_TEST_KEY", "unused-fake-key")
    with pytest.raises(SafetyError):
        Provider(replace(model, **change)).complete([], 100, 1, 42)


def test_stop_switch_blocks_request_without_touching_model_server(permit):
    model, document, _, ledger = permit
    Path(document["stop_file"]).write_text("stop")
    with pytest.raises(SafetyError, match="stop switch"):
        safety.begin_inference(model, 100)
    assert json.loads(ledger.read_text())["requests"] == 0


def test_accounting_reserves_budget_and_limits_requests(permit):
    model, _, _, ledger = permit
    for count in range(1, 4):
        assert safety.begin_inference(model, 100) > 0
        state = json.loads(ledger.read_text())
        assert state["requests"] == count and state["in_flight"]
        assert state["reserved_tokens"] == model.context + 100
        safety.finish_inference(10, 20)
    assert json.loads(ledger.read_text())["tokens"] == 90
    with pytest.raises(SafetyError, match="budget"):
        safety.begin_inference(model, 100)


def test_unfinished_call_cannot_be_retried(permit):
    model, _, _, ledger = permit
    safety.begin_inference(model, 100)
    with pytest.raises(SafetyError, match="did not finish"):
        safety.begin_inference(model, 100)
    assert json.loads(ledger.read_text())["unknown_usage"]


def test_insufficient_token_reservation_blocks_before_call(permit):
    model, document, path, ledger = permit
    write_json(path, {**document, "max_tokens": model.context})
    with pytest.raises(SafetyError, match="maximum context/output"):
        safety.begin_inference(model, 100)
    assert json.loads(ledger.read_text())["requests"] == 0


def test_native_overhead_and_per_model_allowance_block_before_delivery(permit):
    model, document, path, ledger = permit
    write_json(path, {**document, 'max_tokens': 1000000, 'native_overhead_tokens': 32768,
                      'max_tokens_by_model': {model.id: model.context + 100 + 32767}})
    with pytest.raises(SafetyError, match='Per-model token'):
        safety.begin_inference(model, 100)
    assert json.loads(ledger.read_text())['requests'] == 0


def test_native_formatting_reserves_all_allowed_internal_turns(permit):
    model, document, path, ledger = permit
    expected = (model.context + 100 + 32768) * 3
    write_json(path, {**document, 'max_tokens': expected, 'native_overhead_tokens': 32768,
                      'native_max_turns': 3})
    safety.begin_inference(model, 100)
    assert json.loads(ledger.read_text())['reserved_tokens'] == expected
    safety.finish_inference(10, 20)


def test_killed_worker_reservation_is_quarantined_once_not_silently_forgotten(tmp_path):
    ledger = tmp_path / 'ledger.json'
    write_json(ledger, {'requests': 1, 'tokens': 0, 'in_flight': True, 'in_flight_model': 'luna',
        'reserved_tokens': 500000, 'unknown_usage': False,
        'current_usage_by_model': {'luna': {'requests': 1, 'known_tokens': 0,
                                          'conservative_charge': 0, 'unknown_calls': 0}}})
    value = safety.abandon_inflight(ledger)
    assert value['unknown_usage'] and not value['in_flight']
    assert value['current_usage_by_model']['luna']['unknown_calls'] == 1
    assert value['current_usage_by_model']['luna']['conservative_charge'] == 500000
    assert safety.abandon_inflight(ledger) == value


def test_rejected_response_retains_validated_terminal_usage_without_retry(permit, monkeypatch):
    model, _, _, ledger = permit
    calls = []

    def rejected(*args):
        calls.append(1)
        raise ProviderError('native formatting failure', native_usage=(80, 20))

    monkeypatch.setattr(Provider, '_complete', rejected)
    with pytest.raises(ProviderError, match='formatting failure'):
        Provider(model).complete([], 100, 1, 42)
    value = json.loads(ledger.read_text())
    assert len(calls) == value['requests'] == 1
    assert value['tokens'] == 100 and not value['unknown_usage'] and not value['in_flight']


@pytest.mark.parametrize("reply", [Reply("", None, 10), Reply("", -1, 10), Reply("", True, 10), Reply("", 100000, 10)])
def test_unknown_invalid_or_excess_usage_locks_following_calls(permit, monkeypatch, reply):
    model, _, _, ledger = permit
    monkeypatch.setattr(Provider, "_complete", lambda *args: reply)
    if reply.input_tokens == -1 or reply.input_tokens is True:
        with pytest.raises(ProviderError, match="invalid native"):
            Provider(model).complete([], 100, 1, 42)
    else:
        Provider(model).complete([], 100, 1, 42)
    state = json.loads(ledger.read_text())
    assert state["unknown_usage"] and not state["in_flight"]
    with pytest.raises(SafetyError, match="budget"):
        safety.begin_inference(model, 100)


def test_transport_failure_is_accounted_once_without_retry(permit, monkeypatch):
    model, _, _, ledger = permit
    calls = []

    def failure(*args):
        calls.append(1)
        raise ProviderError("uncertain delivery")

    monkeypatch.setattr(Provider, "_complete", failure)
    with pytest.raises(ProviderError, match="uncertain"):
        Provider(model).complete([], 100, 1, 42)
    state = json.loads(ledger.read_text())
    assert len(calls) == state["requests"] == 1
    assert state["unknown_usage"] and not state["in_flight"]


@pytest.mark.parametrize("task", ["web-contact", "desktop-contact"])
def test_real_host_ui_is_blocked_at_environment_boundary(tmp_path, task):
    if task not in TASKS:
        task = next(t.id for t in TASKS.values() if t.domain == "desktop")
    with pytest.raises(RuntimeError, match="disposable"):
        make_environment(TASKS[task], tmp_path / "forbidden", "native")
    assert not (tmp_path / "forbidden").exists()


def test_missing_runtime_cannot_fall_back_to_host_python(tmp_path, monkeypatch):
    def unavailable(**kwargs):
        raise sandbox.SandboxUnavailable("missing")

    monkeypatch.setattr(sandbox, "readiness", unavailable)
    monkeypatch.setattr(sandbox.subprocess, "Popen", forbidden)
    with pytest.raises(sandbox.SandboxUnavailable, match="missing"):
        execute_checks(tmp_path, "assert False")


def test_native_model_batch_and_wasi_ui_are_rejected(permit):
    model, _, _, _ = permit
    batch = replace(demo_batch(1, task_ids=["code-clamp"]), models=(model,), mode="pilot", backend="native")
    with pytest.raises(SafetyError, match="WASI"):
        safety.validate_execution(batch)
    with pytest.raises(ValueError, match="coding tasks only"):
        Batch.from_dict(asdict(replace(batch, backend="wasi", task_ids=("web-contact",))))


@pytest.mark.parametrize("clock,allowed", [("2026-11-16T02:59:59-05:00", False),
                                            ("2026-11-16T03:00:00-05:00", True),
                                            ("2026-11-16T10:59:59-05:00", True),
                                            ("2026-11-16T11:00:00-05:00", False)])
def test_window_boundaries_in_eastern_time(clock, allowed):
    document = {"not_before": overnight.START, "not_after": overnight.END}
    if allowed:
        assert overnight.validate_window(document, datetime.fromisoformat(clock)) > 0
    else:
        with pytest.raises(SafetyError, match="Prepared only"):
            overnight.validate_window(document, datetime.fromisoformat(clock))


@pytest.mark.parametrize("confirm", ["", "START_OVERNIGHT"])
def test_early_start_cannot_launch_a_server_or_arm_a_permit(tmp_path, monkeypatch, confirm):
    document = {"not_before": overnight.START, "not_after": overnight.END}
    monkeypatch.setattr(overnight, "read_plan", lambda p: document)
    monkeypatch.setattr(overnight, "utcnow", lambda: datetime.fromisoformat("2026-11-16T02:00:00-05:00"))
    monkeypatch.setattr(overnight.subprocess, "Popen", forbidden)
    with pytest.raises(SafetyError):
        overnight.run(tmp_path / "plan.json", confirm)
    assert not list(tmp_path.iterdir())


def test_sidecar_environment_does_not_inherit_secrets_or_user_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "unused-fake-key")
    monkeypatch.setenv("OLLAMA_NUM_PARALLEL", "64")
    env = overnight.sidecar_environment({"ollama_executable": "C:/test/ollama.exe", "model_store": "C:/models"}, tmp_path)
    assert "OPENAI_API_KEY" not in env and PERMIT_ENV not in env
    assert env["OLLAMA_NUM_PARALLEL"] == env["OLLAMA_MAX_LOADED_MODELS"] == "1"
    assert env["OLLAMA_NO_CLOUD"] == env["OLLAMA_NOPRUNE"] == "1"
    assert env["OLLAMA_HOST"] == "127.0.0.1:11580"
    assert env["USERPROFILE"] == str(tmp_path)


def test_preparation_is_unarmed_and_metadata_only(tmp_path, monkeypatch):
    root = Path(__file__).parents[1]
    executable = tmp_path / "ollama.exe"
    executable.write_text("test-only-placeholder")
    store = tmp_path / "models"
    store.mkdir()
    monkeypatch.setenv("OLLAMA_MODELS", str(store))
    monkeypatch.delenv(PERMIT_ENV, raising=False)
    monkeypatch.setattr(overnight.shutil, "which", lambda name: str(executable))
    monkeypatch.setattr(overnight, "self_test", lambda: {"passed": True, "model_calls_issued": 0,
                                                       "source_hash": engine.source_hash(), "sandbox_hash": digest({})})
    monkeypatch.setattr(overnight, "readiness", lambda: {})
    monkeypatch.setattr(Provider, "identity", lambda self: {"installed": {"digest": "0" * 64}})
    monkeypatch.setattr(Provider, "complete", forbidden)
    monkeypatch.setattr(overnight.subprocess, "Popen", forbidden)
    document = overnight.prepare(root, tmp_path / "prepared")
    assert not document["armed"] and not document["auto_start"]
    assert document["planned_live_runs"] == 160
    assert sum(len(plan(Batch.from_dict(b))) for b in document["batches"]) == 160
    assert {b["backend"] for b in document["batches"]} == {"wasi"}
    assert PERMIT_ENV not in os.environ
    assert not (tmp_path / ".runtime").exists()
    assert digest(overnight.read_plan(tmp_path / "prepared" / "plan.json")) == digest(document)
    document["not_after"] = "2030-01-01T11:00:00-05:00"
    write_json(tmp_path / "prepared" / "plan.json", document)
    with pytest.raises(SafetyError, match="changed"):
        overnight.read_plan(tmp_path / "prepared" / "plan.json")


def test_real_sandbox_denies_dangerous_capabilities_and_bounds_resources():
    proof = sandbox.self_test()
    assert proof["passed"] and len(proof["checks"]) == 10
    assert proof["model_calls_issued"] == 0
    assert all(c["passed"] for c in proof["checks"])


@pytest.mark.parametrize("condition,expected", [
    ("healthy", None), ("stop", "stop-switch"), ("memory", "low-memory"), ("disk", "low-disk"),
    ("requests", "usage-budget-or-unknown-usage"), ("tokens", "usage-budget-or-unknown-usage"),
    ("unknown", "usage-budget-or-unknown-usage"), ("artifacts", "artifact-budget"), ("pending-last-request", None),
])
def test_monitor_resource_and_budget_stops(tmp_path, monkeypatch, condition, expected):
    import psutil
    monkeypatch.setattr(overnight, "validate_window", lambda document: 60)
    document = {"limits": {"stop_available_ram_bytes": 80, "minimum_disk_free_bytes": 20,
                            "max_model_requests": 3, "max_total_native_tokens": 1000, "max_artifact_bytes": 10}}
    monkeypatch.setattr(psutil, "virtual_memory", lambda: SimpleNamespace(available=79 if condition == "memory" else 100))
    monkeypatch.setattr(overnight.shutil, "disk_usage", lambda p: SimpleNamespace(free=19 if condition == "disk" else 100))
    ledger = {"requests": 3 if condition in {"requests", "pending-last-request"} else 0,
              "tokens": 1000 if condition == "tokens" else 0, "unknown_usage": condition == "unknown",
              "in_flight": condition == "pending-last-request"}
    stop = tmp_path / "stop"
    if condition == "stop":
        stop.touch()
    if condition == "artifacts":
        (tmp_path / "artifact").write_bytes(b"0123456789")
    assert overnight.monitor_reason(document, tmp_path, stop, ledger) == expected


@pytest.mark.parametrize("reason", ["window-ended", "stop-switch", "low-memory", "monitor-unavailable"])
def test_coordinator_closes_owned_service_revokes_permit_and_records_stop(tmp_path, monkeypatch, reason):
    monkeypatch.setattr(overnight.sys, "platform", "win32")
    clock = datetime.now(UTC)
    document = {"project": str(tmp_path), "not_before": (clock - timedelta(minutes=1)).isoformat(),
                "not_after": (clock + timedelta(hours=1)).isoformat(), "source_hash": "test", "sandbox_hash": "test",
                "batches": [asdict(demo_batch(1, task_ids=["web-contact"]))],
                "limits": {"max_model_requests": 3, "max_total_native_tokens": 1000}}
    monkeypatch.setattr(overnight, "read_plan", lambda p: document)
    monkeypatch.setattr(overnight, "capacity", lambda *args: {"enough_start_ram": True, "enough_disk": True})
    monkeypatch.setattr(overnight, "sample_telemetry", lambda *args: {"test": "no-models"})
    monkeypatch.delenv(PERMIT_ENV, raising=False)
    operations = []

    class FakeOwnedService:
        def __init__(self, *args):
            pass

        def start(self):
            operations.append("start-fake")

        def close(self):
            operations.append("close-fake")

    def stop(*args):
        if reason == "window-ended":
            raise SafetyError("expired")
        if reason == "monitor-unavailable":
            raise OSError("unavailable")
        return reason

    def fake_batch(batch, destination, cancel, progress):
        assert cancel.wait(5), "Monitor failed to stop the fake batch"

    monkeypatch.setattr(overnight, "monitor_reason", stop)
    monkeypatch.setattr(overnight, "OwnedOllama", FakeOwnedService)
    monkeypatch.setattr(overnight, "run_batch", fake_batch)
    monkeypatch.setattr(overnight, "report", lambda p: {"completed": 0, "planned": 4, "groups": []})
    result = overnight.run(tmp_path / "plan.json", "START_OVERNIGHT")
    assert result["status"] == "stopped" and result["reason"] == reason
    assert operations[0] == "start-fake" and "close-fake" in operations
    assert json.loads((tmp_path / ".runtime" / "overnight-permit.json").read_text())["revoked"]
    assert PERMIT_ENV not in os.environ
    assert not (tmp_path / ".runtime" / "overnight.running").exists()
    assert (Path(result["output"]) / "overnight-status.json").exists()


def test_stop_before_start_cannot_be_undone_by_startup_race(tmp_path, monkeypatch):
    monkeypatch.setattr(overnight, "validate_window", lambda d: 60)
    monkeypatch.setattr(sandbox, "sha", lambda p: "test")
    monkeypatch.setattr(overnight, "request_json", lambda *args, **kwargs: {"models": []})
    monkeypatch.setattr(overnight.subprocess, "Popen", forbidden)
    document = {"ollama_executable": "fake", "ollama_executable_sha256": "test"}
    service = overnight.OwnedOllama(document, tmp_path)
    service.close()
    with pytest.raises(SafetyError, match="cancelled"):
        service.start()


def test_oversized_and_hardlinked_candidates_cannot_execute(tmp_path):
    candidate = tmp_path / "solution.py"
    candidate.write_bytes(b"x" * (sandbox.MAX_SOURCE_BYTES + 1))
    with pytest.raises(sandbox.SandboxUnavailable, match="small regular"):
        sandbox.evaluate(tmp_path, "pass")
    candidate.write_text("pass")
    os.link(candidate, tmp_path / "linked.py")
    with pytest.raises(sandbox.SandboxUnavailable, match="unlinked"):
        sandbox.evaluate(tmp_path, "pass")
