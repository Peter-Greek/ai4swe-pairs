"""Trusted bounded worker. Candidate source is executed only by WASI CPython."""
from __future__ import annotations

import json
import sys
import threading
import time
from pathlib import Path

from .sandbox import FUEL, MEMORY_BYTES, OUTPUT_BYTES, engine_config, readiness
from .schema import write_json


def main(request_file):
    request_file = Path(request_file)
    root = request_file.parent
    request = json.loads(request_file.read_text(encoding="utf-8"))
    deadline = time.monotonic() + 10
    while True:
        try:
            if json.loads((root / "gate.json").read_text(encoding="utf-8"))["gate"] == request["gate"]:
                break
        except (ValueError, OSError):
            pass
        if time.monotonic() > deadline:
            return 2
        time.sleep(0.01)
    result = {"returncode": None, "stdout": "", "stderr": "", "sandbox": "wasi", "output_limited": False}
    timer = None
    try:
        import wasmtime
        lock = readiness(full=False, base=request["runtime_home"])
        engine = wasmtime.Engine(engine_config())
        # Only our integrity-checked locally compiled module is deserialized.
        module = wasmtime.Module.deserialize_file(engine, lock["compiled"])
        store = wasmtime.Store(engine)
        store.set_limits(memory_size=MEMORY_BYTES, instances=1, memories=1, table_elements=100_000)
        store.set_fuel(FUEL)
        store.set_epoch_deadline(1)
        wasi = wasmtime.WasiConfig()
        wasi.preopen_dir(lock["image"], "/python", fs_mutable=False)
        wasi.preopen_dir(request["input"], "/input", fs_mutable=False)
        wasi.env = [("PYTHONHOME", "/python"), ("PYTHONDONTWRITEBYTECODE", "1")]
        wasi.argv = ["/python/python.wasm", "-B", "-S", "/input/check.py"]
        buffers = {"stdout": bytearray(), "stderr": bytearray()}

        def output(name):
            def append(data):
                remaining = max(0, OUTPUT_BYTES - sum(len(v) for v in buffers.values()))
                buffers[name].extend(data[:remaining])
                if len(data) > remaining:
                    result["output_limited"] = True
                return len(data)
            return append

        wasi.stdout_custom = output("stdout")
        wasi.stderr_custom = output("stderr")
        store.set_wasi(wasi)
        linker = wasmtime.Linker(engine)
        linker.define_wasi()
        instance = linker.instantiate(store, module)
        timer = threading.Timer(request["timeout"], engine.increment_epoch)
        timer.daemon = True
        timer.start()
        started = time.monotonic()
        try:
            instance.exports(store)["_start"](store)
            result["returncode"] = 0
        except wasmtime.ExitTrap as exc:
            result["returncode"] = exc.code
        except wasmtime.Trap as exc:
            result["trap"] = str(exc)[-1500:]
        finally:
            result.update({name: value.decode("utf-8", errors="replace") for name, value in buffers.items()})
            result["seconds"] = time.monotonic() - started
            result["fuel_used"] = FUEL - store.get_fuel()
            result["guest_memory_limit_bytes"] = MEMORY_BYTES
            result["mounts"] = {"/python": "readonly", "/input": "readonly"}
    except Exception as exc:
        result["trap"] = f"Sandbox worker failure: {type(exc).__name__}: {str(exc)[:1000]}"
    finally:
        if timer:
            timer.cancel()
        write_json(root / "response.json", result)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
