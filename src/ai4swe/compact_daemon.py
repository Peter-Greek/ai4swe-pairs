"""Local finite supervisor. No supervising language model, recurring prompt or API key."""

from __future__ import annotations

import ctypes
import json
import os
import time
from datetime import datetime
from pathlib import Path

import psutil

from . import compact_campaign as campaign
from . import engine
from .safety import SafetyError
from .schema import canonical, write_json


def run(output, calibration=None):
    root, plan = campaign.load(output)
    runtime = Path(plan["runtime"])
    lock = runtime / "daemon.lock"
    owner = {"pid": os.getpid(), "created": psutil.Process().create_time()}
    if lock.exists():
        previous = json.loads(lock.read_text())
        try:
            if abs(psutil.Process(previous["pid"]).create_time() - previous["created"]) < 0.01:
                return {"already_running": True}
        except psutil.Error:
            pass
        lock.unlink()
    try:
        with lock.open("x") as handle:
            handle.write(canonical(owner))
    except FileExistsError:
        return {"already_running": True}
    state = {
        "phase": "starting",
        "owner": owner,
        "started_at": engine.now(),
        "deadline": plan["deadline"],
        "automatic_llm_reviews": 0,
    }

    def save(**values):
        state.update(values, updated_at=engine.now())
        write_json(root / "daemon-status.json", state)

    try:
        save()
        while campaign.now() < datetime.fromisoformat(plan["deadline"]):
            if os.name == "nt":
                # Keep only this finite research job awake; do not hold the display on.
                ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)
            if (root / "STOP").exists():
                save(phase="stopped-by-user")
                break
            if engine.source_hash() != plan["source_hash"]:
                raise SafetyError("Frozen source changed; no automatic code modification or re-arming")
            progress = campaign.status(root)
            if not progress["pending"]:
                save(phase="complete", done=progress["done"], passed=progress["passed"])
                break
            window = campaign.next_window(plan, campaign.now())
            if window is None:
                break
            if window[0] > campaign.now():
                save(
                    phase="waiting-for-window",
                    next_window=window[0].isoformat(),
                    done=progress["done"],
                    passed=progress["passed"],
                )
                time.sleep(min(30, max(0.1, (window[0] - campaign.now()).total_seconds())))
                continue
            save(phase="collecting", done=progress["done"], passed=progress["passed"])
            result = campaign.auto(root, calibration, minutes=480)
            if result.get("already_running"):
                time.sleep(30)
                continue
            session = result.get("session") or {}
            if session.get("phase") in {"needs-attention", "stopped"}:
                save(
                    phase="needs-attention",
                    error=session.get("error"),
                    done=result.get("done"),
                    passed=result.get("passed"),
                )
                break
            time.sleep(15)
        else:
            save(phase="deadline-reached")
    except BaseException as exc:
        save(phase="needs-attention", error=type(exc).__name__ + ": " + str(exc))
    finally:
        if os.name == "nt":
            ctypes.windll.kernel32.SetThreadExecutionState(0x80000000)
        if lock.exists() and json.loads(lock.read_text()) == owner:
            lock.unlink()
        campaign.export(root)
        save(finished_at=engine.now())
    return state
