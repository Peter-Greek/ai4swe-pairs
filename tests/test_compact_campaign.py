"""Queue/permission/budget invariants and real WASI grading, with no model calls."""

import json
import os
import sqlite3
import time
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

import psutil
import pytest

from ai4swe import compact_audit, compact_protocol, compact_tasks, vm_clients
from ai4swe import compact_campaign as campaign
from ai4swe.compact_store import Store
from ai4swe.grading import check_cases
from ai4swe.providers import Provider, ProviderError
from ai4swe.schema import write_json


def forbidden(*args, **kwargs):
    raise AssertionError("Offline validation must never invoke accounts, VMs, or models")


def prepared(tmp_path, monkeypatch, calibration=True, repeats=1):
    output = tmp_path / "export"
    with monkeypatch.context() as m:
        m.setattr(Path, "home", lambda: tmp_path / "local-profile")
        campaign.prepare(output, repeats=repeats, calibration=calibration, initial_minutes=90)
    root, plan = campaign.load(output)
    return root, plan


def test_full_design_has_balanced_solos_and_all_independent_cross_model_efforts(tmp_path, monkeypatch):
    root, plan = prepared(tmp_path, monkeypatch, calibration=False, repeats=3)
    assert len(plan["conditions"]) == 36 and len(plan["rows"]) == 432
    assert sum(c["planner"] == c["coder"] for c in plan["conditions"]) == 6
    assert len(plan["task_hashes"]) == 12
    counts = Counter((r["task"], r["condition"]) for r in plan["rows"])
    assert len(counts) == 432 and set(counts.values()) == {1}
    for repeat in (1, 2, 3):
        rows = [r for r in plan["rows"] if r["repeat"] == repeat]
        assert len(rows) == 144 and set(Counter(r["condition"] for r in rows).values()) == {4}
    providers = {m["id"]: m["provider"] for m in plan["models"]}
    assert set(Counter(providers[r[key]] for r in plan["rows"] for key in ("planner", "coder")).values()) == {
        288
    }
    assert not plan["armed"] and not list(root.glob("**/permit.json"))


@pytest.mark.wasi
@pytest.mark.parametrize("name", compact_tasks.NAMES)
@pytest.mark.parametrize("repeat", [1, 2, 3])
def test_faulty_baseline_fails_and_trusted_reference_passes_in_wasi(name, repeat, tmp_path):
    task = compact_tasks.build(name, repeat)
    workspace = tmp_path / "candidate"
    workspace.mkdir()
    inputs = [canonical for group in task.private_cases.values() for canonical in group]
    (workspace / "solution.py").write_text(task.files["solution.py"], encoding="utf-8")
    faulty = check_cases(workspace, task.entrypoint, [*task.public_cases, *inputs], timeout=15)
    assert not faulty["passed"], (name, repeat)
    source = (Path(__file__).parent / "fixtures/reasoning" / (name + ".py")).read_text()
    (workspace / "solution.py").write_text(source, encoding="utf-8")
    correct = check_cases(workspace, task.entrypoint, [*task.public_cases, *inputs], timeout=15)
    assert correct["passed"], (name, repeat, correct)
    packet = compact_tasks.public_packet(task)
    assert "fresh-seeded" not in json.dumps(packet) and "private_cases" not in packet
    assert task.files["solution.py"] != compact_tasks.build(name, (repeat % 3) + 1).files["solution.py"]


def test_planner_and_coder_have_fixed_text_schemas_without_actions_or_tools():
    task = compact_tasks.build("ledger")
    public = compact_tasks.public_packet(task)
    messages = compact_protocol.messages("code", public, "Repair event order and ID reservations.")
    packet = json.loads(messages[1]["content"])
    assert packet["implementation_plan"].startswith("Repair event")
    assert "tools" not in packet and "private_cases" not in packet
    assert compact_protocol.decode('{"source":"def f(): return 1"}', "code").startswith("def f")
    with pytest.raises(ValueError):
        compact_protocol.decode('{"action":"files.read","path":"secrets"}', "code")
    with pytest.raises(ValueError):
        compact_protocol.messages("code", public)


def test_budget_reservation_is_conservative_and_settlement_is_idempotent(tmp_path, monkeypatch):
    _, plan = prepared(tmp_path, monkeypatch)
    store = Store(plan["database"])
    try:
        job = plan["rows"][0]
        model = next(m for m in plan["models"] if m["id"] == job["planner"])
        identifier = store.allocate(
            job["id"],
            "plan",
            model["provider"],
            "2026-11-24",
            tmp_path / "call",
            300000,
            campaign.engine.now(),
        )
        assert store.usage(model["provider"])["charged"] == 300000
        with pytest.raises(ValueError, match="claimed"):
            store.allocate(
                job["id"],
                "plan",
                model["provider"],
                "2026-11-24",
                tmp_path / "duplicate",
                300000,
                campaign.engine.now(),
            )
        result = {
            "status": "complete",
            "value": "Own trial plan",
            "known_tokens": 12000,
            "charge": 12000,
            "requests": 1,
            "unknown": False,
        }
        assert store.settle(identifier, result, campaign.engine.now())
        assert not store.settle(identifier, result, campaign.engine.now())
        assert store.usage(model["provider"])["charged"] == 12000
        assert store.phase_value(job["id"], "plan") == "Own trial plan"
        assert store.phase_value(plan["rows"][1]["id"], "plan") is None
    finally:
        store.close()


def test_database_enforces_two_global_calls_and_one_per_subscription(tmp_path, monkeypatch):
    _, plan = prepared(tmp_path, monkeypatch)
    store = Store(plan["database"])
    try:
        by_provider = {}
        specs = {m["id"]: m for m in plan["models"]}
        for row in plan["rows"]:
            by_provider.setdefault(specs[row["planner"]]["provider"], []).append(row)
        first, second, third = list(by_provider)
        job = by_provider[first][0]
        store.allocate(job["id"], "plan", first, "day", tmp_path / "one", 300000, campaign.engine.now())
        with pytest.raises(sqlite3.IntegrityError):
            store.allocate(
                by_provider[first][1]["id"],
                "plan",
                first,
                "day",
                tmp_path / "same",
                300000,
                campaign.engine.now(),
            )
        store.allocate(
            by_provider[second][0]["id"],
            "plan",
            second,
            "day",
            tmp_path / "two",
            300000,
            campaign.engine.now(),
        )
        with pytest.raises(ValueError, match="two native"):
            store.allocate(
                by_provider[third][0]["id"],
                "plan",
                third,
                "day",
                tmp_path / "three",
                300000,
                campaign.engine.now(),
            )
    finally:
        store.close()


def test_quota_defer_keeps_the_phase_pending_and_does_not_deliver(tmp_path, monkeypatch):
    root, plan = prepared(tmp_path, monkeypatch)
    runner = campaign.Runner(root, minutes=10)
    model = next(m for m in runner.variants.values() if m.provider == "codex-subscription")
    monkeypatch.setattr(
        vm_clients, "identity", lambda _: (_ for _ in ()).throw(ProviderError("quota ceiling"))
    )
    monkeypatch.setattr(
        vm_clients,
        "remote",
        lambda _: {
            "account": {"quota": {"primary": {"usedPercent": 85, "resetsAt": int(time.time()) + 600}}}
        },
    )
    monkeypatch.setattr(Provider, "complete", forbidden)
    try:
        assert runner.preflight(model) is None
        state = runner.store.provider(model.provider)
        assert state["state"] == "deferred" and state["until"] > time.time()
        assert runner.store.usage(model.provider)["requests"] == 0
        assert len(runner.store.candidates()) == 6
    finally:
        runner.store.close()


def test_unknown_call_is_never_queued_again_and_its_full_charge_survives_restart(tmp_path, monkeypatch):
    root, plan = prepared(tmp_path, monkeypatch)
    runner = campaign.Runner(root, minutes=10)
    item = runner.store.candidates()[0]
    model = runner.variants[item["model"]]
    identifier = runner.store.allocate(
        item["id"], item["stage"], model.provider, "day", tmp_path / "call", 307200, campaign.engine.now()
    )
    attempt = runner.store.rows("SELECT * FROM attempts WHERE id=?", (identifier,))[0]
    result = {
        "status": "unknown",
        "value": None,
        "known_tokens": 0,
        "charge": 307200,
        "requests": 1,
        "unknown": True,
        "seconds": 240,
        "error_kind": "transport",
    }
    runner.apply_result(attempt, result, cleaned=True)
    runner.store.close()
    store = Store(plan["database"])
    try:
        assert store.usage(model.provider)["charged"] == 307200
        assert store.usage(model.provider)["unknown"] == 1
        assert all(c["id"] != item["id"] for c in store.candidates())
        assert store.provider(model.provider)["until"] > time.time()
    finally:
        store.close()


def test_windows_and_deadline_do_not_allow_unbounded_execution():
    plan = {
        "deadline": "2026-12-02T16:00:00+00:00",
        "initial_start": "2026-11-24T20:00:00+00:00",
        "initial_end": "2026-11-24T21:00:00+00:00",
    }
    assert campaign.next_window(plan, datetime(2026, 11, 24, 20, 15, tzinfo=UTC))[0].hour == 20
    assert campaign.next_window(plan, datetime(2026, 11, 25, 7, tzinfo=UTC))[0].hour == 8
    assert campaign.next_window(plan, datetime(2026, 11, 25, 15, tzinfo=UTC))[1].hour == 16
    assert campaign.next_window(plan, datetime(2026, 12, 2, 16, tzinfo=UTC)) is None


def test_stale_controller_heartbeat_blocks_native_delivery(tmp_path, monkeypatch):
    owner = {"pid": os.getpid(), "created": psutil.Process().create_time()}
    heartbeat = tmp_path / "heartbeat.json"
    write_json(heartbeat, {"owner": owner, "epoch": time.time() - 100})
    monkeypatch.setenv(vm_clients.QUOTA_ENV, "80")
    with pytest.raises(ProviderError, match="heartbeat"):
        vm_clients.validate(
            campaign.models()[0], {"controller_owner": owner, "controller_heartbeat": str(heartbeat)}
        )


def test_permission_denial_is_not_equivalent_to_successful_native_execution():
    denied = [
        {
            "event": "step_update",
            "step_update": {
                "step_type": "tool",
                "step_index": 2,
                "state": "ERROR",
                "tool_info": {
                    "error": {
                        "type": "TOOL_ERROR",
                        "message": "Permission denied for read_file. Matches user-configured deny rule.",
                    }
                },
            },
        }
    ]
    wire = "\n".join(map(json.dumps, denied))
    assert compact_audit.denied_only("google-subscription", wire)
    assert not compact_audit.text_only("google-subscription", wire)
    assert not compact_audit.executed_native("google-subscription", wire)
    denied[0]["step_update"]["state"] = "DONE"
    wire = "\n".join(map(json.dumps, denied))
    assert not compact_audit.denied_only("google-subscription", wire)
    assert compact_audit.executed_native("google-subscription", wire)


@pytest.mark.wasi
@pytest.mark.parametrize("name", compact_tasks.NAMES)
@pytest.mark.parametrize("repeat", [1, 2])
def test_implementation_tier_stub_fails_and_reference_passes_every_private_group_in_wasi(name, repeat, tmp_path):
    task = compact_tasks.build_hard(name, repeat)
    workspace = tmp_path / "candidate"
    workspace.mkdir()
    (workspace / "solution.py").write_text(task.files["solution.py"], encoding="utf-8")
    assert "NotImplementedError" in task.files["solution.py"]
    assert not check_cases(workspace, task.entrypoint, task.public_cases, timeout=15)["passed"]
    source = (Path(__file__).parent / "fixtures/reasoning" / (name + ".py")).read_text()
    (workspace / "solution.py").write_text(source, encoding="utf-8")
    assert check_cases(workspace, task.entrypoint, task.public_cases, timeout=15, public=True)["passed"]
    assert {"holdout-scale"} < set(task.private_cases) and len(task.private_cases) == 4
    for key, cases in task.private_cases.items():
        result = check_cases(workspace, task.entrypoint, list(cases), timeout=15)
        assert result["passed"], (name, repeat, key, result.get("failures"), result.get("error"))
    other = compact_tasks.build_hard(name, (repeat % 2) + 1)
    assert other.private_cases != task.private_cases and other.files == task.files
    packet = compact_tasks.public_packet(task)
    assert packet["mode"] == "implement" and "private_cases" not in packet
    assert "at most 12" not in packet["contract"] and "in the supplied module" in packet["contract"]


def test_implementation_tier_uses_its_own_prompts_limits_and_plan_keys(tmp_path, monkeypatch):
    repair = compact_protocol.messages("plan", compact_tasks.public_packet(compact_tasks.build("route")))
    hard = compact_protocol.messages("code", compact_tasks.public_packet(compact_tasks.build_hard("route")), "p")
    assert "likely defects" in repair[0]["content"] and hard[0]["content"].count("Implement the entire") == 1
    output = tmp_path / "hard"
    with monkeypatch.context() as m:
        m.setattr(Path, "home", lambda: tmp_path / "local-profile")
        campaign.prepare(output, repeats=2, initial_minutes=90, tier="implement")
    _, plan = campaign.load(output)
    assert plan["tier"] == "implement" and plan["output"] == {"plan": 8192, "code": 8192}
    assert len(plan["rows"]) == 288 and len(plan["conditions"]) == 36
    assert all(r["task"].startswith("implement-") for r in plan["rows"])
    assert plan["max_parallel_calls"] == 2 and plan["max_parallel_per_provider"] == 1
    model = campaign.models()[0]
    assert campaign.reservation(model, "code", plan["output"]) == (65536 + 8192 + 32768) * 3
    for row in plan["rows"][:8]:
        task = campaign.compact_tasks.build_hard(row["task"].split("-")[1], row["repeat"])
        packet = compact_protocol.messages("code", compact_tasks.public_packet(task), "x" * 1200)
        assert sum(len(m["content"].encode()) for m in packet) + 32768 + 8192 <= 65536


@pytest.mark.wasi
@pytest.mark.parametrize("name", compact_tasks.MID_NAMES)
@pytest.mark.parametrize("repeat", [1, 2, 3, 4])
def test_mid_tier_stub_fails_and_reference_passes_every_group_in_wasi(name, repeat, tmp_path):
    task = compact_tasks.build_mid(name, repeat)
    workspace = tmp_path / "candidate"
    workspace.mkdir()
    (workspace / "solution.py").write_text(task.files["solution.py"], encoding="utf-8")
    assert not check_cases(workspace, task.entrypoint, task.public_cases, timeout=15)["passed"]
    source = (Path(__file__).parent / "fixtures/mid" / (name + ".py")).read_text()
    (workspace / "solution.py").write_text(source, encoding="utf-8")
    assert check_cases(workspace, task.entrypoint, task.public_cases, timeout=15, public=True)["passed"]
    for key, cases in task.private_cases.items():
        result = check_cases(workspace, task.entrypoint, list(cases), timeout=15)
        assert result["passed"], (name, repeat, key, result.get("failures"), result.get("error"))
    assert compact_tasks.build_mid(name, repeat % 4 + 1).private_cases != task.private_cases
    packet = compact_tasks.public_packet(task)
    assert packet["mode"] == "implement" and "private_cases" not in packet


def test_mid_tier_plan_has_direct_and_rerun_controls_at_low_effort(tmp_path, monkeypatch):
    output = tmp_path / "mid"
    with monkeypatch.context() as m:
        m.setattr(Path, "home", lambda: tmp_path / "local-profile")
        campaign.prepare(output, repeats=4, initial_minutes=90, tier="mid")
    _, plan = campaign.load(output)
    ids = [c["id"] for c in plan["conditions"]]
    assert len(ids) == 15 and len(plan["rows"]) == 240 and len(plan["task_hashes"]) == 16
    assert {m["effort"] for m in plan["models"]} == {"low"}
    assert sum(i.startswith("direct-") for i in ids) == 3 and sum(i.endswith("-rerun") for i in ids) == 3
    counts = Counter((r["task"].rsplit("-r", 1)[0], r["condition"]) for r in plan["rows"])
    assert set(counts.values()) == {4} and len(counts) == 60
    store = Store(plan["database"])
    try:
        direct = [r for r in plan["rows"] if r["planner"] == "none"]
        phases = store.rows("SELECT stage,state FROM phases WHERE job=?", (direct[0]["id"],))
        assert {(p["stage"], p["state"]) for p in phases} == {("plan", "skipped"), ("code", "pending")}
        ready = {(c["id"], c["stage"]) for c in store.candidates()}
        assert all((r["id"], "code") in ready and (r["id"], "plan") not in ready for r in direct)
        planned_jobs = {r["id"] for r in plan["rows"] if r["planner"] != "none"}
        assert not any(stage == "code" and job in planned_jobs for job, stage in ready)
    finally:
        store.close()
    rows = [{**r, "state": "done", "success": True, "usage_complete": True, "active_seconds": 1,
             "known_tokens": 1} for r in plan["rows"]]
    contrasts = campaign.compact_analysis.contrasts(rows, plan["models"], plan["conditions"])
    assert all(not c["condition"].startswith("direct-") and not c["baseline"].endswith("-rerun") for c in contrasts)


def test_direct_messages_have_no_plan_and_other_prompts_are_unchanged():
    public = compact_tasks.public_packet(compact_tasks.build_mid("calc"))
    direct = compact_protocol.messages("code", public, direct=True)
    assert "implementation_plan" not in json.loads(direct[1]["content"])
    assert "supplied plan" not in direct[0]["content"]
    with pytest.raises(ValueError):
        compact_protocol.messages("code", public, "a plan", direct=True)
    with pytest.raises(ValueError):
        compact_protocol.messages("plan", public, direct=True)
    with pytest.raises(ValueError):
        compact_protocol.messages("code", public)
    planned = compact_protocol.messages("code", public, "a plan")
    assert "consider the supplied plan critically" in planned[0]["content"]
    repair = compact_tasks.public_packet(compact_tasks.build("route"))
    assert compact_protocol.messages("code", repair, "p")[0]["content"] == compact_protocol.prompt("code")
    assert "likely defects" in compact_protocol.prompt("plan")
