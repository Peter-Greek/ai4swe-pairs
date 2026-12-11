"""One-shot OS wake/stop helpers. Never launches a model or renews an AI lease."""
import argparse
import ctypes
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ai4swe.overnight import END, START, request_stop
from ai4swe.safety import SafetyError
from ai4swe.sandbox import sha
from ai4swe.schema import digest, write_json


def owned_command(command, root, active, permit):
    if any(command[i:i + 4] == ["-m", "ai4swe", "overnight", "run"] for i in range(len(command))):
        return True
    script = root / "scripts" / "recover-overnight.py"
    if active.get("recovery_launcher") != str(script) or permit.get("recovery_launcher") != str(script):
        return False
    if not script.is_file() or active.get("recovery_launcher_sha256") != sha(script) or permit.get("recovery_launcher_sha256") != sha(script):
        return False
    for argument in command[1:]:
        try:
            if (root / argument).resolve() == script:
                return True
        except OSError:
            pass
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("operation", choices=("wake", "stop"))
    parser.add_argument("--plan", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    path = Path(args.plan).resolve()
    if not path.is_relative_to(root / "experiments"):
        raise SafetyError("Scheduler plan must be inside this project's experiment records.")
    document = json.loads(path.read_text(encoding="utf-8"))
    if digest({k: v for k, v in document.items() if k != "plan_hash"}) != document["plan_hash"]:
        raise SafetyError("Scheduler plan integrity check failed.")
    if Path(document["project"]).resolve() != root or (document["not_before"], document["not_after"]) != (START, END):
        raise SafetyError("Scheduler is scoped only to this project and November 16 window.")
    if not document.get("conductor", {}).get("required"):
        raise SafetyError("Unattended operation requires an explicit AI conductor lease.")
    result = {"operation": args.operation, "dry_run": args.dry_run, "plan_hash": document["plan_hash"],
              "model_calls": 0, "renews_conductor_lease": False}
    if args.dry_run:
        print(json.dumps(result))
        return 0
    clock = datetime.now(UTC)
    start, end = datetime.fromisoformat(START), datetime.fromisoformat(END)
    if args.operation == "wake":
        if not start - timedelta(minutes=2) <= clock < end:
            raise SafetyError("Wake helper is outside its single approved window.")
        if sys.platform != "win32":
            raise SafetyError("The wake helper requires Windows.")
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.SetThreadExecutionState.argtypes = [ctypes.c_uint]
        kernel.SetThreadExecutionState.restype = ctypes.c_uint
        if not kernel.SetThreadExecutionState(0x80000001):
            raise SafetyError("Windows did not accept the temporary keep-awake request.")
        try:
            result.update({"status": "awake-requested", "started_at": clock.isoformat(), "until": END})
            write_json(root / ".runtime" / "scheduler-wake.json", result)
            while datetime.now(UTC) < end:
                time.sleep(min(30, max(0.01, (end - datetime.now(UTC)).total_seconds())))
        finally:
            kernel.SetThreadExecutionState(0x80000000)
    else:
        if not end <= clock < end + timedelta(hours=1):
            raise SafetyError("Stop helper is outside its single approved window.")
        result.update(request_stop(root))
        active_path = root / ".runtime" / "overnight-active.json"
        permit_path = root / ".runtime" / "overnight-permit.json"
        lock = root / ".runtime" / "overnight.running"
        if active_path.exists() and permit_path.exists() and lock.exists():
            import psutil
            active = json.loads(active_path.read_text(encoding="utf-8"))
            permit = json.loads(permit_path.read_text(encoding="utf-8"))
            output = Path(active["output"]).resolve()
            if (int(lock.read_text()) != active["pid"] or not output.is_relative_to(root / "runs")
                    or Path(permit["project"]).resolve() != root or permit["not_after"] != END
                    or Path(permit["ledger"]).resolve() != output / "usage-ledger.json"
                    or permit["plan_hash"] != active["plan_hash"]):
                raise SafetyError("Stop switch set, but owned-process identity could not be verified; no process was killed.")
            try:
                process = psutil.Process(active["pid"])
                command = process.cmdline()
                if Path(process.cwd()).resolve() != root or not owned_command(command, root, active, permit):
                    raise SafetyError("Stop switch set, but PID does not identify the owned night coordinator.")
                try:
                    process.wait(timeout=10)
                except psutil.TimeoutExpired:
                    process.terminate()  # Closing this owner closes its kill-on-close Windows model job.
                    process.wait(timeout=5)
                    result["owned_coordinator_terminated"] = active["pid"]
            except psutil.NoSuchProcess:
                pass
        result["status"] = "stop-requested"
    result["finished_at"] = datetime.now(UTC).isoformat()
    write_json(root / ".runtime" / ("scheduler-" + args.operation + ".json"), result)
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        root = Path(__file__).resolve().parents[1]
        write_json(root / ".runtime" / "scheduler-error.json", {"at": datetime.now(UTC).isoformat(), "error": str(error)})
        raise
