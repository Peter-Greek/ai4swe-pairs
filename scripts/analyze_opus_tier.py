"""Pre-registered analysis of the Opus-planner coding tier (docs/opus-tier-preregistration.md).

Reads the campaign queue database read-only (and the earlier tiers for the pooled secondary), reuses the
estimator of scripts/analyze_compact.py and writes analysis.md / analysis.json into the campaign folder.

    .venv/Scripts/python.exe scripts/analyze_opus_tier.py experiments/compact-opus-measurement-20261205
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import statistics
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("analyze_compact", HERE / "analyze_compact.py")
base = importlib.util.module_from_spec(spec)
spec.loader.exec_module(base)

STRONG = "opus-low"
CODERS = ("luna-low", "haiku-low", "hydrogen-low")
EARLIER = ["experiments/compact-mid-measurement-20261128", "experiments/compact-implement-measurement-20261128-v2",
           "experiments/compact-measurement-20261124-v2"]


def index(rows):
    return {(r["task"], r["condition"]): r for r in rows if r["done"]}


def collect(rows, fn, metric):
    """fn(row, index) -> reference value or None; differences grouped by (tier, task)."""
    done = index(rows)
    diffs = defaultdict(list)
    for r in rows:
        if not r["done"]:
            continue
        reference = fn(r, done, metric)
        if reference is not None:
            diffs[(r["tier"], r["task"])].append(float(r[metric]) - reference)
    return diffs


def reference_condition(name):
    def fn(r, done, metric):
        target = name(r)
        other = done.get((r["task"], target)) if target else None
        return float(other[metric]) if other is not None else None
    return fn


def opus_vs_solo(r):
    return "solo-" + r["coder"] if r["planner"] == STRONG and r["coder"] in CODERS else None


def small_vs_solo(r):
    return "solo-" + r["coder"] if r["planner"] in CODERS and r["coder"] in CODERS and r["planner"] != r["coder"] else None


def solo_vs_direct(r):
    return "direct-" + r["coder"] if r["condition"] == "solo-" + r["coder"] and r["coder"] in CODERS else None


def opus_vs_direct(r):
    return "direct-" + r["coder"] if r["planner"] == STRONG and r["coder"] in CODERS else None


def opus_vs_small_planners(r, done, metric):
    if r["planner"] != STRONG or r["coder"] not in CODERS:
        return None
    others = [done.get((r["task"], p + "-plans-" + r["coder"])) for p in CODERS if p != r["coder"]]
    others = [o for o in others if o is not None]
    return statistics.fmean(float(o[metric]) for o in others) if others else None


def opus_solo_vs_coder_solo(r, done, metric):
    if r["condition"] != "solo-" + STRONG:
        return None
    others = [done.get((r["task"], "solo-" + c)) for c in CODERS]
    others = [o for o in others if o is not None]
    return statistics.fmean(float(o[metric]) for o in others) if others else None


CONTRASTS = {
    "PRIMARY opus-planned pair vs coder solo": reference_condition(opus_vs_solo),
    "opus planner vs mean small planner (same coder)": opus_vs_small_planners,
    "small cross-model pair vs coder solo": reference_condition(small_vs_solo),
    "solo vs direct": reference_condition(solo_vs_direct),
    "opus-planned pair vs direct": reference_condition(opus_vs_direct),
    "opus solo vs mean coder solo (descriptive)": opus_solo_vs_coder_solo,
}


def per_coder(rows):
    out = {}
    for coder in CODERS:
        subset = [r for r in rows if r["coder"] == coder]
        out[coder] = {name: base.bootstrap(collect(subset, CONTRASTS[name], "success"))
                      for name in list(CONTRASTS)[:3]}
    return out


def table(rows, key):
    return base.groups([r for r in rows if r["done"]], key)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("campaign")
    args = parser.parse_args()
    folder = Path(args.campaign)
    _, rows = base.load(folder)
    done = [r for r in rows if r["done"]]
    value = {"finished": len(done), "planned": len(rows),
             "status": dict(Counter(r["status"] for r in done)),
             "by_condition": table(rows, lambda r: r["condition"]),
             "by_coder": table(rows, lambda r: r["coder"]),
             "by_family": table(rows, lambda r: r["family"]),
             "contrasts": {}, "per_coder": per_coder(rows)}
    for name, fn in CONTRASTS.items():
        for metric in ("success", "partial"):
            value["contrasts"][f"{name}/{metric}"] = base.bootstrap(collect(rows, fn, metric))
    everything = list(rows)
    for earlier in EARLIER:
        # In this repository the November tiers live under data/ (the working copy kept them in experiments/).
        path = Path(earlier) if Path(earlier).is_dir() else HERE.parent / "data" / Path(earlier).name
        everything += base.load(path)[1]
    pooled = base.matched([r for r in everything if r["planner"] != STRONG and r["coder"] != STRONG],
                          base.low_cross_vs_low_solo, "success")
    value["pooled small cross-model pairs, four coding tiers"] = {**(base.bootstrap(pooled) or {}),
                                                                  "strata": dict(Counter(k[0] for k in pooled))}
    (folder / "analysis.json").write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")
    lines = [f"# Opus-planner coding tier: analysis ({folder.name})", "",
             f"{value['finished']}/{value['planned']} finished. Status: {value['status']}.",
             "Bootstrap over task instances (4,000 resamples, seed 680). Margin 10 pp.", "",
             "| condition | n | success | partial | median tokens | median s | successes/100K tokens |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for name, g in value["by_condition"].items():
        lines.append(f"| {name} | {g['n']} | {100 * g['success']:.1f}% | {100 * g['partial']:.1f}% | "
                     f"{g['median_tokens']:.0f} | {g['median_seconds']:.1f} | {g['successes_per_100k_tokens']:.2f} |")
    lines += ["", "| contrast | pairs | tasks | mean | 95% CI | 90% CI | one-sided 95% upper | rejects +10 | equivalent | better/worse |",
              "| --- | ---: | ---: | ---: | --- | --- | ---: | :---: | :---: | ---: |"]
    for name, b in {**value["contrasts"], "pooled small pairs (4 tiers)": value["pooled small cross-model pairs, four coding tiers"]}.items():
        if not b or b.get("mean") is None:
            lines.append(f"| {name} | 0 | 0 | | | | | | | |")
            continue
        lines.append(f"| {name} | {b['pairs']} | {b['tasks']} | {base.pp(b['mean'])} | "
                     f"[{base.pp(b['ci95'][0])}, {base.pp(b['ci95'][1])}] | [{base.pp(b['ci90'][0])}, {base.pp(b['ci90'][1])}] | "
                     f"{base.pp(b['upper95_one_sided'])} | {'yes' if b['reject_pair_better_by_margin'] else 'no'} | "
                     f"{'yes' if b['equivalent_within_margin'] else 'no'} | {b['better']}/{b['worse']} |")
    lines += ["", "Per coder (success):", ""]
    for coder, contrasts in value["per_coder"].items():
        parts = [f"{k.split(' vs ')[0]}: {base.pp(v['mean'])} [{base.pp(v['ci95'][0])}, {base.pp(v['ci95'][1])}]"
                 for k, v in contrasts.items() if v]
        lines.append(f"- {coder}: " + "; ".join(parts))
    (folder / "analysis.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
