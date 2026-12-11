import pytest

from ai4swe.analysis import clustered_interval, paired_comparison, summarize


def row(task="x", repeat=1, condition="solo-a", success=True, **updates):
    base = {"task_id": task, "repeat": repeat, "condition": condition, "success": success, "domain": "coding",
            "quality": float(success), "elapsed_seconds": 10, "tokens": 100, "actual_usd": None,
            "estimated_usd": None, "evidence_kind": "pilot", "backend": "native", "counters": {},
            "coordination_messages": 0, "tool_calls": 2}
    return {**base, **updates}


def test_failures_count_in_per_success_denominator():
    result = summarize([row(), row(repeat=2, success=False, elapsed_seconds=30, tokens=900)], planned=2)
    group = result["groups"][0]
    assert group["seconds_per_success"] == 40
    assert group["tokens_per_success"] == 1000
    assert group["actual_usd"] is None


def test_zero_success_and_missing_tokens_are_not_zero_cost():
    group = summarize([row(success=False, tokens=None)])["groups"][0]
    assert group["seconds_per_success"] is None
    assert group["tokens_per_success"] is None
    assert group["total_tokens"] is None


def test_evidence_kinds_and_backends_cannot_be_mixed():
    with pytest.raises(ValueError, match="cannot combine"):
        summarize([row(), row(repeat=2, evidence_kind="synthetic")])
    with pytest.raises(ValueError, match="cannot combine"):
        summarize([row(), row(repeat=2, backend="simulated")])


def test_duplicate_repeats_are_rejected():
    with pytest.raises(ValueError, match="duplicate"):
        summarize([row(), row()])


def test_paired_comparison_keeps_task_repeat_matching():
    rows = [row(condition="a-leads-b"), row(condition="solo-a", success=False),
            row(task="y", condition="a-leads-b", success=False), row(task="y", condition="solo-a", success=False),
            row(task="z", condition="a-leads-b")]
    result = paired_comparison(rows, "a-leads-b", "solo-a")
    assert result["paired_runs"] == 2
    assert result["tasks"] == 2
    assert result["success_delta"] == 0.5
    assert result["unmatched_runs"] == 1


def test_repeats_alone_do_not_supply_task_uncertainty():
    assert clustered_interval([row(repeat=i) for i in range(5)]) is None
    assert clustered_interval([row(), row(task="y")]) == [1, 1]
