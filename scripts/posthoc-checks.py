"""Additional WASI-only artifact diagnostics; never changes official workflow outcomes."""
import argparse
import json
import time
from pathlib import Path

from ai4swe.engine import validate_manifest
from ai4swe.safety import SafetyError
from ai4swe.sandbox import evaluate, sha
from ai4swe.schema import Batch, write_json
from ai4swe.tasks import TASKS


def run(parent, output, max_new=8):
    project = Path(__file__).resolve().parents[1]
    parent, output = Path(parent).resolve(), Path(output).resolve()
    if not parent.is_relative_to(project / "runs") or not output.is_relative_to(project / "experiments"):
        raise SafetyError("Diagnostics must read project runs and write project experiment evidence.")
    if not 1 <= max_new <= 160:
        raise SafetyError("Diagnostic count must be bounded.")
    started, written, skipped = time.monotonic(), [], 0
    for directory in sorted(parent.glob("overnight-coding-*")):
        manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
        batch = Batch.from_dict(manifest["config"])
        validate_manifest(batch, manifest)
        rows = {r["run_id"]: r for r in manifest["rows"]}
        for result_file in sorted((directory / "attempts").glob("*/result.json")):
            result = json.loads(result_file.read_text(encoding="utf-8"))
            row = rows[result["run_id"]]
            if any(row[k] != result[k] for k in ("task_id", "condition", "repeat")):
                raise SafetyError("Diagnostic result identity mismatch.")
            destination = output / batch.name / (row["run_id"] + ".json")
            result_hash = sha(result_file)
            if destination.exists() and json.loads(destination.read_text(encoding="utf-8"))["source_result_sha256"] == result_hash:
                skipped += 1
                continue
            if len(written) >= max_new or time.monotonic() - started >= 240:
                return {"new": len(written), "already_checked": skipped, "files": written, "limited": True}
            task = TASKS[row["task_id"]]
            if task.domain != "coding":
                continue
            workspace = result_file.parent / "workspace"
            checks = {name: evaluate(workspace, code, timeout=5) for name, code in task.final_tests.items()}
            checks["public-regression"] = evaluate(workspace, task.public_tests, timeout=5)
            record = {"evidence_kind": "posthoc-artifact-diagnostic", "official_workflow_status": result["status"],
                      "official_workflow_success": result["success"], "source_result_sha256": result_hash,
                      "candidate_sha256": sha(workspace / "solution.py"), "run_id": row["run_id"],
                      "all_posthoc_checks_passed": all(c["passed"] for c in checks.values()), "checks": checks,
                      "note": "Executed after the original workflow/deadline. Does not reclassify success, official quality, timing or token usage."}
            write_json(destination, record)
            written.append(str(destination))
    return {"new": len(written), "already_checked": skipped, "files": written, "limited": False}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--parent", required=True)
    parser.add_argument("--output", required=True)
    parser.add_argument("--max-new", type=int, default=8)
    args = parser.parse_args()
    print(json.dumps(run(args.parent, args.output, args.max_new)))
