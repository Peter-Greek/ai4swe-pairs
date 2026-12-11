from __future__ import annotations

import csv
import json
import math
from pathlib import Path

from .schema import write_json


def reconcile(batch_root, bill_csv):
    """Attach operator-provided actual USD charges to observed hosted response IDs."""
    root = Path(batch_root)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    hosted = {m["id"] for m in manifest["config"]["models"] if m["provider"] in {"openai", "anthropic"}}
    if not hosted:
        raise ValueError("batch contains no hosted models; local runtime is not an API bill")
    with Path(bill_csv).open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if set(reader.fieldnames or []) != {"request_id", "actual_usd"}:
            raise ValueError("billing CSV needs exactly request_id,actual_usd columns")
        charges = {}
        for row in reader:
            request_id, value = row["request_id"], float(row["actual_usd"])
            if not request_id or request_id in charges or not math.isfinite(value) or value < 0:
                raise ValueError("duplicate/invalid billing row")
            charges[request_id] = value
    runs, known_ids = [], set()
    for row in manifest["rows"]:
        folder = root / "attempts" / row["run_id"]
        result_path = folder / "result.json"
        if not result_path.exists():
            continue
        events = [json.loads(x) for x in (folder / "trajectory.jsonl").read_text(encoding="utf-8").splitlines()]
        requests = [e for e in events if e["event"] == "model_request" and e["model_id"] in hosted]
        responses = [e for e in events if e["event"] == "model_response" and e["model_id"] in hosted]
        ids = [e["usage"].get("request_id", "") for e in responses]
        nonempty = [i for i in ids if i]
        if len(nonempty) != len(set(nonempty)) or known_ids.intersection(nonempty):
            raise ValueError("duplicate hosted response IDs in trajectories")
        known_ids.update(nonempty)
        runs.append((result_path, requests, ids))
    if set(charges) - known_ids:
        raise ValueError("billing CSV has IDs not observed in this batch")
    matched = 0
    for path, requests, ids in runs:
        result = json.loads(path.read_text(encoding="utf-8"))
        complete = bool(requests) and len(requests) == len(ids) and all(i in charges for i in ids)
        result["actual_usd"] = sum(charges[i] for i in ids) if complete else None
        result["billing_reconciliation"] = {"complete": complete, "scope": "hosted charges only",
                                            "known_charged_responses": sum(i in charges for i in ids)}
        write_json(path, result)
        matched += int(complete)
    write_json(root / "billing-reconciliation.json", {"charges": charges, "complete_runs": matched,
                                                       "provenance": "operator-provided billing export; not independently verified"})
    return {"complete_runs": matched, "provided_response_charges": len(charges)}
