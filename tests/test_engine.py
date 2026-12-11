import json
from dataclasses import replace

import pytest

from ai4swe.demo import ScriptedProvider, demo_batch
from ai4swe.engine import freeze, run_batch, run_one, validate_manifest
from ai4swe.providers import ProviderError, Reply
from ai4swe.schema import Limits, canonical, plan


class Responses:
    def __init__(self, actions, input_tokens=10, output_tokens=10):
        self.actions = iter(actions)
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens

    def complete(self, *args):
        return Reply(canonical(next(self.actions)), self.input_tokens, self.output_tokens)


def solo_row(batch):
    return next(r for r in plan(batch) if r["condition"] == "solo-a")


def test_pair_trajectory_preserves_roles_and_charges_both_agents(tmp_path):
    batch = demo_batch(1, task_ids=["code-clamp"])
    row = next(r for r in plan(batch) if r["leader"] == "a")
    result = run_one(batch, row, tmp_path / "run", ScriptedProvider)
    assert result["success"]
    assert result["coordination_messages"] == 2
    assert result["counters"]["leader_tokens"] > 0
    assert result["counters"]["worker_tokens"] > 0
    assert result["tokens"] == result["counters"]["leader_tokens"] + result["counters"]["worker_tokens"]
    events = [json.loads(x) for x in (tmp_path / "run" / "trajectory.jsonl").read_text().splitlines()]
    calls = [x for x in events if x["event"] == "tool_request"]
    assert {x["role"] for x in calls} == {"worker"}
    assert result["actual_usd"] is None


def test_leader_cannot_call_tools(tmp_path):
    batch = replace(demo_batch(1, task_ids=["web-contact"]), limits=Limits(turns=1))
    row = next(r for r in plan(batch) if r["leader"])
    bad = {"type": "tool", "name": "browser.click", "arguments": {"name": "Save"}}
    result = run_one(batch, row, tmp_path / "run", lambda model: Responses([bad]))
    assert result["status"] == "turn_limit"
    assert result["tool_calls"] == 0


def test_token_overrun_blocks_pending_tool_action(tmp_path):
    batch = demo_batch(1, task_ids=["web-contact"])
    action = {"type": "tool", "name": "browser.click", "arguments": {"name": "Save"}}
    result = run_one(batch, solo_row(batch), tmp_path / "run",
                     lambda model: Responses([action], input_tokens=24001))
    assert result["status"] == "token_overrun"
    assert result["tool_calls"] == 0
    assert not result["success"]
    assert result["tokens"] > batch.limits.tokens


def test_completion_at_exact_token_limit_is_allowed(tmp_path):
    from ai4swe.demo import SOLUTIONS
    batch = demo_batch(1, task_ids=["code-clamp"])
    actions = [{"type": "tool", "name": "files.write", "arguments": {"path": "solution.py", "content": SOLUTIONS["code-clamp"]}},
               {"type": "done", "summary": "completed within the exact token allowance"}]
    result = run_one(batch, solo_row(batch), tmp_path / "run",
                     lambda model: Responses(actions, input_tokens=11990, output_tokens=10))
    assert result["tokens"] == batch.limits.tokens
    assert result["status"] == "completed"
    assert result["success"]


def test_missing_tokens_are_missing_and_stop_run(tmp_path):
    batch = demo_batch(1, task_ids=["web-contact"])
    action = {"type": "done", "summary": "unverified"}
    result = run_one(batch, solo_row(batch), tmp_path / "run", lambda model: Responses([action], input_tokens=None))
    assert result["status"] == "usage_unavailable"
    assert result["tokens"] is None
    assert not result["token_usage_complete"]
    assert result["estimated_usd"] is None
    assert result["actual_usd"] is None


def test_provider_failure_not_retried_and_spend_unknown(tmp_path):
    batch = demo_batch(1, task_ids=["web-contact"])
    counts = []

    class Broken:
        def complete(self, *args):
            counts.append(1)
            raise ProviderError("uncertain delivery")

    result = run_one(batch, solo_row(batch), tmp_path / "run", lambda model: Broken())
    assert len(counts) == 1
    assert result["tokens"] is None
    assert result["actual_usd"] is None
    assert not result["success"]


def test_final_checks_override_false_completion_claim(tmp_path):
    batch = demo_batch(1, task_ids=["code-clamp"])
    result = run_one(batch, solo_row(batch), tmp_path / "run",
                     lambda model: Responses([{"type": "done", "summary": "I fixed it"}]))
    assert result["status"] == "completed"
    assert not result["success"]
    assert result["quality"] < 1


def test_shared_tool_limit(tmp_path):
    batch = replace(demo_batch(1, task_ids=["web-contact"]), limits=Limits(tool_calls=1))
    result = run_one(batch, solo_row(batch), tmp_path / "run", ScriptedProvider)
    assert result["status"] == "tool_limit"
    assert result["tool_calls"] == 1


def test_frozen_manifest_detects_changes(tmp_path):
    batch = demo_batch(1, task_ids=["web-contact"])
    manifest = freeze(batch, tmp_path / "batch")
    validate_manifest(batch, manifest)
    with pytest.raises(ValueError, match="config changed"):
        validate_manifest(replace(batch, seed=1), manifest)
    manifest["rows"][0]["repeat"] = 99
    with pytest.raises(ValueError, match="hash mismatch"):
        validate_manifest(batch, manifest)


def test_resume_does_not_rerun_completed_failures(tmp_path):
    batch = demo_batch(1, task_ids=["web-contact"])
    root = tmp_path / "batch"
    first = run_batch(batch, root, provider_factory=ScriptedProvider)
    assert len(first) == 4 and all(r["success"] for r in first)

    def forbidden(model):
        raise AssertionError("completed runs must never be rerun")

    second = run_batch(batch, root, resume=True, provider_factory=forbidden)
    assert first == second


def test_incomplete_attempt_is_preserved(tmp_path):
    batch = demo_batch(1, task_ids=["web-contact"])
    root = tmp_path / "batch"
    manifest = freeze(batch, root)
    run = root / "attempts" / manifest["rows"][0]["run_id"]
    run.mkdir(parents=True)
    evidence = run / "trajectory.jsonl"
    evidence.write_text("uncertain delivery\n")
    with pytest.raises(ValueError, match="incomplete attempt"):
        run_batch(batch, root, resume=True)
    assert evidence.read_text() == "uncertain delivery\n"


def test_keyboard_interrupt_stops_batch_after_preserving_current_failure(tmp_path):
    batch = demo_batch(1, task_ids=["web-contact"])

    class Interrupted:
        def complete(self, *args):
            raise KeyboardInterrupt()

    result = run_batch(batch, tmp_path / "batch", provider_factory=lambda model: Interrupted())
    assert len(result) == 1
    assert result[0]["status"] == "cancelled"
    assert not result[0]["success"]
    assert result[0]["tokens"] is None
    assert result[0]["actual_usd"] is None


def test_source_drift_stops_before_another_trial(tmp_path, monkeypatch):
    from ai4swe import engine
    batch = demo_batch(1, task_ids=["web-contact"])
    completed = []

    def drift(result, n, total):
        completed.append(result)
        monkeypatch.setattr(engine, "source_hash", lambda: "changed-source")

    with pytest.raises(ValueError, match="source changed during batch"):
        run_batch(batch, tmp_path / "batch", provider_factory=ScriptedProvider, progress=drift)
    assert len(completed) == 1
    assert completed[0]["success"]
