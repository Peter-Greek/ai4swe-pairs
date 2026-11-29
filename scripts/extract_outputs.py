"""Unpack outputs/<campaign>.jsonl.gz into one folder per workflow for browsing.

    python scripts/extract_outputs.py compact-mid-measurement-20261128 --out extracted/

Writes <out>/<campaign>/<job_id>/plan.txt (if any), candidate.py (if any), meta.json
(everything else: condition, result, per-call requests, usage and outcome).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import committed


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("campaign", help="campaign name or data/<campaign> folder")
    parser.add_argument("--out", default="extracted")
    args = parser.parse_args()
    name = committed.campaign_dir(args.campaign).name
    count = 0
    for record in committed.records(name):
        folder = Path(args.out) / name / record["job_id"]
        folder.mkdir(parents=True, exist_ok=True)
        if record["plan_text"] is not None:
            (folder / "plan.txt").write_text(record["plan_text"], encoding="utf-8")
        if record["candidate_source"] is not None:
            (folder / "candidate.py").write_text(record["candidate_source"], encoding="utf-8")
        meta = {k: v for k, v in record.items() if k not in {"plan_text", "candidate_source"}}
        (folder / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        count += 1
    print(f"{count} workflows -> {Path(args.out) / name}")


if __name__ == "__main__":
    main()
