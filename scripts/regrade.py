"""Re-grade stored candidates in the read-only WASI sandbox and compare with the frozen grade.

Uses the same calls as the campaign controller (compact_campaign.Runner.finish_job): the
public examples with ``public=True`` and every private group, each with a 15 s timeout, on
the exact task definition from tasks/<tier>/. Never calls a model. Requires the sandbox:

    pip install -e ".[sandbox]"
    python -m ai4swe sandbox prepare          # downloads the pinned CPython-WASI build, checks SHA-256

    python scripts/regrade.py data/compact-mid-measurement-20261128 --first 5
    python scripts/regrade.py data/compact-measurement-20261124-v2 --jobs 0007-repair-route-r1-solo-haiku-low
    python scripts/regrade.py data/compact-implement-measurement-20261128-v2 --failed

Exit status 0 when every re-graded group has the same pass/fail and passed-case count as
the stored result. ``fuel_used`` (Wasmtime instruction fuel) varies slightly between runs of
the same candidate (at most about 0.1% in our checks), so it is reported as a relative difference only.
"""

from __future__ import annotations

import argparse
import json
import sys
import tempfile
from pathlib import Path

import committed

from ai4swe.grading import check_cases


def grade(task, source):
    with tempfile.TemporaryDirectory(prefix="ai4swe-regrade-") as work:
        workspace = Path(work)
        (workspace / "solution.py").write_text(source, encoding="utf-8")
        checks = {"public": check_cases(workspace, task.entrypoint, task.public_cases, timeout=15, public=True)}
        for key, cases in task.private_cases.items():
            checks[key] = check_cases(workspace, task.entrypoint, cases, timeout=15)
    return checks


def compare(stored, fresh):
    groups = {}
    for key in sorted(set(stored) | set(fresh)):
        a, b = stored.get(key, {}), fresh.get(key, {})
        groups[key] = {
            "passed": [a.get("passed"), b.get("passed")],
            "passed_cases": [a.get("passed_cases"), b.get("passed_cases")],
            "cases": [a.get("cases"), b.get("cases")],
            "fuel_used": [a.get("fuel_used"), b.get("fuel_used")],
        }
    same = all(g["passed"][0] == g["passed"][1] and g["passed_cases"][0] == g["passed_cases"][1]
               and g["cases"][0] == g["cases"][1] for g in groups.values())
    fuel = max((abs(b - a) / a for a, b in (g["fuel_used"] for g in groups.values()) if a and b), default=None)
    return same, fuel, groups


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("campaign", help="data/<campaign> folder or campaign name")
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--jobs", nargs="+", help="job ids")
    selection.add_argument("--failed", action="store_true", help="every graded candidate that failed")
    selection.add_argument("--all", action="store_true", help="every graded candidate (slow)")
    selection.add_argument("--first", type=int, default=5, help="first N graded candidates (default 5)")
    parser.add_argument("--json", help="write the comparison to this file")
    args = parser.parse_args(argv)
    tier = committed.tier(args.campaign)
    records = [r for r in committed.records(args.campaign) if r["candidate_graded"]]
    if args.jobs:
        wanted = set(args.jobs)
        records = [r for r in records if r["job_id"] in wanted]
        missing = wanted - {r["job_id"] for r in records}
        if missing:
            raise SystemExit(f"No graded candidate for: {', '.join(sorted(missing))}")
    elif args.failed:
        records = [r for r in records if not r["result"]["success"]]
    elif not args.all:
        records = records[: args.first]
    rows, mismatches = [], 0
    for record in records:
        task = committed.task(tier, record["task"])
        same, fuel, groups = compare(record["result"]["checks"], grade(task, record["candidate_source"]))
        mismatches += not same
        rows.append({"job_id": record["job_id"], "stored_status": record["result"]["status"],
                     "same_grade": same, "max_relative_fuel_difference": fuel, "groups": groups})
        drift = "" if fuel is None else f", max fuel difference {100 * fuel:.3f}%"
        print(f"{record['job_id']}: stored {record['result']['status']}, "
              f"{'same grade' if same else 'DIFFERENT GRADE'}{drift}", flush=True)
    summary = {"campaign": committed.campaign_dir(args.campaign).name, "regraded": len(rows),
               "same_grade": len(rows) - mismatches,
               "max_relative_fuel_difference": max((r["max_relative_fuel_difference"] or 0 for r in rows), default=None)}
    print(json.dumps(summary))
    if args.json:
        Path(args.json).write_text(json.dumps({**summary, "rows": rows}, indent=2) + "\n", encoding="utf-8")
    return 1 if mismatches else 0


if __name__ == "__main__":
    sys.exit(main())
