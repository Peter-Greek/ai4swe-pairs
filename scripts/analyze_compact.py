"""Descriptive, matched and pre-registered analysis of finished compact campaigns.

Reads each committed campaign folder (plan.json rows + results/<job>.json, which are the
queue database's job results verbatim) and writes analysis.md / analysis.json to --out
(default: the first campaign). No model calls. The pre-registered rules for the mid tier
are in docs/mid-tier-preregistration.md. The bootstrap is seeded (seed=680), so the
output is deterministic.

    python scripts/analyze_compact.py data/compact-mid-measurement-20261128 \\
        data/compact-implement-measurement-20261128-v2 data/compact-measurement-20261124-v2 --out <dir>
"""

from __future__ import annotations

import argparse
import json
import random
import statistics
from collections import defaultdict
from pathlib import Path

MARGIN = 0.10  # pre-registered non-superiority / equivalence margin
REPS = 4000


def load(folder):
    folder = Path(folder)
    plan = json.loads((folder / "plan.json").read_text(encoding="utf-8"))
    tier = plan.get("tier", "repair")
    rows = []
    # Original version: SELECT id,task,condition,planner,coder,state,result FROM jobs (rowid order,
    # which equals plan["rows"] order). A job is done exactly when its results file exists.
    for job in plan["rows"]:
        jid, task, condition, planner, coder = (job[k] for k in ("id", "task", "condition", "planner", "coder"))
        path = folder / "results" / (jid + ".json")
        state = "done" if path.is_file() else "pending"
        r = json.loads(path.read_text(encoding="utf-8")) if state == "done" else {}
        private = [v for k, v in (r.get("checks") or {}).items() if k != "public"]
        cases = sum(v.get("cases", 0) for v in private)
        rows.append(
            {
                "id": jid,
                "tier": tier,
                "task": task,
                "family": task.split("-")[1],
                "condition": condition,
                "planner": planner,
                "coder": coder,
                "done": state == "done",
                "success": bool(r.get("success")),
                "status": r.get("status"),
                # Workflows that never produced gradable code score zero partial credit.
                "partial": (sum(v.get("passed_cases", 0) for v in private) / cases) if cases else 0.0,
                "tokens": r.get("known_tokens") or 0,
                "seconds": r.get("active_seconds") or 0,
                "calls": r.get("model_calls"),
            }
        )
    return tier, rows


def role(row):
    if row["planner"] == "none":
        return "direct"
    if row["condition"].endswith("-rerun"):
        return "solo-rerun"
    if row["planner"] == row["coder"]:
        return "solo"
    if row["planner"].rsplit("-", 1)[0] == row["coder"].rsplit("-", 1)[0]:
        return "same-model-mixed-effort"
    return "cross-model"


def low(model):
    return model.endswith("-low")


def solo(model):
    return "solo-" + model


def planned(planner, coder):
    return solo(coder) if planner == coder else planner + "-plans-" + coder


# Each reference function maps a row to the condition id it is compared against, or None.
def pair_vs_coder_solo(r):
    return solo(r["coder"]) if role(r) in {"cross-model", "same-model-mixed-effort"} else None


def low_cross_vs_low_solo(r):
    """Pre-registered pooled primary: low-effort cross-model pairs vs the low coder's solo."""
    ok = role(r) == "cross-model" and low(r["planner"]) and low(r["coder"])
    return solo(r["coder"]) if ok else None


def cross_vs_own_planner(r):
    if role(r) != "cross-model":
        return None
    effort = r["planner"].rsplit("-", 1)[1]
    return planned(r["coder"].rsplit("-", 1)[0] + "-" + effort, r["coder"])


def medium_vs_low_planner(r):
    if r["planner"] == "none" or role(r) == "solo-rerun" or not r["planner"].endswith("-medium"):
        return None
    return planned(r["planner"].rsplit("-", 1)[0] + "-low", r["coder"])


def rerun_vs_solo(r):
    return solo(r["coder"]) if role(r) == "solo-rerun" else None


def solo_vs_direct(r):
    return "direct-" + r["coder"] if role(r) == "solo" else None


def pair_vs_direct(r):
    return "direct-" + r["coder"] if role(r) == "cross-model" else None


CONTRASTS = {
    "pair_vs_coder_solo": pair_vs_coder_solo,
    "low_cross_pair_vs_low_solo": low_cross_vs_low_solo,
    "cross_vs_own_model_planner": cross_vs_own_planner,
    "medium_vs_low_planner": medium_vs_low_planner,
    "solo_rerun_vs_solo (noise floor)": rerun_vs_solo,
    "solo_vs_direct": solo_vs_direct,
    "pair_vs_direct": pair_vs_direct,
}


def matched(rows, reference, metric):
    """Differences grouped by (tier, task instance)."""
    index = {(r["task"], r["condition"]): r for r in rows if r["done"]}
    diffs = defaultdict(list)
    for r in rows:
        target = reference(r) if r["done"] else None
        other = index.get((r["task"], target)) if target else None
        if other is not None:
            diffs[(r["tier"], r["task"])].append(float(r[metric]) - float(other[metric]))
    return diffs


def bootstrap(diffs, seed=680):
    """Percentile bootstrap resampling task instances within each tier."""
    if not diffs:
        return None
    strata = defaultdict(list)
    for key in sorted(diffs):
        strata[key[0]].append(key)
    rng = random.Random(seed)
    means = []
    for _ in range(REPS):
        sample = []
        for keys in strata.values():
            for _ in keys:
                sample.extend(diffs[rng.choice(keys)])
        means.append(statistics.fmean(sample))
    means.sort()
    flat = [d for key in sorted(diffs) for d in diffs[key]]

    def q(p):
        return means[min(REPS - 1, int(p * REPS))]

    mean = statistics.fmean(flat)
    return {
        "mean": mean,
        "ci95": [q(0.025), q(0.975)],
        "ci90": [q(0.05), q(0.95)],
        "upper95_one_sided": q(0.95),
        "pairs": len(flat),
        "tasks": len(diffs),
        "better": sum(d > 0 for d in flat),
        "worse": sum(d < 0 for d in flat),
        "mean_abs": statistics.fmean(abs(d) for d in flat),
        "reject_pair_better_by_margin": q(0.95) < MARGIN,
        "equivalent_within_margin": -MARGIN < q(0.05) and q(0.95) < MARGIN,
    }


def groups(done, key):
    out = defaultdict(list)
    for r in done:
        out[key(r)].append(r)
    return {
        k: {
            "n": len(v),
            "success": statistics.fmean(x["success"] for x in v),
            "partial": statistics.fmean(x["partial"] for x in v),
            "median_tokens": statistics.median(x["tokens"] for x in v),
            "median_seconds": statistics.median(x["seconds"] for x in v),
            "successes_per_100k_tokens": 1e5 * sum(x["success"] for x in v) / max(1, sum(x["tokens"] for x in v)),
        }
        for k, v in sorted(out.items())
    }


def summarize(rows):
    done = [r for r in rows if r["done"]]
    status = defaultdict(int)
    for r in done:
        status[r["status"]] += 1
    out = {
        "planned": len(rows),
        "done": len(done),
        "success": statistics.fmean(r["success"] for r in done) if done else None,
        "partial": statistics.fmean(r["partial"] for r in done) if done else None,
        "status": dict(sorted(status.items())),
        "by_role": groups(done, role),
        "by_coder": groups(done, lambda r: r["coder"]),
        "by_planner": groups(done, lambda r: r["planner"]),
        "by_family": groups(done, lambda r: r["family"]),
        "contrasts": {},
    }
    for name, reference in CONTRASTS.items():
        for metric in ("success", "partial"):
            result = bootstrap(matched(rows, reference, metric))
            if result:
                out["contrasts"][f"{name}/{metric}"] = result
    return out


def pct(x):
    return "n/a" if x is None else f"{100 * x:.1f}%"


def pp(x):
    return f"{100 * x:+.1f}"


def markdown(results):
    lines = [
        "# Compact campaign analysis",
        "",
        "Bootstrap intervals resample task instances (the independent unit), within tier when pooled.",
        f"Pre-registered margin: {MARGIN * 100:.0f} pp. 'Rejects +10' means the one-sided 95% upper bound "
        "of (pair - solo) is below +10 pp; 'equivalent' means the 90% interval lies inside +/-10 pp.",
        "",
    ]
    for name, s in results.items():
        lines += [
            f"## {name}",
            "",
            f"{s['done']}/{s['planned']} finished; success {pct(s['success'])}, mean private-case credit "
            f"{pct(s['partial'])}. Status: {s['status']}.",
            "",
        ]
        for section in ("by_role", "by_coder", "by_planner", "by_family"):
            lines += [
                f"| {section[3:]} | n | success | partial | median tokens | median s | successes/100K tokens |",
                "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
            ]
            for k, v in s[section].items():
                lines.append(
                    f"| {k} | {v['n']} | {pct(v['success'])} | {pct(v['partial'])} | {v['median_tokens']:.0f} | "
                    f"{v['median_seconds']:.1f} | {v['successes_per_100k_tokens']:.2f} |"
                )
            lines.append("")
        lines += [
            "| matched contrast | pairs | tasks | mean | 95% CI | 90% CI | one-sided 95% upper | rejects +10 | equivalent | better/worse |",
            "| --- | ---: | ---: | ---: | --- | --- | ---: | :---: | :---: | ---: |",
        ]
        for k, c in s["contrasts"].items():
            lines.append(
                f"| {k} | {c['pairs']} | {c['tasks']} | {pp(c['mean'])} pp | [{pp(c['ci95'][0])}, {pp(c['ci95'][1])}] | "
                f"[{pp(c['ci90'][0])}, {pp(c['ci90'][1])}] | {pp(c['upper95_one_sided'])} | "
                f"{'yes' if c['reject_pair_better_by_margin'] else 'no'} | {'yes' if c['equivalent_within_margin'] else 'no'} | "
                f"{c['better']}/{c['worse']} |"
            )
        lines.append("")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("campaigns", nargs="+")
    parser.add_argument("--out")
    parser.add_argument("--no-pool", action="store_true")
    args = parser.parse_args()
    results, everything = {}, []
    for folder in args.campaigns:
        _, rows = load(folder)
        everything += rows
        results[Path(folder).name] = summarize(rows)
    if len(args.campaigns) > 1 and not args.no_pool:
        results["pooled (all tiers, stratified)"] = summarize(everything)
    out = Path(args.out or args.campaigns[0])
    (out / "analysis.json").write_text(json.dumps(results, indent=2) + "\n")
    (out / "analysis.md").write_text(markdown(results) + "\n", encoding="utf-8")
    print(markdown(results))


if __name__ == "__main__":
    main()
