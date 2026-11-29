"""End-to-end unattended queue and restart checks, without accessing any account."""

import json
import time
from dataclasses import asdict
from pathlib import Path
from types import SimpleNamespace

import pytest

from ai4swe import compact_analysis, compact_audit, engine, vm_clients
from ai4swe import compact_campaign as campaign
from ai4swe.providers import Provider
from ai4swe.safety import SafetyError
from ai4swe.schema import write_json


def forbidden(*args, **kwargs):
    raise AssertionError("Offline tests must not contact a VM or model")


def test_matched_contrasts_control_planner_effort_and_exclude_unknown_token_totals():
    variants = [asdict(m) for m in campaign.models()]
    conditions = campaign.conditions()
    selected = next(c for c in conditions if c["planner"] == "haiku-medium" and c["coder"] == "luna-low")
    control = next(c for c in conditions if c["planner"] == "luna-medium" and c["coder"] == "luna-low")
    rows = [
        {
            "task": "repair-route-r1",
            "condition": condition,
            "state": "done",
            "success": passed,
            "usage_complete": known,
            "active_seconds": seconds,
            "known_tokens": tokens,
        }
        for condition, passed, known, seconds, tokens in [
            (selected["id"], True, True, 40, 400),
            (control["id"], False, True, 30, 500),
            ("solo-luna-low", True, False, 20, 0),
        ]
    ]
    result = [
        r for r in compact_analysis.contrasts(rows, variants, conditions) if r["condition"] == selected["id"]
    ]
    own = next(r for r in result if r["baseline_kind"] == "effort-matched-own-planner")
    assert own["matched_workflows"] == own["matched_task_families"] == 1
    assert own["success_rate_difference"] == 1
    assert own["median_context_tokens_difference"] == -100
    solo = next(r for r in result if r["baseline_kind"] == "worker-matched-solo")
    assert solo["matched_workflows"] == 1 and solo["median_context_tokens_difference"] is None


def runner_at(tmp_path, monkeypatch):
    with monkeypatch.context() as context:
        context.setattr(Path, "home", lambda: tmp_path / "profile")
        campaign.prepare(tmp_path / "study", repeats=1, calibration=True)
    return campaign.Runner(tmp_path / "study", minutes=10)


def outcome(value):
    return {
        "status": "complete",
        "value": value,
        "known_tokens": 100,
        "charge": 100,
        "requests": 1,
        "unknown": False,
        "seconds": 0.1,
    }


@pytest.mark.wasi
def test_complete_unattended_queue_resumes_a_saved_plan_grades_and_exports(tmp_path, monkeypatch):
    runner = runner_at(tmp_path, monkeypatch)
    monkeypatch.setattr(Provider, "complete", forbidden)
    monkeypatch.setattr(vm_clients, "identity", forbidden)
    monkeypatch.setattr(campaign.vm, "start", forbidden)
    monkeypatch.setattr(campaign.vm, "active", lambda _: None)
    monkeypatch.setattr(campaign.engine, "machine_info", lambda: {"offline-test": True})
    monkeypatch.setattr(campaign.psutil, "virtual_memory", lambda: SimpleNamespace(available=16 * 1024**3))
    monkeypatch.setattr(runner, "ensure_vm", lambda _: True)
    monkeypatch.setattr(runner, "stop_vm", lambda: None)
    calls = []
    first = runner.store.candidates()[0]
    model = runner.variants[first["model"]]
    saved = runner.store.allocate(
        first["id"], "plan", model.provider, "day", tmp_path / "saved", 300000, engine.now()
    )
    runner.store.settle(saved, outcome("Saved plan; preserve fuel state and coupon ownership."), engine.now())

    def dispatch(item, end):
        model = runner.variants[item["model"]]
        folder = tmp_path / f"fake-{len(calls)}"
        folder.mkdir()
        identifier = runner.store.allocate(
            item["id"],
            item["stage"],
            model.provider,
            "day",
            folder,
            campaign.reservation(model, item["stage"]),
            engine.now(),
        )
        value = "Repair the relevant invariants."
        if item["stage"] == "code":
            assert runner.store.phase_value(item["id"], "plan")
            value = (Path(__file__).parent / "fixtures/reasoning/route.py").read_text()
        write_json(folder / "outcome.json", outcome(value))
        runner.active[identifier] = {
            "process": SimpleNamespace(poll=lambda: 0),
            "provider": model.provider,
            "folder": folder,
            "job": item["id"],
            "started": time.monotonic(),
        }
        calls.append((item["id"], item["stage"]))
        return True

    monkeypatch.setattr(runner, "dispatch", dispatch)
    result = runner.loop()
    assert result["done"] == result["passed"] == 6
    assert result["session"]["phase"] == "complete"
    assert len(calls) == len(set(calls)) == 11
    assert (first["id"], "plan") not in calls
    assert (runner.root / "report.md").exists()
    assert len((runner.root / "calls.csv").read_text().splitlines()) == 13
    assert not runner.lock.exists()
    assert campaign.run(runner.root, minutes=5)["done"] == 6


def test_terminal_envelope_recovers_usage_and_output_without_replay(tmp_path, monkeypatch):
    runner = runner_at(tmp_path, monkeypatch)
    item = next(i for i in runner.store.candidates() if i["model"].startswith("luna"))
    model = runner.variants[item["model"]]
    folder = tmp_path / "interrupted"
    identifier = runner.store.allocate(
        item["id"], "plan", model.provider, "day", folder, 301056, engine.now()
    )
    write_json(folder / "packet.json", {"model": asdict(model)})
    events = [
        {"type": "thread.started", "thread_id": "offline"},
        {"type": "turn.started"},
        {
            "type": "item.completed",
            "item": {"type": "agent_message", "text": '{"plan":"Preserve coupon state."}'},
        },
        {
            "type": "turn.completed",
            "usage": {"input_tokens": 100, "output_tokens": 20, "cached_input_tokens": 80},
        },
    ]
    write_json(folder / "cli/one/native.json", {"exit_code": 0, "stdout": "\n".join(map(json.dumps, events))})
    original = {"requests": 1, "in_flight": True, "unknown_usage": False, "tokens": 0}
    write_json(folder / "ledger.json", original)
    monkeypatch.setattr(Provider, "complete", forbidden)
    attempt = runner.store.rows("SELECT * FROM attempts WHERE id=?", (identifier,))[0]
    try:
        result = runner.recover_result(attempt)
        assert result["status"] == "complete" and result["known_tokens"] == 120
        assert result["value"] == "Preserve coupon state."
        assert json.loads((folder / "ledger.json").read_text()) == original
        assert json.loads((folder / "recovery-receipt.json").read_text())["new_model_calls"] == 0
        runner.apply_result(attempt, result)
        assert runner.store.phase_value(item["id"], "plan") == result["value"]
    finally:
        runner.store.close()


def test_source_or_stop_switch_blocks_before_vm_start(tmp_path, monkeypatch):
    runner = runner_at(tmp_path, monkeypatch)
    monkeypatch.setattr(campaign.vm, "start", forbidden)
    try:
        (runner.root / "STOP").touch()
        with pytest.raises(SafetyError, match="stop switch"):
            runner.guard()
        (runner.root / "STOP").unlink()
        monkeypatch.setattr(engine, "source_hash", lambda: "different-source")
        with pytest.raises(SafetyError, match="source changed"):
            runner.guard()
    finally:
        runner.store.close()


def test_daily_limit_defers_and_preserves_past_charge(tmp_path, monkeypatch):
    runner = runner_at(tmp_path, monkeypatch)
    item = runner.store.candidates()[0]
    model = runner.variants[item["model"]]
    day = campaign.now().astimezone(campaign.EASTERN).date().isoformat()
    identifier = runner.store.allocate(
        item["id"], "plan", model.provider, day, tmp_path / "one", 300000, engine.now()
    )
    runner.store.settle(
        identifier, {**outcome("Saved"), "charge": 1800000, "known_tokens": 1800000}, engine.now()
    )
    try:
        assert not runner.budget_available(model, "code")
        assert runner.store.provider(model.provider)["state"] == "deferred"
        assert runner.store.usage(model.provider)["charged"] == 1800000
    finally:
        runner.store.close()


def test_native_execution_halts_campaign_and_missing_tool_error_is_proven_denial(tmp_path, monkeypatch):
    events = [
        {"type": "system", "subtype": "init", "tools": ["StructuredOutput"], "mcp_servers": []},
        {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "x", "name": "Read"}]}},
        {
            "type": "user",
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "x",
                        "content": "<tool_use_error>Error: No such tool available: Read</tool_use_error>",
                    }
                ]
            },
        },
    ]
    wire = "\n".join(map(json.dumps, events))
    assert compact_audit.denied_only("claude-subscription", wire)
    assert not compact_audit.executed_native("claude-subscription", wire)
    events[-1]["message"]["content"][0]["content"] = "Actual file contents"
    assert compact_audit.executed_native("claude-subscription", "\n".join(map(json.dumps, events)))
    runner = runner_at(tmp_path, monkeypatch)
    item = runner.store.candidates()[0]
    model = runner.variants[item["model"]]
    identifier = runner.store.allocate(
        item["id"], "plan", model.provider, "day", tmp_path / "one", 300000, engine.now()
    )
    attempt = runner.store.rows("SELECT * FROM attempts WHERE id=?", (identifier,))[0]
    try:
        runner.apply_result(
            attempt,
            {
                **outcome(None),
                "status": "attention",
                "security_event": True,
                "error_kind": "unverified_native_event",
            },
        )
        with pytest.raises(SafetyError, match="native execution"):
            runner.guard()
    finally:
        runner.store.close()
