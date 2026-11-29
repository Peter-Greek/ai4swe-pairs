from __future__ import annotations

import csv
import json
import random
from collections import defaultdict
from pathlib import Path

from .schema import digest, write_json


def all_or_missing(rows, field):
    values = [r.get(field) for r in rows]
    return sum(values) if all(v is not None for v in values) else None


def quantile(values, p):
    items = sorted(values)
    if not items:
        return None
    index = (len(items) - 1) * p
    lo = int(index)
    return items[lo] + (items[min(lo + 1, len(items) - 1)] - items[lo]) * (index - lo)


def clustered_interval(rows, samples=2000, seed=680):
    clusters = defaultdict(list)
    for row in rows:
        clusters[row["task_id"]].append(float(row["success"]))
    if len(clusters) < 2:
        return None
    means = [sum(x) / len(x) for x in clusters.values()]
    rng = random.Random(seed)
    draws = [sum(rng.choice(means) for _ in means) / len(means) for _ in range(samples)]
    return [quantile(draws, 0.025), quantile(draws, 0.975)]


def paired_comparison(rows, left, right, samples=2000, seed=680):
    a = {(r["task_id"], r["repeat"]): r for r in rows if r["condition"] == left}
    b = {(r["task_id"], r["repeat"]): r for r in rows if r["condition"] == right}
    shared = sorted(a.keys() & b.keys())
    clusters = defaultdict(list)
    for key in shared:
        clusters[key[0]].append(float(a[key]["success"]) - float(b[key]["success"]))
    means = [sum(v) / len(v) for v in clusters.values()]
    if not means:
        return {"left": left, "right": right, "paired_runs": 0, "tasks": 0, "success_delta": None, "ci95": None}
    rng = random.Random(seed)
    draws = [sum(rng.choice(means) for _ in means) / len(means) for _ in range(samples)] if len(means) >= 2 else []
    return {"left": left, "right": right, "paired_runs": len(shared), "tasks": len(means),
            "success_delta": sum(means) / len(means),
            "ci95": [quantile(draws, 0.025), quantile(draws, 0.975)] if draws else None,
            "unmatched_runs": len(a.keys() ^ b.keys())}


def summarize(rows, planned=None):
    modes = {r["evidence_kind"] for r in rows}
    backends = {r["backend"] for r in rows}
    if len(modes) > 1 or len(backends) > 1:
        raise ValueError("cannot combine evidence kinds or execution backends")
    keys = [(r["task_id"], r["repeat"], r["condition"]) for r in rows]
    if len(set(keys)) != len(keys):
        raise ValueError("duplicate task/repeat/condition results")
    groups = defaultdict(list)
    for row in rows:
        groups[(row["domain"], row["condition"])].append(row)
    output = []
    for (domain, condition), values in sorted(groups.items()):
        successes = sum(r["success"] for r in values)
        seconds = sum(r["elapsed_seconds"] for r in values)
        tokens = all_or_missing(values, "tokens")
        actual = all_or_missing(values, "actual_usd")
        estimated = all_or_missing(values, "estimated_usd")
        output.append({"domain": domain, "condition": condition, "runs": len(values), "successes": successes,
                       "success_rate": successes / len(values), "success_ci95_by_task": clustered_interval(values),
                       "mean_quality": sum(r["quality"] for r in values) / len(values),
                       "total_seconds": seconds, "seconds_per_success": seconds / successes if successes else None,
                       "total_tokens": tokens, "tokens_per_success": tokens / successes if successes and tokens is not None else None,
                       "actual_usd": actual, "actual_usd_per_success": actual / successes if successes and actual is not None else None,
                       "estimated_usd": estimated,
                       "estimated_usd_per_success": estimated / successes if successes and estimated is not None else None,
                       "leader_tokens": sum(r["counters"].get("leader_tokens", 0) for r in values),
                       "coordination_messages": sum(r["coordination_messages"] for r in values),
                       "tool_calls": sum(r["tool_calls"] for r in values)})
    conditions = sorted({r["condition"] for r in rows})
    comparisons = []
    for domain in sorted({r["domain"] for r in rows}):
        subset = [r for r in rows if r["domain"] == domain]
        for left in conditions:
            if "-leads-" not in left:
                continue
            leader, worker = left.split("-leads-", 1)
            for right in (f"solo-{leader}", f"solo-{worker}", f"{worker}-leads-{leader}"):
                if right in conditions:
                    comparisons.append({"domain": domain, **paired_comparison(subset, left, right)})
    cells = defaultdict(list)
    for row in rows:
        cells[(row["task_id"], row["condition"])].append(row)
    return {"evidence_kind": next(iter(modes), "empty"), "backend": next(iter(backends), "empty"),
            "completed": len(rows), "planned": planned, "coverage_complete": planned is not None and len(rows) == planned,
            "groups": output, "paired_comparisons": comparisons,
            "task_cells": [{"task_id": task, "condition": condition, "runs": len(rs),
                            "successes": sum(r["success"] for r in rs), "repeats": sorted(r["repeat"] for r in rs)}
                           for (task, condition), rs in sorted(cells.items())]}


def report(root):
    root = Path(root)
    manifest = json.loads((root / "manifest.json").read_text(encoding="utf-8"))
    if digest({k: v for k, v in manifest.items() if k != "manifest_hash"}) != manifest.get("manifest_hash"):
        raise ValueError("manifest content/hash mismatch")
    rows = []
    for row in manifest["rows"]:
        path = root / "attempts" / row["run_id"] / "result.json"
        if path.exists():
            result = json.loads(path.read_text(encoding="utf-8"))
            if any(result[k] != row[k] for k in ("run_id", "task_id", "condition", "repeat")):
                raise ValueError("result identity mismatch")
            if (result["evidence_kind"] != manifest["config"]["mode"]
                    or result["backend"] != manifest["config"]["backend"]):
                raise ValueError("result evidence kind/backend differs from frozen batch")
            rows.append(result)
    summary = summarize(rows, len(manifest["rows"]))
    summary["manifest_hash"] = manifest["manifest_hash"]
    destination = root / "analysis"
    write_json(destination / "summary.json", summary)
    if summary["groups"]:
        flattened = [{**r, "success_ci95_by_task": json.dumps(r["success_ci95_by_task"])} for r in summary["groups"]]
        with (destination / "summary.csv").open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(flattened[0]))
            writer.writeheader()
            writer.writerows(flattened)
    label = summary["evidence_kind"].upper()
    lines = [f"# AI4SWE results: {label}", "", f"Completed {len(rows)} / {len(manifest['rows'])} planned runs.", ""]
    if summary["evidence_kind"] == "synthetic":
        lines += ["**Scripted infrastructure validation. These results do not measure model performance.**", ""]
    if summary["evidence_kind"] == "pilot":
        lines += ["**Pilot evidence. Prompts, tasks and limits remain subject to revision; exclude from the scored study.**", ""]
    lines += ["| Domain | Condition | Successes | Quality | Seconds / success | Tokens / success |",
              "| --- | --- | ---: | ---: | ---: | ---: |"]
    for r in summary["groups"]:
        seconds = f"{r['seconds_per_success']:.2f}" if r["seconds_per_success"] is not None else "undefined"
        tokens = f"{r['tokens_per_success']:.0f}" if r["tokens_per_success"] is not None else "unavailable"
        lines.append(f"| {r['domain']} | {r['condition']} | {r['successes']}/{r['runs']} | {r['mean_quality']:.2f} | {seconds} | {tokens} |")
    lines += ["", "All attempts, including failures, contribute to per-success totals. Zero-success ratios are undefined.",
              "Actual hosted charges remain unavailable unless reconciled with billing. Configured-rate estimates are separate.",
              "Intervals resample whole tasks; paired comparisons retain matched task/repeat cells.",
              "Four tasks per domain provide limited uncertainty estimates. Synthetic intervals have no scientific interpretation.", "",
              "## Task coverage", "", "| Task | Condition | Successes | Repeats |", "| --- | --- | ---: | --- |"]
    for cell in summary["task_cells"]:
        lines.append(f"| {cell['task_id']} | {cell['condition']} | {cell['successes']}/{cell['runs']} | {cell['repeats']} |")
    (destination / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return summary
