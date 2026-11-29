"""Read the committed campaign data (data/, tasks/, outputs/) without the original runtime folders."""

from __future__ import annotations

import gzip
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def campaign_dir(campaign):
    path = Path(campaign)
    return path if (path / "plan.json").is_file() else ROOT / "data" / str(campaign)


def plan(campaign):
    return json.loads((campaign_dir(campaign) / "plan.json").read_text(encoding="utf-8"))


def tier(campaign):
    return plan(campaign).get("tier", "repair")


def records(campaign):
    """One record per planned workflow, in plan order (see outputs/README.md)."""
    name = campaign_dir(campaign).name
    with gzip.open(ROOT / "outputs" / f"{name}.jsonl.gz", "rt", encoding="utf-8") as handle:
        return [json.loads(line) for line in handle if line.strip()]


def task(tier_name, task_id):
    """The exact Task graded by the controller (identical to the runtime tasks/<id>.json)."""
    from ai4swe import compact_tasks

    data = json.loads((ROOT / "tasks" / tier_name / f"{task_id}.json").read_text(encoding="utf-8"))
    return compact_tasks.thaw(data)
