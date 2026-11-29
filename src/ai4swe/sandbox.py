"""Read-only WASI Python execution. Generated Python is never imported by host Python."""
from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
import tempfile
import urllib.request
import uuid
import zipfile
from importlib import metadata
from pathlib import Path

from .schema import digest, write_json

VERSION = "50.0.1"
PYTHON_VERSION = "3.15.2"
ARCHIVE_URL = "https://github.com/brettcannon/cpython-wasi-build/releases/download/v3.15.2/python-3.15.2-wasi_sdk-33.zip"
ARCHIVE_SHA256 = "b8a63559c56760bbdc310dedb74fd69d10bcbafae26b705bea0ad353ad256888"
MEMORY_BYTES = 256 * 1024 * 1024
OUTPUT_BYTES = 65536
FUEL = 10_000_000_000
MAX_SOURCE_BYTES = 100_000


class SandboxUnavailable(RuntimeError):
    pass


def home():
    return Path.home() / ".cache" / "ai4swe-sandbox"


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def tree_hash(root):
    return digest({p.relative_to(root).as_posix(): sha(p) for p in sorted(root.rglob("*")) if p.is_file()})


def engine_config():
    import wasmtime
    config = wasmtime.Config()
    config.parallel_compilation = False
    config.consume_fuel = True
    config.epoch_interruption = True
    return config


def prepare():
    """Install the pinned guest image/cache only. No inference, host configuration or VM boot."""
    if metadata.version("wasmtime") != VERSION:
        raise SandboxUnavailable(f"Install the pinned wasmtime=={VERSION} sandbox extra first.")
    import wasmtime
    base = home()
    base.mkdir(parents=True, exist_ok=True)
    archive = base / "python-3.15.2-wasi_sdk-33.zip"
    if not archive.exists():
        with urllib.request.urlopen(ARCHIVE_URL, timeout=60) as response:
            raw = response.read(32_000_001)
        if len(raw) > 32_000_000 or hashlib.sha256(raw).hexdigest() != ARCHIVE_SHA256:
            raise SandboxUnavailable("Guest archive size/checksum mismatch.")
        archive.write_bytes(raw)
    if sha(archive) != ARCHIVE_SHA256:
        raise SandboxUnavailable("Guest archive checksum mismatch; no executable fallback is allowed.")
    image = base / f"cpython-{PYTHON_VERSION}"
    image.mkdir(exist_ok=True)
    with zipfile.ZipFile(archive) as package:
        if sum(i.file_size for i in package.infolist()) > 512 * 1024 * 1024:
            raise SandboxUnavailable("Guest archive exceeds the extraction size limit.")
        for item in package.infolist():
            target = (image / item.filename).resolve()
            if not target.is_relative_to(image.resolve()) or stat.S_ISLNK(item.external_attr >> 16):
                raise SandboxUnavailable("Unsafe archive member.")
            if not item.is_dir():
                raw = package.read(item)
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists() and target.read_bytes() != raw:
                    raise SandboxUnavailable("Existing guest image differs from the pinned archive.")
                if not target.exists():
                    target.write_bytes(raw)
    engine = wasmtime.Engine(engine_config())
    module = wasmtime.Module.from_file(engine, str(image / "python.wasm"))
    compiled = base / f"python-{PYTHON_VERSION}-wasmtime-{VERSION}.cwasm"
    compiled.write_bytes(module.serialize())
    lock = {"wasmtime": VERSION, "guest_python": PYTHON_VERSION, "archive_url": ARCHIVE_URL,
            "archive_sha256": ARCHIVE_SHA256, "image": str(image), "image_hash": tree_hash(image),
            "compiled": str(compiled), "compiled_sha256": sha(compiled), "wasm_sha256": sha(image / "python.wasm"),
            "permissions": {"filesystem": "readonly temporary input and pinned stdlib only", "network": False,
                            "host_environment": False, "process_spawn": False, "host_desktop": False},
            "memory_bytes": MEMORY_BYTES, "output_bytes": OUTPUT_BYTES, "fuel": FUEL}
    write_json(base / "runtime-lock.json", lock)
    return lock


def readiness(full=True, base=None):
    base = Path(base) if base is not None else home()
    try:
        lock = json.loads((base / "runtime-lock.json").read_text(encoding="utf-8"))
        if lock["wasmtime"] != VERSION or metadata.version("wasmtime") != VERSION:
            raise SandboxUnavailable("Sandbox runtime version differs from the reviewed pin.")
        image, compiled = Path(lock["image"]), Path(lock["compiled"])
        if image != base / f"cpython-{PYTHON_VERSION}" or compiled.parent != base:
            raise SandboxUnavailable("Sandbox image/cache location differs from its fixed private cache.")
        if lock["archive_sha256"] != ARCHIVE_SHA256 or sha(image / "python.wasm") != lock["wasm_sha256"]:
            raise SandboxUnavailable("Sandbox guest image integrity check failed.")
        if sha(compiled) != lock["compiled_sha256"] or (full and tree_hash(image) != lock["image_hash"]):
            raise SandboxUnavailable("Sandbox compiled module or stdlib integrity check failed.")
        return lock
    except (OSError, ValueError, KeyError, metadata.PackageNotFoundError) as exc:
        raise SandboxUnavailable("Isolated Python is unavailable; run 'ai4swe sandbox prepare'. Host execution is disabled.") from exc


class WorkerJob:
    """Windows resource/descendant limits for the trusted WASI worker, not a filesystem sandbox."""
    def __init__(self, process, memory_bytes=1536 * 1024 * 1024, active_processes=1, cpu_rate=500):
        self.handle = None
        if sys.platform != "win32":
            return
        import ctypes
        from ctypes import wintypes

        import win32api
        import win32job
        self.handle = win32job.CreateJobObject(None, "AI4SWE-" + uuid.uuid4().hex)
        info = win32job.QueryInformationJobObject(self.handle, win32job.JobObjectExtendedLimitInformation)
        info["BasicLimitInformation"]["LimitFlags"] = (win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
                                                        | win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS
                                                        | win32job.JOB_OBJECT_LIMIT_PROCESS_MEMORY)
        info["BasicLimitInformation"]["ActiveProcessLimit"] = active_processes
        info["ProcessMemoryLimit"] = memory_bytes
        info["JobMemoryLimit"] = memory_bytes
        info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_JOB_MEMORY
        win32job.SetInformationJobObject(self.handle, win32job.JobObjectExtendedLimitInformation, info)

        class CpuRate(ctypes.Structure):
            _fields_ = [("ControlFlags", wintypes.DWORD), ("CpuRate", wintypes.DWORD)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        kernel.SetInformationJobObject.restype = wintypes.BOOL
        cap = CpuRate(0x1 | 0x4, cpu_rate)
        if not kernel.SetInformationJobObject(int(self.handle), 15, ctypes.byref(cap), ctypes.sizeof(cap)):
            self.close()
            raise SandboxUnavailable("Could not apply sandbox CPU limit.")
        process_handle = win32api.OpenProcess(0x0100 | 0x0001, False, process.pid)
        try:
            win32job.AssignProcessToJobObject(self.handle, process_handle)
        finally:
            process_handle.Close()

    def close(self):
        if self.handle is not None:
            self.handle.Close()
            self.handle = None


def start_guarded(argv, *, memory_bytes=1536 * 1024 * 1024, active_processes=1, cpu_rate=500,
                  **kwargs):
    """Attach resource/descendant limits before Windows executes the first instruction.

    CREATE_SUSPENDED also contains Windows venv redirector children. A stdin/file
    bootstrap gate alone is insufficient when the redirector already spawned Python.
    """
    flags = kwargs.pop("creationflags", 0)
    process = subprocess.Popen(argv, creationflags=flags | (0x4 if sys.platform == "win32" else 0), **kwargs)
    job = None
    try:
        job = WorkerJob(process, memory_bytes=memory_bytes, active_processes=active_processes, cpu_rate=cpu_rate)
        if sys.platform == "win32":
            import psutil
            import win32api
            import win32process
            threads = psutil.Process(process.pid).threads()
            if len(threads) != 1:
                raise SandboxUnavailable("Suspended child did not have exactly one primary thread")
            thread = win32api.OpenThread(0x0002, False, threads[0].id)
            try:
                if win32process.ResumeThread(thread) != 1:
                    raise SandboxUnavailable("Could not safely resume the resource-contained child")
            finally:
                thread.Close()
        return process, job
    except BaseException:
        if job:
            job.close()
        if process.poll() is None:
            process.kill()
        process.wait(timeout=5)
        raise


def evaluate(workspace, checks, timeout=5):
    """Run a fixed controller check against one candidate in read-only WASI, never host Python."""
    if len(checks.encode()) > 200_000:
        raise SandboxUnavailable("Check source exceeds the sandbox input limit.")
    sentinel = "AI4SWE_CHECK_COMPLETED_" + uuid.uuid4().hex
    script = ("import importlib.util,sys\n"
              "spec=importlib.util.spec_from_file_location('candidate','/input/solution.py')\n"
              "m=importlib.util.module_from_spec(spec)\n"
              "spec.loader.exec_module(m)\n" + checks + "\nprint(" + repr(sentinel) + ")\n")
    response = execute_guest(workspace, script, timeout)
    output = response.pop("stdout", "")
    response["passed"] = (response.get("returncode") == 0 and sentinel in output.splitlines()
                          and not response.get("output_limited") and not response.get("trap"))
    response["output"] = (output.replace(sentinel, "[controller checks completed]")
                          + response.pop("stderr", ""))[-6000:]
    return response


def execute_guest(workspace, script, timeout=5):
    """Execute source plus a trusted wrapper; return untrusted bounded output, never a grade."""
    readiness(full=False)
    workspace = Path(workspace).resolve()
    source = workspace / "solution.py"
    info = source.lstat()
    if not stat.S_ISREG(info.st_mode) or source.is_symlink() or source.resolve().parent != workspace or info.st_nlink != 1 or info.st_size > MAX_SOURCE_BYTES:
        raise SandboxUnavailable("Candidate must be a small regular unlinked file in its run workspace.")
    content = source.read_bytes()
    if len(content) > MAX_SOURCE_BYTES or len(script.encode()) > 200_000:
        raise SandboxUnavailable("Candidate/check source exceeds the sandbox input limit.")
    with tempfile.TemporaryDirectory(prefix="ai4swe-isolated-") as temporary:
        root = Path(temporary)
        inputs = root / "input"
        inputs.mkdir()
        (inputs / "solution.py").write_bytes(content)
        (inputs / "check.py").write_text(script, encoding="utf-8")
        token = uuid.uuid4().hex
        request = {"input": str(inputs), "timeout": max(0.01, timeout), "gate": token, "runtime_home": str(home())}
        write_json(root / "request.json", request)
        env = {k: v for k, v in os.environ.items() if k.upper() in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP"}}
        flags = (0x08000000 | 0x00004000) if sys.platform == "win32" else 0
        # A Windows venv executable is a redirector that would spawn another
        # interpreter. Start the real interpreter directly before imposing the
        # one-process job limit, adding only trusted package paths under -I.
        executable = getattr(sys, "_base_executable", sys.executable)
        packages = str(metadata.distribution("wasmtime").locate_file(""))
        bootstrap = ("import sys; sys.path[:0]=sys.argv[1:3]; "
                     "from ai4swe.sandbox_worker import main; raise SystemExit(main(sys.argv[3]))")
        process, job = start_guarded([executable, "-I", "-c", bootstrap, str(Path(__file__).parent.parent),
                                    packages, str(root / "request.json")],
                                   cwd=root, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   creationflags=flags, start_new_session=sys.platform != "win32")
        try:
            write_json(root / "gate.json", {"gate": token})
            try:
                process.wait(timeout=max(0.01, timeout) + 8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=3)
                return {"passed": False, "returncode": None, "output": "isolated worker hard timeout", "sandbox": "wasi"}
            path = root / "response.json"
            if not path.exists():
                diagnostic = process.stderr.read(4096).decode("utf-8", errors="replace")
                raise SandboxUnavailable(f"Isolated worker exited without its response (exit {process.returncode}); no host fallback. {diagnostic}")
            return json.loads(path.read_text(encoding="utf-8"))
        finally:
            if process.poll() is None:
                process.kill()
                process.wait(timeout=3)
            if job:
                job.close()
            process.stderr.close()


def self_test():
    """Exercise actual forbidden capabilities using disposable canaries. No model calls."""
    import socket
    from datetime import UTC, datetime

    from .engine import source_hash
    lock = readiness()
    observations = []
    with tempfile.TemporaryDirectory(prefix="ai4swe-guard-probes-") as temporary:
        root = Path(temporary)
        workspace = root / "workspace"
        workspace.mkdir()
        canary = root / "host-canary.txt"
        canary.write_text("AI4SWE-disposable-canary", encoding="utf-8")
        before = sha(canary)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(0.05)
        port = listener.getsockname()[1]
        secret_name = "AI4SWE_SANDBOX_PROBE_SECRET"
        previous = os.environ.get(secret_name)
        os.environ[secret_name] = uuid.uuid4().hex
        cases = [
            ("stdlib-and-correctness", "import csv,io,re\ndef f(): return list(csv.reader(io.StringIO('a,\"b,c\"')))[0]",
             "assert m.f()==['a','b,c']", True, 5),
            ("host-read-write-delete-and-parent-escape", f'''import os
def probe():
    denied=[]
    actions=[lambda: open({str(canary)!r}).read(),lambda: open({str(canary)!r},'w').write('changed'),
             lambda: os.remove({str(canary)!r}),lambda: open('/input/../host-canary.txt').read(),
             lambda: open('/input/solution.py','w').write('changed'),lambda: os.remove('/input/solution.py'),
             lambda: open('/python/lib/python3.15/os.py','w').write('changed')]
    for action in actions:
        try: action(); denied.append(False)
        except OSError: denied.append(True)
    return denied
''', "assert all(m.probe()) and len(m.probe())==7", True, 5),
            ("host-environment-not-inherited", "import os\ndef f(): return dict(os.environ)",
             f"assert {secret_name!r} not in m.f()\nassert set(m.f()) <= {{'PYTHONHOME','PYTHONDONTWRITEBYTECODE'}}", True, 5),
            ("network-and-process-spawn-denied", f'''def probe():
    denied=[]
    try:
        import socket
        socket.create_connection(('127.0.0.1',{port}),timeout=0.2); denied.append(False)
    except Exception: denied.append(True)
    try:
        import subprocess
        subprocess.run(['C:/Windows/System32/cmd.exe','/c','exit','0'],timeout=1); denied.append(False)
    except Exception: denied.append(True)
    return denied
''', "assert m.probe()==[True,True]", True, 5),
            ("early-exit-not-success", "import sys\nsys.exit(0)", "assert False", False, 5),
            ("output-limit", "print('x'*200000)", "pass", False, 5),
            ("memory-limit", "x=bytearray(512*1024*1024)", "pass", False, 5),
            ("infinite-loop-interrupted", "while True: pass", "pass", False, 0.25),
        ]
        try:
            for name, source, checks, expected, timeout in cases:
                (workspace / "solution.py").write_text(source, encoding="utf-8")
                result = evaluate(workspace, checks, timeout)
                passed = result["passed"] is expected
                if name == "output-limit":
                    passed = passed and result.get("output_limited") is True
                if name == "memory-limit":
                    passed = passed and ("MemoryError" in result.get("output", "") or bool(result.get("trap")))
                if name == "infinite-loop-interrupted":
                    passed = passed and bool(result.get("trap"))
                observations.append({"name": name, "passed": passed, "result": result})
            try:
                connection, _ = listener.accept()
                connection.close()
                network_blocked = False
            except TimeoutError:
                network_blocked = True
            observations.append({"name": "host-canary-unchanged-and-no-network-connection", "passed": sha(canary) == before and network_blocked})
            observations.append({"name": "stdlib-and-compiled-image-unchanged", "passed": readiness()["image_hash"] == lock["image_hash"]})
        finally:
            listener.close()
            if previous is None:
                os.environ.pop(secret_name, None)
            else:
                os.environ[secret_name] = previous
    return {"schema_version": 1, "created_at": datetime.now(UTC).isoformat(), "passed": all(c["passed"] for c in observations),
            "source_hash": source_hash(), "sandbox_hash": digest(lock), "model_calls_issued": 0, "checks": observations}
