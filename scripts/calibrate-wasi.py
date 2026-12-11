"""Time trusted synthetic checks on this PC without any model or host-code fallback."""
import argparse
import json
import statistics
import tempfile
import time
from pathlib import Path

from ai4swe.engine import machine_info, now, source_hash
from ai4swe.sandbox import evaluate
from ai4swe.schema import write_json


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--repeats", type=int, default=10)
    args = parser.parse_args()
    if not 1 <= args.repeats <= 100:
        raise ValueError("repeats must be in 1..100")
    output = Path(args.output)
    if output.exists():
        raise ValueError("Preserve previous measurements; choose a new output")
    samples = []
    with tempfile.TemporaryDirectory(prefix="ai4swe-wasi-calibration-") as temp:
        workspace = Path(temp)
        (workspace / "solution.py").write_text("def identity(x):\n    return x\n", encoding="utf-8")
        for _ in range(args.repeats):
            started = time.perf_counter()
            result = evaluate(workspace, "assert m.identity(42) == 42", timeout=5)
            elapsed = time.perf_counter() - started
            samples.append({"wall_seconds": elapsed, "guest_seconds": result.get("seconds"),
                            "passed": result["passed"]})
    values = [s["wall_seconds"] for s in samples]
    doc = {"created_at": now(), "source_hash": source_hash(), "evidence_kind": "synthetic-timing",
           "model_calls_issued": 0, "machine": machine_info(), "samples": samples,
           "summary": {"n": len(values), "mean_seconds": statistics.mean(values),
                       "median_seconds": statistics.median(values), "min_seconds": min(values),
                       "max_seconds": max(values), "all_passed": all(s["passed"] for s in samples)}}
    write_json(output, doc)
    print(json.dumps(doc["summary"], indent=2))


if __name__ == "__main__":
    main()
