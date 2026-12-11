"""Small, bounded VM calibration; public unauthenticated HTTPS, no model calls."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

from ai4swe.engine import source_hash
from ai4swe.schema import write_json
from ai4swe.vm import active, home, sha, ssh

URL = "https://www.gstatic.com/generate_204"
FORMAT = ('{"code":%{http_code},"connect":%{time_connect},"tls":%{time_appconnect},'
          '"first_byte":%{time_starttransfer},"total":%{time_total},"bytes":%{size_download}}')


def measure(curl, destination, proxy=None):
    data = b"x" * (16 * 1024**2)

    def work(count):
        for _ in range(count):
            hashlib.sha256(data).digest()

    start = time.monotonic()
    work(16)
    single = time.monotonic() - start
    start = time.monotonic()
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(work, [4] * 4))
    parallel = time.monotonic() - start
    network = []
    for _ in range(3):
        args = [curl, "-sS", "--max-time", "15", "-o", destination, "-w", FORMAT, URL]
        if proxy:
            args += ["--proxy", proxy]
        result = subprocess.run(args, capture_output=True, text=True, timeout=20)
        network.append({"exit_code": result.returncode, "metrics": json.loads(result.stdout) if result.stdout else None,
                        "error": result.stderr[:200]})
    return {"sha256_256mib_single_seconds": single, "sha256_256mib_4threads_seconds": parallel, "https": network}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    state = active(home())
    if not state or not state.get("running") or state["mode"] == "offline":
        raise SystemExit("A running provision/login VM is needed; this command never starts one.")
    script = Path(__file__).read_text(encoding="utf-8")
    # Transfer only the public measurement function and imports, never host state.
    guest = ("import hashlib,json,subprocess,time\nfrom concurrent.futures import ThreadPoolExecutor\n"
             + "URL=" + repr(URL) + "\nFORMAT=" + repr(FORMAT) + "\n"
             + script[script.index("def measure("):script.index("def main():")]
             + "\nprint(json.dumps(measure('curl','/dev/null','http://127.0.0.1:3128')))\n")
    host = measure("C:/Windows/System32/curl.exe", os.devnull)
    response = ssh(home(), "python3 -", data=guest, timeout=100)
    if response["exit_code"]:
        raise SystemExit("Guest calibration failed: " + response["stderr"][:200])
    record = {"created_utc": datetime.now(UTC).isoformat(), "source_hash": source_hash(),
              "measurement_script_sha256": sha(Path(__file__)), "url": URL,
              "guest_state": {k: state[k] for k in ("mode", "memory_mb", "vcpus", "accelerator")},
              "host": host, "guest": json.loads(response["stdout"]),
              "model_inference_requests": 0, "scope": "Synthetic compute and three tiny HTTPS requests per side"}
    write_json(Path(args.output), record)
    print(json.dumps(record, indent=2))


if __name__ == "__main__":
    main()
