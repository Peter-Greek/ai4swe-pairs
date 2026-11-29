"""Process watchdog for native runs; preserves uncertain attempts instead of retrying."""
from __future__ import annotations

import json
import multiprocessing
import os
import signal
import sys
import time
from pathlib import Path

from .schema import write_json


def worker_entry(batch, row, root, provider_factory, cancel):
    if sys.platform != "win32":
        os.setsid()
    from .engine import run_one
    run_one(batch, row, root, provider_factory, cancel)


def stop_tree(process):
    try:
        import psutil
        parent = psutil.Process(process.pid)
        children = parent.children(recursive=True)
        for child in reversed(children):
            try:
                child.terminate()
            except psutil.Error:
                pass
        process.terminate()
        _, alive = psutil.wait_procs(children, timeout=2)
        for child in alive:
            try:
                child.kill()
            except psutil.Error:
                pass
    except (ImportError, OSError):
        if sys.platform != "win32":
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except OSError:
                pass
        process.terminate()
    process.join(timeout=3)
    if process.is_alive():
        process.kill()
        process.join(timeout=2)


def partial_result(batch, row, root, elapsed, status):
    from .engine import now
    from .tasks import TASKS
    events = []
    path = root / "trajectory.jsonl"
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass  # A killed writer may leave one unfinished final line; preserve the file.
    responses = [e for e in events if e.get("event") == "model_response"]
    known = sum((e["usage"].get("input_tokens") or 0) + (e["usage"].get("output_tokens") or 0) for e in responses)
    return {"schema_version": 1, **row, "domain": TASKS[row["task_id"]].domain,
            "evidence_kind": batch.mode, "backend": batch.backend, "status": status, "success": False,
            "quality": 0, "checks": {"watchdog": {"passed": False}}, "error": "worker stopped or exited without final result; no retry",
            "elapsed_seconds": elapsed, "verification_seconds": None, "cleanup_seconds": None,
            "tokens": None, "known_tokens": known, "token_usage_complete": False,
            "model_calls": sum(e.get("event") == "model_request" for e in events),
            "tool_calls": sum(e.get("event") == "tool_request" for e in events),
            "turns": len(responses), "coordination_messages": sum(e.get("event") == "coordination" for e in events),
            "counters": {}, "estimated_usd": None, "actual_usd": None,
            "peak_harness_and_child_rss_bytes": None, "peak_ollama_service_rss_bytes": None,
            "local_monetary_cost": None, "finished_at": now()}


def supervised_run(batch, row, root, provider_factory, cancel=None):
    root = Path(root)
    context = multiprocessing.get_context("spawn")
    flag = context.Event()
    process = context.Process(target=worker_entry, args=(batch, row, root, provider_factory, flag))
    start = time.monotonic()
    process.start()
    timed_out = False
    interrupted = False
    try:
        while process.is_alive():
            elapsed = time.monotonic() - start
            if cancel is not None and cancel.is_set():
                flag.set()
            if elapsed >= batch.limits.seconds:
                flag.set()
            # A short grace allows final verification/cleanup and preserves delayed usage.
            if elapsed > batch.limits.seconds + 10:
                timed_out = True
                stop_tree(process)
                break
            process.join(timeout=0.1)
    except KeyboardInterrupt:
        flag.set()
        stop_tree(process)
        interrupted = True
    elapsed = time.monotonic() - start
    result_path = root / "result.json"
    if timed_out or interrupted or not result_path.exists():
        root.mkdir(parents=True, exist_ok=True)
        if result_path.exists():
            result_path.replace(root / "result-before-watchdog.json")
        status = "cancelled" if interrupted else "watchdog_timeout" if timed_out else "worker_crash"
        result = partial_result(batch, row, root, elapsed, status)
    else:
        result = json.loads(result_path.read_text(encoding="utf-8"))
        result["worker_elapsed_seconds"] = result["elapsed_seconds"]
        result["elapsed_seconds"] = elapsed
        result["supervisor_overhead_seconds"] = max(0, elapsed - result["worker_elapsed_seconds"])
        if elapsed > batch.limits.seconds and result["status"] == "completed":
            result["status"], result["success"] = "time_overrun", False
    if batch.backend == 'vm' and (root / 'vm.json').exists():
        from .vm_ui import stop_owned
        stop_owned(json.loads((root / 'vm.json').read_text())['run'])
    write_json(result_path, result)
    process.close()
    return result
