import importlib.util
import json
import platform
import shutil
from dataclasses import asdict
from pathlib import Path

import pytest

from ai4swe import engine, overnight
from ai4swe.safety import SafetyError
from ai4swe.schema import Batch, Limits, Model, plan, write_json


@pytest.fixture
def recovery(tmp_path, monkeypatch):
    path = Path(__file__).parents[1] / "scripts" / "recover-overnight.py"
    spec = importlib.util.spec_from_file_location("recovery_under_test", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    batch = Batch("baseline", (Model("test", "ollama", "not-loaded", "test", context=512),),
                  ("code-clamp",), repeats=2, backend="wasi", limits=Limits(output_tokens=128))
    doc = {"project": str(tmp_path), "batches": [asdict(batch)], "limits": {
        "max_live_runs": 2, "max_model_requests": 10, "max_total_native_tokens": 10000, "max_artifact_bytes": 10**8}}
    parent = tmp_path / "runs" / "parent"
    write_json(parent / "prepared-plan.json", doc)
    write_json(parent / "overnight-status.json", {"status": "stopped"})
    write_json(parent / "usage-ledger.json", {"requests": 1, "tokens": 0, "unknown_usage": True})
    monkeypatch.setattr(engine, "machine_info", lambda: {"platform": platform.platform()})
    engine.freeze(batch, parent / batch.name, probe=False)
    row = plan(batch)[0]
    attempt = parent / batch.name / "attempts" / row["run_id"]
    write_json(attempt / "result.json", {**row, "success": False})
    request = {"event": "model_request", "model_id": "test", "max_output_tokens": 128}
    (attempt / "trajectory.jsonl").write_text(json.dumps(request) + "\n", encoding="utf-8")

    class Socket:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def bind(self, address):
            assert address == ("127.0.0.1", 11580)

    monkeypatch.setattr(module.socket, "socket", Socket)
    return module, doc, parent, attempt, batch


def test_missing_usage_is_not_invented_and_is_charged_full_envelope(recovery):
    module, doc, parent, _, _ = recovery
    audit = module.inspect_parent(doc, parent)
    assert audit["prior_requests"] == 1 and audit["prior_token_budget_charge"] == 640
    assert audit["prior_unknown_requests"] == 1 and audit["prior_known_native_tokens"] == 0
    assert audit["request_accounting"][0]["native_tokens"] is None
    assert audit["prior_completed_trials"][0]["success"] is False


def test_reported_usage_above_envelope_is_never_undercharged(recovery):
    module, doc, parent, attempt, _ = recovery
    with (attempt / "trajectory.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps({"event": "model_response", "usage": {"input_tokens": 600, "output_tokens": 100}}) + "\n")
    audit = module.inspect_parent(doc, parent)
    assert audit["prior_token_budget_charge"] == audit["prior_known_native_tokens"] == 700
    assert audit["prior_unknown_requests"] == 0


@pytest.mark.parametrize("condition", ["incomplete", "live", "lock", "unrevoked", "untracked-request", "tokens", "requests", "trials"])
def test_unsafe_or_exhausted_parent_is_rejected(recovery, condition):
    module, doc, parent, attempt, _ = recovery
    if condition == "incomplete":
        (attempt / "result.json").unlink()
    elif condition == "live":
        write_json(parent / "overnight-status.json", {"status": "running"})
    elif condition == "lock":
        path = Path(doc["project"]) / ".runtime" / "overnight.running"
        path.parent.mkdir()
        path.write_text("999")
    elif condition == "unrevoked":
        write_json(Path(doc["project"]) / ".runtime" / "overnight-permit.json", {"revoked": False})
    elif condition == "untracked-request":
        write_json(parent / "usage-ledger.json", {"requests": 2})
    else:
        key, value = {"tokens": ("max_total_native_tokens", 640), "requests": ("max_model_requests", 1), "trials": ("max_live_runs", 1)}[condition]
        doc["limits"][key] = value
        write_json(parent / "prepared-plan.json", doc)
    with pytest.raises(SafetyError):
        module.inspect_parent(doc, parent)


def test_changing_the_frozen_config_cannot_be_hidden_by_recovery(recovery):
    module, doc, parent, _, _ = recovery
    doc["batches"][0]["limits"]["seconds"] += 1
    write_json(parent / "prepared-plan.json", doc)
    with pytest.raises(ValueError, match="config changed"):
        module.inspect_parent(doc, parent)


def test_copied_history_is_counted_once_in_next_epoch(recovery):
    module, doc, parent, _, _ = recovery
    child = parent.with_name("child")
    shutil.copytree(parent, child)
    write_json(child / "recovery-audit.json", {"lineage": [str(parent)]})
    audit = module.inspect_parent(doc, child)
    assert audit["prior_requests"] == 1 and audit["prior_token_budget_charge"] == 640
    assert audit["lineage"] == [str(parent), str(child)]


def test_adapter_copies_failed_attempt_skips_it_and_carries_budget(recovery, monkeypatch):
    module, doc, parent, attempt, batch = recovery
    monkeypatch.setattr(overnight, "read_plan", lambda p: doc)
    monkeypatch.setattr(overnight, "validate_window", lambda doc: 1000)
    output = parent.with_name("recovered")
    output.mkdir()
    observed = {}

    class FakeService:
        def __init__(self, document, folder):
            self.output = Path(folder)

        def close(self):
            pass

    def fake_batch(spec, directory, **kwargs):
        observed["resume"] = kwargs["resume"]
        observed["copied_result"] = (Path(directory) / "attempts" / attempt.name / "result.json").read_bytes()

    def fake_run(path, confirmation):
        assert confirmation == "START_OVERNIGHT"
        overnight.write_json(output / "usage-ledger.json", {"requests": 0, "tokens": 0, "unknown_usage": False})
        overnight.OwnedOllama(doc, output)
        overnight.run_batch(batch, output / batch.name)
        return {"status": "completed"}

    monkeypatch.setattr(overnight, "run_batch", fake_batch)
    monkeypatch.setattr(overnight, "OwnedOllama", FakeService)
    monkeypatch.setattr(overnight, "run", fake_run)
    assert module.recover("plan", parent, "CONTINUE_REMAINING_WITH_BOUNDED_BUDGET")["status"] == "completed"
    ledger = json.loads((output / "usage-ledger.json").read_text())
    assert ledger["requests"] == 1 and ledger["tokens"] == 640 and ledger["prior_unknown_requests"] == 1
    assert observed["resume"] is True and observed["copied_result"] == (attempt / "result.json").read_bytes()
    assert json.loads((parent / "usage-ledger.json").read_text())["unknown_usage"] is True


def test_recovery_requires_deliberate_confirmation(recovery):
    module, _, parent, _, _ = recovery
    with pytest.raises(SafetyError, match="confirmation"):
        module.recover("plan", parent, "")


def test_carried_charge_is_enforced_by_real_admission_gate(tmp_path, monkeypatch):
    from datetime import UTC, datetime, timedelta

    from ai4swe import safety, sandbox
    from ai4swe.schema import digest
    model = Model("test", "ollama", "never-loaded", "test", base_url=overnight.MANAGED_URL, context=512)
    clock = datetime.now(UTC)
    ledger_path = tmp_path / "ledger.json"
    write_json(ledger_path, {"requests": 1, "tokens": 640, "unknown_usage": False, "prior_unknown_requests": 1})
    permit_path = tmp_path / "permit.json"
    write_json(permit_path, {"armed": True, "revoked": False, "not_before": (clock - timedelta(minutes=1)).isoformat(),
               "not_after": (clock + timedelta(hours=1)).isoformat(), "allowed_models": [digest(asdict(model))],
               "source_hash": "source", "sandbox_hash": digest({}), "stop_file": str(tmp_path / "stop"),
               "ledger": str(ledger_path), "max_requests": 2, "max_tokens": 1280})
    monkeypatch.setenv(safety.PERMIT_ENV, str(permit_path))
    monkeypatch.setattr(engine, "source_hash", lambda: "source")
    monkeypatch.setattr(sandbox, "readiness", lambda **kwargs: {})
    safety.begin_inference(model, 128)
    safety.finish_inference(10, 20)
    ledger = json.loads(ledger_path.read_text())
    assert ledger["requests"] == 2 and ledger["tokens"] == 670 and ledger["prior_unknown_requests"] == 1
    with pytest.raises(SafetyError, match="budget"):
        safety.begin_inference(model, 128)


@pytest.mark.parametrize("condition,expected_calls", [("timeout", 2), ("non-timeout", 1), ("no-progress", 1), ("completed", 1)])
def test_progression_only_advances_new_terminal_timeouts(recovery, monkeypatch, condition, expected_calls):
    module, doc, parent, _, _ = recovery
    monkeypatch.setattr(overnight, "read_plan", lambda p: doc)
    calls = []

    def inspect(document, directory):
        count = 1 if Path(directory) == parent or condition == "no-progress" else 2
        return {"prior_completed_trials": [{"batch": "baseline", "run_id": str(i)} for i in range(count)]}

    def epoch(path, directory, confirmation):
        calls.append(str(directory))
        return {"status": "completed" if condition == "completed" or len(calls) == 2 else "stopped",
                "reason": "unknown-native-usage", "output": str(parent.with_name("next" + str(len(calls))))}

    monkeypatch.setattr(module, "inspect_parent", inspect)
    monkeypatch.setattr(module, "recover", epoch)
    monkeypatch.setattr(module, "timeout_eligible", lambda *args: condition != "non-timeout")
    module.conduct_remaining("plan", parent, "explicit", max_epochs=2)
    assert len(calls) == expected_calls
    if expected_calls == 2:
        assert calls[0] != calls[1]


@pytest.mark.parametrize("epochs", [0, 161])
def test_unbounded_progression_is_rejected(recovery, epochs):
    module, _, parent, _, _ = recovery
    with pytest.raises(SafetyError, match="bounded"):
        module.conduct_remaining("plan", parent, "explicit", max_epochs=epochs)


@pytest.mark.parametrize("error,seconds,expected", [("TimeoutError", 180, True), ("TimeoutError", 179, False), ("HTTP 500", 180, False)])
def test_transport_errors_or_early_timeouts_are_not_automatic_progression(recovery, error, seconds, expected):
    module, doc, parent, attempt, _ = recovery
    result = json.loads((attempt / "result.json").read_text())
    result.update(status="error", token_usage_complete=False, error=error, elapsed_seconds=seconds)
    write_json(attempt / "result.json", result)
    assert module.timeout_eligible(doc, parent, []) is expected
