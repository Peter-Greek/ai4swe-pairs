"""Matched descriptive contrasts; hidden cases never masquerade as repetitions."""

from __future__ import annotations

import statistics


def contrasts(rows, models, conditions):
    variants = {m["id"]: m for m in models}
    available = {(r["task"], r["condition"]): r for r in rows if r["state"] == "done"}
    # Direct and re-run controls are analysed separately; they never act as the matched solo.
    primary = [c for c in conditions if c["planner"] != "none" and not c["id"].endswith("-rerun")]
    controls = {(c["planner"], c["coder"]): c["id"] for c in primary}
    output = []
    for condition in primary:
        planner, coder = condition["planner"], condition["coder"]
        if planner == coder:
            continue
        a, b = variants[planner], variants[coder]
        matching_effort = next(
            m["id"] for m in models if m["provider"] == b["provider"] and m["effort"] == a["effort"]
        )
        baselines = {
            "worker-matched-solo": controls[coder, coder],
            "effort-matched-own-planner": controls[matching_effort, coder],
        }
        for kind, baseline in baselines.items():
            if baseline == condition["id"]:
                continue
            pairs = [
                (r, available[r["task"], baseline])
                for r in rows
                if r["condition"] == condition["id"]
                and r["state"] == "done"
                and (r["task"], baseline) in available
            ]
            counted = [(r, s) for r, s in pairs if r["usage_complete"] and s["usage_complete"]]
            output.append(
                {
                    "condition": condition["id"],
                    "baseline_kind": kind,
                    "baseline": baseline,
                    "matched_workflows": len(pairs),
                    "matched_task_families": len({r["task"].rsplit("-r", 1)[0] for r, _ in pairs}),
                    "success_rate_difference": statistics.mean(
                        int(r["success"]) - int(s["success"]) for r, s in pairs
                    )
                    if pairs
                    else None,
                    "known_usage_matched_workflows": len(counted),
                    "median_active_seconds_difference": statistics.median(
                        r["active_seconds"] - s["active_seconds"] for r, s in counted
                    )
                    if counted
                    else None,
                    "median_context_tokens_difference": statistics.median(
                        r["known_tokens"] - s["known_tokens"] for r, s in counted
                    )
                    if counted
                    else None,
                    "interpretation": "Descriptive matched differences only; four task families, no independence claim for grader cases or repeated variants.",
                }
            )
    return output
