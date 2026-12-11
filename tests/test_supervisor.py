import os
import time
from dataclasses import replace

from ai4swe.demo import demo_batch
from ai4swe.schema import Limits, plan
from ai4swe.supervisor import supervised_run


class HangingProvider:
    def __init__(self, model):
        pass

    def complete(self, *args):
        time.sleep(60)
        raise AssertionError("watchdog should have terminated this worker")


class CrashingProvider:
    def __init__(self, model):
        pass

    def complete(self, *args):
        os._exit(7)


def test_native_watchdog_stops_hung_call_and_preserves_partial_evidence(tmp_path):
    # The limit must exceed the spawned worker's start-up: importing ai4swe builds the seeded UI-3 and UI-4 task
    # instances (about 8 s since UI-4, Dec 8), and a worker whose stop flag is already set never starts a call.
    batch = replace(demo_batch(1, backend="native", task_ids=["code-clamp"]), limits=Limits(seconds=15))
    row = next(r for r in plan(batch) if r["condition"] == "solo-a")
    root = tmp_path / "hung"
    result = supervised_run(batch, row, root, HangingProvider)
    assert result["status"] == "watchdog_timeout"
    assert not result["success"]
    assert result["tokens"] is None
    assert result["model_calls"] == 1
    assert (root / "trajectory.jsonl").exists()
    assert result["elapsed_seconds"] < 35  # limit 15 s + 10 s grace + teardown


def test_native_worker_crash_is_a_failed_attempt_not_a_retry(tmp_path):
    batch = demo_batch(1, backend="native", task_ids=["code-clamp"])
    row = next(r for r in plan(batch) if r["condition"] == "solo-a")
    result = supervised_run(batch, row, tmp_path / "crash", CrashingProvider)
    assert result["status"] == "worker_crash"
    assert result["model_calls"] == 1
    assert result["actual_usd"] is None
    assert not result["success"]
