"""Prepare-only by default; an explicit, time-gated runner owns all overnight processes."""
from __future__ import annotations

import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from dataclasses import asdict, replace
from datetime import UTC, datetime
from pathlib import Path

from .analysis import report
from .conductor import LEASE_SECONDS, REVIEW_SECONDS
from .engine import run_batch, source_hash
from .providers import Provider, request_json
from .safety import PERMIT_ENV, SafetyError
from .sandbox import WorkerJob, readiness, self_test
from .schema import Batch, Limits, digest, plan, write_json
from .tasks import TASKS

START = "2026-11-16T03:00:00-05:00"
END = "2026-11-16T11:00:00-05:00"
MANAGED_URL = "http://127.0.0.1:11580"


def utcnow():
    return datetime.now(UTC)


def validate_window(document, clock=None):
    start, end = datetime.fromisoformat(document["not_before"]), datetime.fromisoformat(document["not_after"])
    clock = clock or utcnow()
    if start.tzinfo is None or end.tzinfo is None or not 0 < (end - start).total_seconds() <= 8 * 3600:
        raise SafetyError("The overnight window must be timezone-aware and at most eight hours.")
    if not start <= clock < end:
        raise SafetyError(f"Prepared only. Live execution is allowed from {start.isoformat()} to {end.isoformat()}.")
    return (end - clock).total_seconds()


def sidecar_environment(document, private_home):
    executable = Path(document["ollama_executable"])
    private_home = Path(private_home)
    root = os.environ.get("SYSTEMROOT", "C:/Windows")
    return {"SYSTEMROOT": root, "WINDIR": root, "TEMP": str(private_home), "TMP": str(private_home),
            "HOME": str(private_home), "USERPROFILE": str(private_home),
            "PATH": str(executable.parent) + os.pathsep + str(Path(root) / "System32"),
            "OLLAMA_HOST": "127.0.0.1:11580", "OLLAMA_MODELS": document["model_store"],
            "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1", "OLLAMA_MAX_QUEUE": "1",
            "OLLAMA_CONTEXT_LENGTH": "8192", "OLLAMA_KEEP_ALIVE": "0", "OLLAMA_GPU_OVERHEAD": str(2 * 1024**3),
            "OLLAMA_NO_CLOUD": "1", "OLLAMA_NOHISTORY": "1", "OLLAMA_NOPRUNE": "1",
            "OLLAMA_ORIGINS": MANAGED_URL, "OLLAMA_LOAD_TIMEOUT": "120s"}


def prepare(root, destination, probe=True, not_before=START, not_after=END, require_conductor=False):
    root, destination = Path(root).resolve(), Path(destination).resolve()
    if destination.exists():
        raise SafetyError("Preparation output exists; use a new directory to preserve previous evidence.")
    validate_window({"not_before": not_before, "not_after": not_after}, datetime.fromisoformat(not_before))
    proof = self_test()
    if not proof["passed"]:
        raise SafetyError("Sandbox probes failed. No live plan can be prepared.")
    template = Batch.read(root / "configs" / "local-pilot.json")
    coding = tuple(t.id for t in TASKS.values() if t.domain == "coding" and t.suite == "starter-1")
    identities = {m.id: Provider(m).identity() for m in template.models} if probe else {}
    models = tuple(replace(m, base_url=MANAGED_URL, revision=identities[m.id]["installed"]["digest"] if probe else m.revision)
                   for m in template.models)
    batches = [replace(template, name="overnight-coding-baseline", models=models, task_ids=coding, repeats=5,
                       mode="pilot", backend="wasi", limits=Limits(seconds=240, tokens=24000, turns=24, tool_calls=16, output_tokens=1024)),
               replace(template, name="overnight-coding-extended", models=tuple(replace(m, context=16384) for m in models),
                       task_ids=coding, repeats=5, seed=681, mode="pilot", backend="wasi",
                       limits=Limits(seconds=300, tokens=48000, turns=40, tool_calls=30, output_tokens=2048))]
    executable = shutil.which("ollama")
    store = Path(os.environ.get("OLLAMA_MODELS", str(Path.home() / ".ollama" / "models"))).resolve()
    if not executable or not store.is_dir():
        raise SafetyError("Installed Ollama executable/model store not found; no downloads or alternate models are allowed.")
    from .sandbox import sha
    document = {"schema_version": 1, "prepared_at": utcnow().isoformat(), "armed": False, "auto_start": False,
                "not_before": not_before, "not_after": not_after, "timezone": "America/New_York", "source_hash": source_hash(),
                "sandbox_hash": digest(readiness()), "sandbox_proof_hash": digest(proof), "project": str(root),
                "ollama_executable": str(Path(executable).resolve()), "ollama_executable_sha256": sha(executable),
                "model_store": str(store), "model_identities": identities, "batches": [asdict(b) for b in batches],
                "conductor": {"required": require_conductor, "review_seconds": REVIEW_SECONDS,
                              "lease_seconds": LEASE_SECONDS, "renewal": "explicit AI review only; never a background loop"},
                "planned_live_runs": sum(len(plan(b)) for b in batches),
                "run_order": "Complete baseline first; extended batch only uses remaining window/resources.",
                "limits": {"parallel_runs": 1, "loaded_models": 1, "max_live_runs": 160, "max_model_requests": 3000,
                           "max_total_native_tokens": 4_000_000, "model_job_memory_bytes": 24 * 1024**3,
                           "minimum_start_available_ram_bytes": 32 * 1024**3,
                           "stop_available_ram_bytes": 8 * 1024**3, "minimum_disk_free_bytes": 20 * 1024**3,
                           "max_artifact_bytes": 8 * 1024**3},
                "coverage": {"live": list(coding), "host_browser": "blocked", "host_desktop": "blocked",
                             "full_twelve_task_scored_study": "not authorized: requires disposable UI guest"},
                "execution_status": "prepared-not-armed"}
    document["plan_hash"] = digest(document)
    destination.mkdir(parents=True)
    write_json(destination / "plan.json", document)
    write_json(destination / "sandbox-probes.json", proof)
    for batch in batches:
        write_json(destination / (batch.name + ".json"), asdict(batch))
        write_json(destination / (batch.name + "-matrix.json"), plan(batch))
    return document


def read_plan(path):
    path = Path(path).resolve()
    document = json.loads(path.read_text(encoding="utf-8"))
    if digest({k: v for k, v in document.items() if k != "plan_hash"}) != document["plan_hash"]:
        raise SafetyError("Prepared plan was changed; prepare a new plan.")
    if document["armed"] or document["auto_start"]:
        raise SafetyError("The prepared plan must not contain implicit arming or scheduling.")
    if document["source_hash"] != source_hash() or document["sandbox_hash"] != digest(readiness()):
        raise SafetyError("Code/runtime changed since preparation; prepare and review a fresh plan.")
    proof = json.loads((path.parent / "sandbox-probes.json").read_text(encoding="utf-8"))
    if not proof["passed"] or proof["model_calls_issued"] != 0 or digest(proof) != document["sandbox_proof_hash"]:
        raise SafetyError("Sandbox proof is missing, failed, or does not match this plan.")
    if proof["source_hash"] != document["source_hash"] or proof["sandbox_hash"] != document["sandbox_hash"]:
        raise SafetyError("Sandbox probes were run against different source/runtime.")
    for data in document["batches"]:
        batch = Batch.from_dict(data)
        if batch.backend != "wasi" or batch.mode != "pilot" or any(TASKS[t].domain != "coding" for t in batch.task_ids):
            raise SafetyError("Overnight live trials must be WASI-isolated coding pilots.")
        if any(m.provider != "ollama" or m.base_url != MANAGED_URL or m.key_env for m in batch.models):
            raise SafetyError("Only pinned local models on the owned overnight endpoint are permitted.")
        if any(not re.fullmatch(r"[a-f0-9]{64}", m.revision) or
               document["model_identities"][m.id]["installed"]["digest"] != m.revision for m in batch.models):
            raise SafetyError("Every live model must have a full digest verified by metadata inspection.")
    count = sum(len(plan(Batch.from_dict(b))) for b in document["batches"])
    if count != document["planned_live_runs"] or count > document["limits"]["max_live_runs"] or count > 160:
        raise SafetyError("The prepared run matrix exceeds its reviewed trial cap.")
    return document


def capacity(document, output):
    import psutil
    limits = document["limits"]
    available = psutil.virtual_memory().available
    free = shutil.disk_usage(output).free
    return {"available_ram_bytes": available, "disk_free_bytes": free,
            "enough_start_ram": available >= limits["minimum_start_available_ram_bytes"],
            "enough_disk": free >= limits["minimum_disk_free_bytes"]}


def monitor_reason(document, output, stop_file, ledger):
    """One fail-closed monitor tick, also exercised without launching any model."""
    import psutil
    validate_window(document)
    from .conductor import lease_reason
    reason = lease_reason(document)
    if reason:
        return reason
    limits = document["limits"]
    if Path(stop_file).exists():
        return "stop-switch"
    if psutil.virtual_memory().available < limits["stop_available_ram_bytes"]:
        return "low-memory"
    if shutil.disk_usage(output).free < limits["minimum_disk_free_bytes"]:
        return "low-disk"
    if ledger["unknown_usage"] or (not ledger.get("in_flight") and ledger["requests"] >= limits["max_model_requests"]) or ledger["tokens"] >= limits["max_total_native_tokens"]:
        return "usage-budget-or-unknown-usage"
    size = sum(p.stat().st_size for p in Path(output).rglob("*") if p.is_file() and not p.is_symlink())
    if size >= limits["max_artifact_bytes"]:
        return "artifact-budget"
    return None


def sample_telemetry(service, output):
    """Read-only host/owned-service measurements; GPU queries cannot block the stop monitor."""
    import psutil
    sample = {"at": utcnow().isoformat(), "available_ram_bytes": psutil.virtual_memory().available,
              "system_cpu_percent": psutil.cpu_percent(), "disk_free_bytes": shutil.disk_usage(output).free}
    try:
        if service.process:
            parent = psutil.Process(service.process.pid)
            sample["owned_model_rss_bytes"] = sum(p.memory_info().rss for p in [parent] + parent.children(recursive=True))
    except psutil.Error:
        sample["owned_model_rss_bytes"] = None
    executable = shutil.which("nvidia-smi")
    if executable:
        try:
            result = subprocess.run([executable, "--query-gpu=utilization.gpu,memory.used,memory.total,temperature.gpu,power.draw", "--format=csv,noheader,nounits"],
                                    capture_output=True, text=True, timeout=2,
                                    creationflags=0x08000000 if sys.platform == "win32" else 0)
            sample["gpu_csv"] = result.stdout.strip()[:2000] if result.returncode == 0 else None
        except (OSError, subprocess.TimeoutExpired):
            sample["gpu_csv"] = None
    return sample


class OwnedOllama:
    def __init__(self, document, output):
        self.document, self.output = document, Path(output)
        self.process = self.job = self.log = None
        self.lock = threading.Lock()
        self.closed = False

    def start(self):
        # This method is only reached after explicit confirmation and clock checks.
        validate_window(self.document)
        from .sandbox import sha
        if sha(self.document["ollama_executable"]) != self.document["ollama_executable_sha256"]:
            raise SafetyError("Ollama binary changed since preparation.")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 11580))  # Fail if an unrelated service occupies our endpoint.
        try:
            active = request_json("http://127.0.0.1:11434/api/ps", timeout=2)
            if active.get("models"):
                raise SafetyError("Another Ollama instance has resident models. Existing work will not be interrupted.")
        except SafetyError:
            raise
        except RuntimeError:
            pass
        private = self.output / "ollama-private-home"
        with self.lock:
            if self.closed:
                raise SafetyError("Overnight startup was cancelled before the owned service launched.")
            validate_window(self.document)
            private.mkdir()
            self.log = (self.output / "ollama-server.log").open("wb")
            self.process = subprocess.Popen([self.document["ollama_executable"], "serve"],
                                            env=sidecar_environment(self.document, private), cwd=private,
                                            stdout=self.log, stderr=subprocess.STDOUT,
                                            creationflags=0x08000000 | 0x00004000)
            try:
                self.job = WorkerJob(self.process, memory_bytes=self.document["limits"]["model_job_memory_bytes"],
                                     active_processes=4, cpu_rate=2500)
            except BaseException:
                self.process.kill()
                self.process.wait(timeout=5)
                raise
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline:
            if self.process.poll() is not None:
                raise SafetyError("Owned Ollama server exited; see its dedicated log.")
            try:
                version = request_json(MANAGED_URL + "/api/version", timeout=1)
                write_json(self.output / "ollama-version.json", version)
                return
            except RuntimeError:
                time.sleep(0.2)
        raise SafetyError("Owned Ollama startup timed out; no fallback to the user's service.")

    def close(self):
        with self.lock:
            self.closed = True
            if self.job:
                self.job.close()  # Kills this job's server and all owned model runners.
                self.job = None
            if self.process and self.process.poll() is None:
                if sys.platform != "win32":
                    import signal
                    os.killpg(self.process.pid, signal.SIGKILL)
                else:
                    self.process.kill()
                self.process.wait(timeout=5)
            if self.log:
                self.log.close()
                self.log = None


def run(path, confirmation):
    if confirmation != "START_OVERNIGHT":
        raise SafetyError("Nothing armed. Explicit --confirm START_OVERNIGHT is required at launch time.")
    document = read_plan(path)
    validate_window(document)  # Must fail BEFORE any model server/worker is started.
    if sys.platform != "win32":
        raise SafetyError("This prepared runner requires Windows Job Objects; no portable fallback is allowed.")
    root = Path(document["project"])
    stop_file = root / ".runtime" / "overnight.stop"
    if stop_file.exists():
        raise SafetyError("Stop switch is set. Review and explicitly remove it before any new overnight start.")
    from .conductor import lease_reason
    reason = lease_reason(document)
    if reason:
        raise SafetyError("Live supervision is required before starting: " + reason)
    output = root / "runs" / ("overnight-" + utcnow().strftime("%Y%m%d-%H%M%Sz"))
    status = capacity(document, root)
    if not status["enough_start_ram"] or not status["enough_disk"]:
        raise SafetyError("Resource preflight failed: at least 32 GiB available RAM and 20 GiB free disk are required. No apps are closed automatically.")
    runtime = root / ".runtime"
    runtime.mkdir(exist_ok=True)
    lock = runtime / "overnight.running"
    try:
        fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        raise SafetyError("An overnight lock already exists; investigate its recorded PID before proceeding.") from None
    with os.fdopen(fd, "w") as handle:
        handle.write(str(os.getpid()))
    try:
        output.mkdir(parents=True, exist_ok=False)
    except BaseException:
        lock.unlink(missing_ok=True)
        raise
    permit_path = runtime / "overnight-permit.json"
    ledger_path = output / "usage-ledger.json"
    permit = {"armed": True, "revoked": False, "not_before": document["not_before"], "not_after": document["not_after"],
              "project": document["project"], "plan_hash": document.get("plan_hash"), "conductor": document.get("conductor", {}),
              "source_hash": document["source_hash"], "sandbox_hash": document["sandbox_hash"],
              "allowed_models": sorted({digest(m) for b in document["batches"] for m in b["models"]}),
              "stop_file": str(stop_file), "ledger": str(ledger_path),
              "max_requests": document["limits"]["max_model_requests"],
              "max_tokens": document["limits"]["max_total_native_tokens"]}
    write_json(permit_path, permit)
    write_json(ledger_path, {"requests": 0, "tokens": 0, "unknown_usage": False})
    previous = os.environ.get(PERMIT_ENV)
    os.environ[PERMIT_ENV] = str(permit_path)
    cancel, done = threading.Event(), threading.Event()
    service = OwnedOllama(document, output)
    final = {"status": "starting", "output": str(output), "batches": [], "reason": None}
    final["initial_capacity"] = status
    final["plan_hash"] = document.get("plan_hash")
    write_json(output / "prepared-plan.json", document)
    write_json(output / "overnight-status.json", final)
    write_json(runtime / "overnight-active.json", {"pid": os.getpid(), "output": str(output), "plan_hash": document.get("plan_hash")})
    print(json.dumps({"status": "starting", "output": str(output), "not_after": document["not_after"]}), flush=True)
    halt_lock = threading.Lock()

    def halt(reason):
        with halt_lock:
            if cancel.is_set():
                return
            final["reason"] = reason
            cancel.set()
            permit["revoked"] = True
            try:
                write_json(permit_path, permit)
                write_json(output / "overnight-status.json", {**final, "status": "stopping"})
            finally:
                service.close()

    def monitor():
        while not done.wait(1):
            try:
                ledger = json.loads(ledger_path.read_text(encoding="utf-8"))
                reason = monitor_reason(document, output, stop_file, ledger)
                if reason:
                    halt(reason)
                    return
            except SafetyError:
                halt("window-ended")
                return
            except Exception:
                halt("monitor-unavailable")
                return

    def telemetry():
        with (output / "telemetry.jsonl").open("a", encoding="utf-8") as handle:
            while not done.is_set():
                try:
                    sample = sample_telemetry(service, output)
                    handle.write(json.dumps(sample) + "\n")
                    handle.flush()
                except (OSError, RuntimeError):
                    pass  # Diagnostics never block the independent safety monitor.
                done.wait(5)

    watcher = threading.Thread(target=monitor, daemon=True)
    collector = threading.Thread(target=telemetry, daemon=True)
    try:
        watcher.start()
        collector.start()
        service.start()
        final["status"] = "running"
        for data in document["batches"]:
            if cancel.is_set():
                break
            batch = Batch.from_dict(data)
            destination = output / batch.name

            def progress(result, n, total, batch_name=batch.name):
                final["current"] = {"batch": batch_name, "completed": n, "planned": total, "last_status": result["status"]}
                write_json(output / "overnight-status.json", final)
                print(json.dumps(final["current"]), flush=True)
                if not result["token_usage_complete"] and result["model_calls"]:
                    halt("unknown-native-usage")

            run_batch(batch, destination, cancel=cancel, progress=progress)
            summary = report(destination)
            final["batches"].append({"name": batch.name, "completed": summary["completed"], "planned": summary["planned"],
                                      "successes": sum(g["successes"] for g in summary["groups"]),
                                      "report": str(destination / "analysis" / "report.md")})
        final["status"] = "stopped" if cancel.is_set() else "completed"
    except KeyboardInterrupt:
        halt("keyboard-interrupt")
        final["status"] = "stopped"
    except Exception as exc:
        final["status"], final["error"] = "error", f"{type(exc).__name__}: {exc}"
    finally:
        cancel.set()
        done.set()
        watcher.join(timeout=3)
        collector.join(timeout=3)
        service.close()
        permit["revoked"] = True
        write_json(permit_path, permit)
        if previous is None:
            os.environ.pop(PERMIT_ENV, None)
        else:
            os.environ[PERMIT_ENV] = previous
        lock.unlink(missing_ok=True)
        final["ended_at"] = utcnow().isoformat()
        write_json(output / "overnight-status.json", final)
    return final


def request_stop(root):
    path = Path(root).resolve() / ".runtime" / "overnight.stop"
    write_json(path, {"requested_at": utcnow().isoformat()})
    return {"stop_requested": True, "path": str(path)}
