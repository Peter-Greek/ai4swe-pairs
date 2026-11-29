"""Offline sensitivity re-grade of saved candidates under a larger WASI fuel budget.

The scored result stays the frozen campaign grade. This only asks which failed
candidates were correct but exceeded the fixed compute budget. It never calls a
model and never edits src/: it grades from a temporary source copy whose only
change is the FUEL constant.

Adapted for this repository: failed workflows, their saved candidates and task
definitions are read from the committed outputs/<campaign>.jsonl.gz and tasks/<tier>/
instead of the original queue database and runtime folder. The report is written to
--out (default: data/<campaign>/regrade-fuel-x<N>.json, overwriting the committed copy).

    python scripts/regrade_fuel.py data/compact-implement-measurement-20261128-v2 --multiplier 10 --out regrade.json
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from pathlib import Path

import committed

PROJECT = Path(__file__).resolve().parent.parent


def patched_source(root, multiplier):
    target = root / "ai4swe"
    shutil.copytree(PROJECT / "src/ai4swe", target, ignore=shutil.ignore_patterns("__pycache__"))
    sandbox = target / "sandbox.py"
    text = sandbox.read_text(encoding="utf-8")
    old = "FUEL = 10_000_000_000\n"
    if text.count(old) != 1:
        raise SystemExit("Unexpected sandbox FUEL definition; refusing to guess")
    sandbox.write_text(text.replace(old, f"FUEL = {10_000_000_000 * multiplier}\n"), encoding="utf-8")
    return root


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("campaign")
    parser.add_argument("--multiplier", type=int, default=10)
    parser.add_argument("--out")
    args = parser.parse_args()
    folder = committed.campaign_dir(args.campaign).resolve()
    tier = committed.tier(folder)
    failed = [r for r in committed.records(folder) if r["state"] == "done" and not r["result"].get("success")]
    with tempfile.TemporaryDirectory(prefix="ai4swe-regrade-") as temporary:
        sys.path.insert(0, str(patched_source(Path(temporary), args.multiplier)))
        for name in [m for m in sys.modules if m == "ai4swe" or m.startswith("ai4swe.")]:
            del sys.modules[name]
        from ai4swe import compact_tasks
        from ai4swe.grading import check_cases

        if not Path(compact_tasks.__file__).resolve().is_relative_to(Path(temporary).resolve()):
            raise SystemExit("The patched source copy was not imported; refusing to report fuel results")
        rows = []
        for record in failed:
            jid, original = record["job_id"], record["result"]
            row = {"job": jid, "original_status": original.get("status")}
            if not record["candidate_graded"]:
                rows.append({**row, "regraded": None, "reason": "no saved candidate"})
                continue
            data = json.loads((PROJECT / "tasks" / tier / (record["task"] + ".json")).read_text(encoding="utf-8"))
            task = compact_tasks.thaw(data)
            with tempfile.TemporaryDirectory(prefix="ai4swe-candidate-") as work:
                workspace = Path(work)
                (workspace / "solution.py").write_text(record["candidate_source"], encoding="utf-8")
                groups = {"public": task.public_cases, **task.private_cases}
                checks = {k: check_cases(workspace, task.entrypoint, list(v), timeout=120) for k, v in groups.items()}
            row.update(
                regraded=all(c["passed"] for c in checks.values()),
                fuel_used={k: c.get("fuel_used") for k, c in checks.items()},
                failing_groups=sorted(k for k, c in checks.items() if not c["passed"]),
            )
            rows.append(row)
            print(jid, row["original_status"], "->", "pass" if row["regraded"] else row["failing_groups"])
    summary = {
        "campaign": folder.name,
        "fuel_multiplier": args.multiplier,
        "failed_workflows": len(failed),
        "gradable_candidates": sum(r["regraded"] is not None for r in rows),
        "pass_with_more_fuel": sum(bool(r["regraded"]) for r in rows),
        "note": "Sensitivity only; frozen campaign grades are unchanged.",
        "rows": rows,
    }
    out = Path(args.out) if args.out else folder / f"regrade-fuel-x{args.multiplier}.json"
    out.write_text(json.dumps(summary, indent=2) + "\n")
    print({k: v for k, v in summary.items() if k != "rows"}, "->", out)


if __name__ == "__main__":
    main()
