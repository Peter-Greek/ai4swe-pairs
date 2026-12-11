"""Export matched configuration outcomes with whole-task split membership.

This exports observations, never counterfactual optimal-action labels. Prompts,
tool outputs, final-test contents and model hidden reasoning are omitted.
"""
from __future__ import annotations

import hashlib
import json
from collections import defaultdict
from pathlib import Path

from .schema import canonical, write_json


def task_split(task_id, seed=680):
    value = int(hashlib.sha256(f"{seed}:{task_id}".encode()).hexdigest()[:8], 16) % 100
    return "train" if value < 60 else "validation" if value < 80 else "test"


def export_outcomes(batch_root, output):
    batch_root, output = Path(batch_root), Path(output)
    manifest = json.loads((batch_root / "manifest.json").read_text(encoding="utf-8"))
    if manifest["config"]["mode"] != "scored":
        raise ValueError("learning exports require scored evidence; synthetic and pilot outcomes are excluded")
    rows = []
    for planned in manifest["rows"]:
        path = batch_root / "attempts" / planned["run_id"] / "result.json"
        if not path.exists():
            continue
        result = json.loads(path.read_text(encoding="utf-8"))
        rows.append({"task_id": result["task_id"], "split": task_split(result["task_id"]),
                     "repeat": result["repeat"], "condition": result["condition"], "domain": result["domain"],
                     "success": result["success"], "quality": result["quality"], "tokens": result["tokens"],
                     "elapsed_seconds": result["elapsed_seconds"], "actual_usd": result["actual_usd"],
                     "manifest_hash": manifest["manifest_hash"], "label_kind": "observed_outcome"})
    output.mkdir(parents=True, exist_ok=False)
    (output / "outcomes.jsonl").write_text("".join(canonical(r) + "\n" for r in rows), encoding="utf-8")
    groups = defaultdict(set)
    for r in rows:
        groups[r["split"]].add(r["task_id"])
    summary = {"rows": len(rows), "tasks_by_split": {k: sorted(v) for k, v in groups.items()},
               "note": "Whole-task grouping prevents repeat/prefix leakage. Small splits may be empty. No optimal labels are inferred."}
    write_json(output / "export.json", summary)
    return summary
