"""Owned VM supervisor. QMP uses anonymous stdio pipes, never a TCP listener."""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from .sandbox import start_guarded
from .schema import canonical, write_json
from .vm import (
    NO_WINDOW,
    active_path,
    free_port,
    inside,
    qemu_args,
    read_lock,
    select_accelerator,
    vm_profile,
)
from .vm_mux import start_gateway
from .vm_proxy import start_proxy


class QMP:
    def __init__(self, process):
        self.process = process
        self.messages = queue.Queue(maxsize=256)

        def read():
            try:
                for line in iter(lambda: process.stdout.readline(1_000_001), b""):
                    if len(line) > 1_000_000:
                        self.messages.put({"error": "oversized QMP message"})
                        return
                    self.messages.put(json.loads(line))
                self.messages.put({"error": "VM control pipe closed before completion"})
            except (OSError, ValueError):
                self.messages.put({"error": "QMP stream failed"})
        threading.Thread(target=read, daemon=True).start()
        greeting = self.messages.get(timeout=20)
        if "QMP" not in greeting:
            raise RuntimeError("VM did not provide a QMP greeting")
        self.call("qmp_capabilities")

    def call(self, op, args=None, timeout=15):
        identifier = uuid.uuid4().hex
        self.process.stdin.write((json.dumps({"execute": op, "arguments": args or {}, "id": identifier}) + "\n").encode())
        self.process.stdin.flush()
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            response = self.messages.get(timeout=max(.01, end - time.monotonic()))
            if response.get("id") == identifier:
                if "error" in response:
                    raise RuntimeError("VM control rejected operation: " + str(response["error"])[:300])
                return response.get("return")
            if "error" in response and "id" not in response:
                raise RuntimeError(str(response["error"]))
        raise TimeoutError("VM control timeout")


def authenticate(packet, control, now=None):
    if not isinstance(packet, dict):
        return False
    if set(packet) != {"id", "op", "args", "nonce", "time", "auth"}:
        return False
    if not re.fullmatch(r"[0-9a-f]{32}", str(packet["id"])) or packet["nonce"] != control["nonce"]:
        return False
    if (type(packet["time"]) not in (int, float) or not math.isfinite(packet["time"])
            or abs((time.time() if now is None else now) - packet["time"]) > 60):
        return False
    expected = hmac.new(bytes.fromhex(control["key"]), canonical({k: v for k, v in packet.items() if k != "auth"}).encode(),
                        hashlib.sha256).hexdigest()
    return isinstance(packet["auth"], str) and hmac.compare_digest(expected, packet["auth"])


def configure_pointer(qmp):
    devices = qmp.call("query-mice")
    pointer = next((d for d in devices if d.get("absolute") is True
                    and type(d.get("index")) is int and d["index"] >= 0), None)
    if pointer is None:
        raise RuntimeError("VM has no absolute pointer; refusing relative mouse capture")
    # Select the emulated tablet before the guest driver loads, including boot.
    # This is one fixed hardware-selection command, never caller-supplied HMP.
    qmp.call("human-monitor-command", {"command-line": "mouse_set " + str(pointer["index"])})
    devices = qmp.call("query-mice")
    if not any(d.get("absolute") is True and d.get("current") is True for d in devices):
        raise RuntimeError("VM absolute pointer did not become active")
    return {"devices": devices, "before_guest_execution": True}


def main(path):
    control = json.loads(Path(path).read_text())
    root, run = Path(control["root"]), Path(control["run"])
    pointer_path = active_path(root, control.get("slot", "main"))
    inside(root, run)
    read_lock(root)
    backend = select_accelerator(control["mode"], control.get("accelerator", "tcg"))
    limits = vm_profile(control["mode"], control.get("profile"), backend)
    import psutil
    state = {"run": str(run), "mode": control["mode"], "running": False, "automatic_model_launches": 0,
             "host_boot_epoch": psutil.boot_time(),
             "model_usage_tracking": "Standalone VM controls do not meter manual agent sessions",
             "memory_mb": limits["memory_mb"], "vcpus": limits["vcpus"], "accelerator": backend, "host_changes": False,
             "performance_profile": limits["name"], "translation_cache_mb": limits["translation_cache_mb"],
             "host_job_cpu_percent": limits["cpu_percent"], "host_job_memory_gib": limits["job_memory_gib"],
             "shared_folders": False, "shared_clipboard": False, "device_passthrough": False,
             "deadline_epoch": time.time() + control["minutes"] * 60,
             "slot": control.get("slot", "main"),
             "network": ("none" if control["mode"] == "offline" else
                         "restrict=on; control SSH only; no egress" if control["mode"] == "trial" else
                         "restrict=on; vendor proxy only")}
    proxy = gateway = process = job = qmp = None
    reason = "stopped"
    try:
        if control["mode"] in {"provision", "login"}:
            proxy = start_proxy(control["mode"], run / "proxy.log")
            gateway = start_gateway(proxy.server_port, (root / "private/mux-token").read_text().strip())
        if control["mode"] != "offline":
            state["ssh_port"] = free_port()
        argv = qemu_args(root, control["disk"], run, control["mode"], ssh_port=state.get("ssh_port"),
                         proxy_port=gateway.server_address[1] if gateway else None, visible=control["visible"],
                         profile=limits["name"], accelerator=backend)
        write_json(run / "launch.json", {"argv": argv, "qmp": "anonymous stdin/stdout", "host_reboot": False,
                                        "performance_profile": limits})
        with (run / "qemu.stderr.log").open("wb") as err:
            process, job = start_guarded(argv, cwd=root / "qemu-11.1.0", stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, stderr=err, creationflags=NO_WINDOW,
                                         memory_bytes=limits["job_memory_gib"] * 1024**3,
                                         active_processes=1, cpu_rate=limits["cpu_percent"] * 100)
            qmp = QMP(process)
            write_json(run / "input-startup.json", configure_pointer(qmp))
            qmp.call("cont")
            state.update(running=True, pid=process.pid, manager_pid=os.getpid())
            write_json(pointer_path, state)
            write_json(run / "status.json", state)
            seen, last_probe = set(), 0
            while process.poll() is None:
                if time.time() >= state["deadline_epoch"] or (run / "STOP").exists():
                    reason = "deadline or stop switch"
                    break
                if time.monotonic() - last_probe > 2:
                    if psutil.virtual_memory().available < 8 * 1024**3 or shutil.disk_usage(root).free < 20 * 1024**3:
                        reason = "host RAM/disk reserve"
                        break
                    if sum(p.stat().st_size for p in run.rglob("*") if p.is_file() and p.suffix != ".qcow2") > 200 * 1024**2:
                        reason = "VM log/artifact bound"
                        break
                    if any(p.stat().st_size > 8 * 1024**3 for p in run.glob("*.qcow2")):
                        reason = "Disposable disk growth bound"
                        break
                    last_probe = time.monotonic()
                for path in list((run / "requests").glob("*.json"))[:32]:
                    packet = None
                    try:
                        if path.is_symlink() or path.stat().st_size > 65536:
                            continue
                        packet = json.loads(path.read_text())
                        if not authenticate(packet, control) or packet["id"] in seen:
                            continue
                        seen.add(packet["id"])
                        if len(seen) > 5000:
                            raise ValueError("VM control request budget exhausted")
                        result = {}
                        if packet["args"] != {}:
                            raise ValueError("This VM control operation takes no arguments")
                        if packet["op"] == "status":
                            result = dict(state)
                        elif packet["op"] == "input-status":
                            result = {"devices": qmp.call("query-mice"), "scope": "VM pointing devices only"}
                        elif packet["op"] == "capture":
                            target = run / "screenshots" / (packet["id"] + ".png")
                            qmp.call("screendump", {"filename": str(target), "format": "png"})
                            if target.stat().st_size > 8 * 1024**2:
                                raise ValueError("Guest screenshot exceeded size cap")
                            result = {"path": str(target), "scope": "VM virtual display only"}
                        elif packet["op"] == "stop":
                            result = {"stop_requested": True}
                            (run / "STOP").write_text("Explicit owned VM stop\n")
                            qmp.call("system_powerdown")
                            # Let the guest flush its disk; then the Job is the hard stop.
                            state["deadline_epoch"] = min(state["deadline_epoch"], time.time() + 45)
                        else:
                            raise ValueError("Unknown VM control operation")
                    except (ValueError, OSError, RuntimeError, queue.Empty) as exc:
                        result = {"error": str(exc)[:500]}
                    finally:
                        path.unlink(missing_ok=True)
                    if isinstance(packet, dict) and re.fullmatch(r"[0-9a-f]{32}", str(packet.get("id", ""))):
                        write_json(run / "responses" / (packet["id"] + ".json"), result)
                if (run / "STOP").exists():
                    try:
                        process.wait(timeout=45)
                    except subprocess.TimeoutExpired:
                        reason = "guest shutdown hard timeout"
                    break
                time.sleep(.1)
            reason = "guest exited" if process.poll() is not None else reason
    except BaseException as exc:
        state["error"] = f"{type(exc).__name__}: {str(exc)[:800]}"
        reason = "VM startup/control failure"
    finally:
        if job:
            job.close()
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait(timeout=10)
            state["exit_code"] = process.returncode
        if proxy:
            proxy.shutdown()
            proxy.server_close()
        if gateway:
            gateway.shutdown()
            gateway.server_close()
        state.update(running=False, stop_reason=reason, stopped_epoch=time.time())
        write_json(run / "status.json", state)
        write_json(pointer_path, state)


if __name__ == "__main__":
    main(sys.argv[1])
