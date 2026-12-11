"""Deep analysis of all frozen CSCI 680 results (coding tiers T1-T4 and the Dec 4 browser measurement).

Read-only: frozen trials/calls CSVs, the campaign runtime stores (plans, code, per-check grading) and the
fuel-regrade file. No model calls. Run with the Anaconda Python 3.8 (pandas, scipy, statsmodels, sklearn):
    python analyze.py
Writes tables (*.csv), analysis.json and data for the figures into this folder.
"""
import json
import os
import sqlite3
import warnings
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.formula.api as smf
from scipy import stats
from sklearn.linear_model import LogisticRegression

warnings.filterwarnings("ignore")
OUT = Path(__file__).resolve().parent
EXP = OUT.parent
STORES = Path(os.environ["LOCALAPPDATA"]) / "AI4SWE" / "campaigns"
SEED, RESAMPLES = 680, 4000
PLAN_CAP = 1200
FUEL_LIMIT = 10_000_000_000

TIERS = [  # key, label, frozen folder, runtime store
    ("T1", "T1 repair (Nov 24)", "compact-measurement-20261124-v2", "compact-measurement-20261124-v2-c53134a015f8"),
    ("T2", "T2 implement (Nov 28)", "compact-implement-measurement-20261128-v2",
     "compact-implement-measurement-20261128-v2-286878fd649c"),
    ("T3", "T3 mid (Nov 28)", "compact-mid-measurement-20261128", "compact-mid-measurement-20261128-b03215040d26"),
    ("T4", "T4 implement2 + Opus (Dec 4)", "coding-opus-tier-20261204/measurement", "measurement-b36474e3b3be"),
]
TIER_LABEL = {k: label for k, label, _, _ in TIERS}


def wilson(k, n, z=1.96):
    if n == 0:
        return (np.nan, np.nan)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (c - h, c + h)


def r(x, nd=4):
    if x is None or (isinstance(x, float) and not np.isfinite(x)):
        return None
    return round(float(x), nd)


# ---------------------------------------------------------------- assemble the coding table
def load_tier(key, folder, store):
    t = pd.read_csv(EXP / folder / "trials.csv")
    t["tier"] = key
    t["success"] = t["success"].astype(str).eq("True").astype(int)
    for col in ("public_passed", "private_passed"):
        t[col] = t[col].astype(str).eq("True").astype(int)
    calls = pd.read_csv(EXP / folder / "calls.csv")
    agg = calls.groupby(["job", "stage"]).agg(tokens=("known_tokens", "sum"), seconds=("seconds", "sum"),
                                              attempts=("id", "count")).unstack("stage")
    agg.columns = [f"{stage}_{m}" for m, stage in agg.columns]
    t = t.merge(agg, left_on="id", right_index=True, how="left")
    con = sqlite3.connect(f"file:{(STORES / store / 'state.sqlite3').as_posix()}?mode=ro", uri=True)
    ph = pd.read_sql("select job, stage, value from phases", con)
    jobs = pd.read_sql("select id, result from jobs", con)
    con.close()
    ph["text"] = ph["value"].map(lambda v: json.loads(v) if isinstance(v, str) else None)
    texts = ph.pivot(index="job", columns="stage", values="text")
    t["plan_text"] = t["id"].map(texts.get("plan", pd.Series(dtype=object)))
    t["code_text"] = t["id"].map(texts.get("code", pd.Series(dtype=object)))
    checks = {}
    for jid, res in zip(jobs["id"], jobs["result"]):
        if isinstance(res, str):
            checks[jid] = json.loads(res).get("checks") or {}
    t["checks"] = t["id"].map(lambda j: checks.get(j, {}))
    return t


def model_of(name):
    return None if name == "none" else name.split("-")[0]


def effort_of(name):
    return None if name == "none" else name.split("-")[1]


frames = [load_tier(k, f, s) for k, _, f, s in TIERS]
df = pd.concat(frames, ignore_index=True)
df["family"] = df["task"].str.split("-").str[1]
df["instance"] = df["tier"] + ":" + df["task"]
df["rerun"] = df["condition"].str.endswith("-rerun").astype(int)
df["workflow"] = np.where(df["planner"].eq("none"), "direct",
                          np.where(df["planner"].eq(df["coder"]), "solo", "pair"))
df["coder_model"] = df["coder"].map(model_of)
df["coder_effort"] = df["coder"].map(effort_of)
df["planner_model"] = df["planner"].map(model_of)
df["plan_chars"] = df["plan_text"].map(lambda s: len(s) if isinstance(s, str) else np.nan)
df.loc[df["workflow"].eq("direct"), "plan_chars"] = np.nan
df["plan_at_cap"] = (df["plan_chars"] >= PLAN_CAP).astype(float).where(df["plan_chars"].notna())
df["has_code"] = df["code_text"].map(lambda s: isinstance(s, str) and bool(s.strip())).astype(int)
df["code_lines"] = df["code_text"].map(lambda s: s.count("\n") + 1 if isinstance(s, str) and s.strip() else np.nan)
df["groups_total"] = df["checks"].map(len)
df["groups_failed"] = df["checks"].map(lambda c: sum(1 for v in c.values() if not v.get("passed")))
df["budget_fail"] = df["checks"].map(
    lambda c: int(any((not v.get("passed")) and (v.get("fuel_used") or 0) >= FUEL_LIMIT for v in c.values())))
df["plan_tokens"] = df.get("plan_tokens", pd.Series(np.nan, index=df.index))
df["code_tokens"] = df.get("code_tokens", pd.Series(np.nan, index=df.index))


def failure_category(row):
    if row["success"]:
        return "passed"
    if not row["has_code"] or not row["groups_total"]:
        return "no gradable code"
    if not row["public_passed"]:
        return "fails public tests"
    return "passes public, fails hidden tests"


df["failure_category"] = df.apply(failure_category, axis=1)
main = df[df["rerun"].eq(0)].copy()  # reruns are used only for the noise floor

# solo (two-stage, self-planned) success of each configuration in each tier = its "ability" in that tier
solo_rate = main[main["workflow"].eq("solo")].groupby(["tier", "coder"])["success"].mean()
main["coder_solo_rate"] = [solo_rate.get((t, c), np.nan) for t, c in zip(main["tier"], main["coder"])]
main["planner_solo_rate"] = [solo_rate.get((t, p), np.nan) for t, p in zip(main["tier"], main["planner"])]
main["gap"] = main["planner_solo_rate"] - main["coder_solo_rate"]

keep = ["id", "tier", "task", "family", "instance", "condition", "workflow", "planner", "coder", "planner_model",
        "coder_model", "coder_effort", "rerun", "success", "public_passed", "private_passed", "failure_category",
        "failure_kind", "budget_fail", "groups_total", "groups_failed", "known_tokens", "plan_tokens", "code_tokens",
        "active_seconds", "plan_chars", "plan_at_cap", "code_lines"]
df[keep].to_csv(OUT / "coding_trials_all.csv", index=False)

A = {"inputs": {k: {"label": lab, "folder": f, "store": s, "trials": int((df["tier"] == k).sum())}
                for k, lab, f, s in TIERS}}

# ---------------------------------------------------------------- A. success by condition
rows = []
for (tier, cond), g in df.groupby(["tier", "condition"]):
    k, n = int(g["success"].sum()), len(g)
    lo, hi = wilson(k, n)
    rows.append({"tier": tier, "condition": cond, "workflow": g["workflow"].iat[0], "planner": g["planner"].iat[0],
                 "coder": g["coder"].iat[0], "n": n, "passed": k, "rate": k / n, "ci_lo": lo, "ci_hi": hi,
                 "mean_tokens": g["known_tokens"].mean(), "mean_seconds": g["active_seconds"].mean(),
                 "tokens_per_success": g["known_tokens"].sum() / k if k else np.nan})
cond = pd.DataFrame(rows)
cond.to_csv(OUT / "success_by_condition.csv", index=False)
A["overall"] = {t: {"passed": int(g["success"].sum()), "n": len(g), "rate": r(g["success"].mean())}
                for t, g in main.groupby("tier")}

# ---------------------------------------------------------------- B. planner effects (bootstrap over instances)
rng = np.random.default_rng(SEED)


def paired_delta(a, b):
    """a, b: Series indexed by instance (success 0/1). Mean difference with instance bootstrap."""
    common = a.index.intersection(b.index)
    d = (a.loc[common] - b.loc[common]).to_numpy(float)
    if len(d) == 0:
        return (np.nan, np.nan, np.nan, 0)
    boots = d[rng.integers(0, len(d), size=(RESAMPLES, len(d)))].mean(axis=1)
    return (d.mean(), np.quantile(boots, 0.025), np.quantile(boots, 0.975), len(d))


def by_instance(g):
    return g.groupby("instance")["success"].mean()


cells = []
for tier, g in main.groupby("tier"):
    for coder in sorted(g["coder"].unique()):
        solo = g[(g["workflow"] == "solo") & (g["coder"] == coder)]
        if solo.empty:
            continue
        base = by_instance(solo)
        for planner in sorted(g.loc[(g["workflow"] == "pair") & (g["coder"] == coder), "planner"].unique()):
            pair = g[(g["workflow"] == "pair") & (g["coder"] == coder) & (g["planner"] == planner)]
            d, lo, hi, n = paired_delta(by_instance(pair), base)
            cells.append({"tier": tier, "planner": planner, "coder": coder, "planner_model": model_of(planner),
                          "coder_model": model_of(coder), "n_instances": n, "pair_rate": pair["success"].mean(),
                          "solo_rate": solo["success"].mean(), "delta": d, "ci_lo": lo, "ci_hi": hi,
                          "planner_solo_rate": solo_rate.get((tier, planner), np.nan),
                          "gap": solo_rate.get((tier, planner), np.nan) - solo["success"].mean(),
                          "headroom": 1 - solo["success"].mean(),
                          "ci_excludes_zero": bool(lo > 0 or hi < 0)})
cells = pd.DataFrame(cells)
cells.to_csv(OUT / "planner_effects.csv", index=False)
A["planner_effects"] = {
    "cells": len(cells), "mean_delta": r(cells["delta"].mean()),
    "positive": int((cells["delta"] > 0).sum()), "negative": int((cells["delta"] < 0).sum()),
    "zero": int((cells["delta"] == 0).sum()), "ci_excludes_zero": int(cells["ci_excludes_zero"].sum()),
    "ci_excludes_zero_cells": cells.loc[cells["ci_excludes_zero"], ["tier", "planner", "coder", "delta"]]
    .round(4).to_dict("records")}

# self-planning value: solo (plan then code) vs direct (code only), tiers with direct rows
selfplan = []
for tier, g in main.groupby("tier"):
    for coder in sorted(g.loc[g["workflow"] == "direct", "coder"].unique()):
        d, lo, hi, n = paired_delta(by_instance(g[(g["workflow"] == "solo") & (g["coder"] == coder)]),
                                    by_instance(g[(g["workflow"] == "direct") & (g["coder"] == coder)]))
        selfplan.append({"tier": tier, "coder": coder, "delta_solo_minus_direct": r(d), "ci": [r(lo), r(hi)],
                         "n": n})
A["self_planning_vs_direct"] = selfplan

# Opus as planner (T4): pooled over the three coders, stratified by coder
t4 = main[main["tier"] == "T4"]
op = []
for coder in ("haiku-low", "hydrogen-low", "luna-low"):
    a = by_instance(t4[(t4["planner"] == "opus-low") & (t4["coder"] == coder)])
    b = by_instance(t4[(t4["workflow"] == "solo") & (t4["coder"] == coder)])
    op.append((a - b).dropna())
opd = np.concatenate([x.to_numpy(float) for x in op])
boots = np.array([np.concatenate([x.to_numpy(float)[rng.integers(0, len(x), len(x))] for x in op]).mean()
                  for _ in range(RESAMPLES)])
A["opus_planner_pooled"] = {"delta": r(opd.mean()), "ci": [r(np.quantile(boots, .025)), r(np.quantile(boots, .975))],
                            "opus_solo_rate": r(solo_rate.get(("T4", "opus-low")))}

# ---------------------------------------------------------------- C. does a stronger planner help more?
c = cells.dropna(subset=["gap", "delta"])
rho, p_rho = stats.spearmanr(c["gap"], c["delta"])
rho_h, p_h = stats.spearmanr(c["headroom"], c["delta"])
ols = smf.ols("delta ~ gap + headroom", data=c).fit(cov_type="HC3")
A["gap_vs_effect"] = {
    "cells": len(c), "spearman_gap_delta": r(rho), "p": r(p_rho), "spearman_headroom_delta": r(rho_h), "p_headroom": r(p_h),
    "ols_HC3": {name: {"coef": r(ols.params[name]), "ci": [r(ols.conf_int().loc[name, 0]), r(ols.conf_int().loc[name, 1])],
                       "p": r(ols.pvalues[name])} for name in ols.params.index},
    "r2": r(ols.rsquared),
    "mean_delta_stronger_planner": r(c.loc[c["gap"] > 0, "delta"].mean()),
    "n_stronger": int((c["gap"] > 0).sum()),
    "mean_delta_weaker_planner": r(c.loc[c["gap"] < 0, "delta"].mean()),
    "n_weaker": int((c["gap"] < 0).sum()),
    "mean_delta_equal": r(c.loc[c["gap"] == 0, "delta"].mean()), "n_equal": int((c["gap"] == 0).sum())}
# The coder's solo rate sits in both gap (minus) and delta (minus): a noisy baseline alone makes them correlate.
# Within-coder test: demean delta and the planner's solo rate inside each (tier, coder) and correlate those.
c = c.copy()
c["delta_w"] = c["delta"] - c.groupby(["tier", "coder"])["delta"].transform("mean")
c["planner_w"] = c["planner_solo_rate"] - c.groupby(["tier", "coder"])["planner_solo_rate"].transform("mean")
cw = c[c.groupby(["tier", "coder"])["delta"].transform("count") > 1]
rw, pw = stats.spearmanr(cw["planner_w"], cw["delta_w"])
rc, pc = stats.spearmanr(c["coder_solo_rate" if "coder_solo_rate" in c else "solo_rate"], c["delta"])
A["gap_vs_effect"]["within_coder_spearman_planner_ability_vs_delta"] = {"rho": r(rw), "p": r(pw), "cells": len(cw)}
A["gap_vs_effect"]["spearman_coder_solo_rate_vs_delta"] = {"rho": r(rc), "p": r(pc)}

# ---------------------------------------------------------------- D. logistic models (cluster-robust by instance)
m = main.copy()
m["plan_source"] = m["workflow"].map({"direct": "none", "solo": "self", "pair": "other model"})
m["coder_cfg"] = m["coder"]
groups = pd.factorize(m["instance"])[0]
logit_rows = {}
try:
    fit = smf.glm("success ~ C(coder_model) + C(coder_effort) + C(plan_source, Treatment('self')) + C(tier)",
                  data=m, family=__import__("statsmodels.api").api.families.Binomial()).fit(
        cov_type="cluster", cov_kwds={"groups": groups})
    ci = fit.conf_int()
    for name in fit.params.index:
        logit_rows[name] = {"odds_ratio": r(np.exp(fit.params[name])), "ci": [r(np.exp(ci.loc[name, 0])),
                            r(np.exp(ci.loc[name, 1]))], "p": r(fit.pvalues[name])}
    A["logit_main"] = {"n": int(fit.nobs), "terms": logit_rows}
except Exception as exc:  # separation or convergence
    A["logit_main"] = {"error": str(exc)}
pairs_only = m[m["workflow"] == "pair"].dropna(subset=["gap"])
try:
    g2 = pd.factorize(pairs_only["instance"])[0]
    fit2 = smf.glm("success ~ C(coder) + C(tier) + gap", data=pairs_only,
                   family=__import__("statsmodels.api").api.families.Binomial()).fit(
        cov_type="cluster", cov_kwds={"groups": g2})
    ci2 = fit2.conf_int()
    A["logit_pairs_gap"] = {"n": int(fit2.nobs), "gap_odds_ratio_per_1.0": r(np.exp(fit2.params["gap"])),
                            "gap_odds_ratio_per_0.1": r(np.exp(0.1 * fit2.params["gap"])),
                            "ci_per_0.1": [r(np.exp(0.1 * ci2.loc["gap", 0])), r(np.exp(0.1 * ci2.loc["gap", 1]))],
                            "p": r(fit2.pvalues["gap"])}
except Exception as exc:
    A["logit_pairs_gap"] = {"error": str(exc)}

# ---------------------------------------------------------------- E. item analysis (Rasch-type, per tier)
items_out, ability_out, varshare = [], [], {}


def loglik(y, p):
    p = np.clip(p, 1e-9, 1 - 1e-9)
    return float(np.sum(y * np.log(p) + (1 - y) * np.log(1 - p)))


for tier, g in main.groupby("tier"):
    X_c = pd.get_dummies(g["condition"]).astype(float)
    X_i = pd.get_dummies(g["instance"]).astype(float)
    y = g["success"].to_numpy()
    lls = {}
    for name, X in (("condition", X_c), ("instance", X_i), ("both", pd.concat([X_c, X_i], axis=1))):
        mdl = LogisticRegression(C=1.0, max_iter=5000).fit(X, y)
        lls[name] = loglik(y, mdl.predict_proba(X)[:, 1])
        if name == "both":
            coef = pd.Series(mdl.coef_[0], index=X.columns)
            for cnd in X_c.columns:
                ability_out.append({"tier": tier, "condition": cnd, "ability_logit": coef[cnd],
                                    "raw_rate": g.loc[g["condition"] == cnd, "success"].mean()})
            for inst in X_i.columns:
                gi = g[g["instance"] == inst]
                rest = g[g["instance"] != inst].groupby("condition")["success"].mean()
                si = gi.set_index("condition")["success"]
                disc = stats.pointbiserialr(si, rest.loc[si.index])[0] if si.nunique() > 1 else np.nan
                items_out.append({"tier": tier, "instance": inst, "family": gi["family"].iat[0],
                                  "difficulty_logit": -coef[inst], "p_solved": si.mean(), "n_configs": len(si),
                                  "discrimination_pb": disc})
    p0 = y.mean()
    ll0 = loglik(y, np.full(len(y), p0))
    varshare[tier] = {k: r(1 - v / ll0) for k, v in lls.items()}  # McFadden pseudo-R2 (L2, C=1)
items = pd.DataFrame(items_out)
items.to_csv(OUT / "item_analysis.csv", index=False)
pd.DataFrame(ability_out).to_csv(OUT / "condition_ability.csv", index=False)
A["items"] = {t: {"instances": len(g), "solved_by_every_config": int((g["p_solved"] == 1).sum()),
                  "solved_by_none": int((g["p_solved"] == 0).sum()),
                  "informative": int(((g["p_solved"] > 0) & (g["p_solved"] < 1)).sum()),
                  "median_p_solved": r(g["p_solved"].median()),
                  "hardest": g.nsmallest(3, "p_solved")[["instance", "p_solved"]].round(3).to_dict("records")}
              for t, g in items.groupby("tier")}
A["pseudo_r2_condition_vs_instance"] = varshare
fam = main.groupby(["tier", "family"])["success"].agg(["mean", "count"]).reset_index()
A["family_rates"] = {f"{a}:{b}": r(v) for a, b, v in zip(fam["tier"], fam["family"], fam["mean"])}

# ---------------------------------------------------------------- F. correlations (Spearman, ranks within tier)
num = ["success", "known_tokens", "plan_tokens", "code_tokens", "active_seconds", "plan_chars", "code_lines",
       "coder_solo_rate", "planner_solo_rate"]
ranked = main[num + ["tier"]].copy()
for col in num:
    ranked[col] = ranked.groupby("tier")[col].rank(pct=True)
corr = ranked[num].corr(method="pearson")  # Pearson on within-tier percentile ranks = tier-adjusted Spearman
corr.to_csv(OUT / "correlations_spearman_within_tier.csv")
A["correlations_with_success"] = {k: r(v, 3) for k, v in corr["success"].drop("success").items()}
A["correlation_n"] = {k: int(ranked[["success", k]].dropna().shape[0]) for k in num if k != "success"}

# ---------------------------------------------------------------- G. outputs: plans and code
planned = main[main["plan_chars"].notna()].copy()
cap = planned.groupby(["tier", "planner_model"])["plan_at_cap"].mean().unstack()
cap.to_csv(OUT / "plan_cap_rate.csv")
A["plans"] = {
    "n": len(planned), "median_chars": r(planned["plan_chars"].median()),
    "at_cap_rate": r(planned["plan_at_cap"].mean()),
    "at_cap_rate_by_planner_model": {k: r(v) for k, v in planned.groupby("planner_model")["plan_at_cap"].mean().items()},
    "median_chars_by_planner_model": {k: r(v) for k, v in planned.groupby("planner_model")["plan_chars"].median().items()},
    "success_at_cap": r(planned.loc[planned["plan_at_cap"] == 1, "success"].mean()),
    "success_below_cap": r(planned.loc[planned["plan_at_cap"] == 0, "success"].mean())}
try:
    planned["plan_k"] = planned["plan_chars"] / 100.0
    fit3 = smf.glm("success ~ C(coder) + C(tier) + plan_k + plan_at_cap", data=planned,
                   family=__import__("statsmodels.api").api.families.Binomial()).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(planned["instance"])[0]})
    ci3 = fit3.conf_int()
    A["plans"]["logit_within_coder"] = {
        term: {"odds_ratio": r(np.exp(fit3.params[term])), "ci": [r(np.exp(ci3.loc[term, 0])), r(np.exp(ci3.loc[term, 1]))],
               "p": r(fit3.pvalues[term])} for term in ("plan_k", "plan_at_cap")}
except Exception as exc:
    A["plans"]["logit_within_coder"] = {"error": str(exc)}
try:  # plan length is largely set by the planner model, so also hold the planner fixed
    fit4 = smf.glm("success ~ C(coder) + C(tier) + C(planner) + plan_k", data=planned,
                   family=__import__("statsmodels.api").api.families.Binomial()).fit(
        cov_type="cluster", cov_kwds={"groups": pd.factorize(planned["instance"])[0]})
    ci4 = fit4.conf_int()
    A["plans"]["logit_within_coder_and_planner"] = {
        "plan_k": {"odds_ratio": r(np.exp(fit4.params["plan_k"])),
                   "ci": [r(np.exp(ci4.loc["plan_k", 0])), r(np.exp(ci4.loc["plan_k", 1]))],
                   "p": r(fit4.pvalues["plan_k"])}}
except Exception as exc:
    A["plans"]["logit_within_coder_and_planner"] = {"error": str(exc)}
code = main[main["code_lines"].notna()]
A["code"] = {"median_lines_pass": r(code.loc[code["success"] == 1, "code_lines"].median()),
             "median_lines_fail": r(code.loc[code["success"] == 0, "code_lines"].median()),
             "median_lines_by_coder_model": {k: r(v) for k, v in code.groupby("coder_model")["code_lines"].median().items()}}
u = stats.mannwhitneyu(code.loc[code["success"] == 1, "code_lines"], code.loc[code["success"] == 0, "code_lines"])
A["code"]["mannwhitney_p"] = r(u.pvalue, 6)
fails = main[main["success"] == 0]
fc = pd.crosstab([fails["tier"], fails["coder_model"]], fails["failure_category"])
fc.to_csv(OUT / "failure_categories.csv")
A["failures"] = {"total": len(fails), "by_category": fails["failure_category"].value_counts().to_dict(),
                 "budget_fail": int(fails["budget_fail"].sum()),
                 "budget_fail_by_tier": {t: int(g["budget_fail"].sum()) for t, g in fails.groupby("tier")},
                 "budget_fail_by_category": {k: int(g["budget_fail"].sum()) for k, g in fails.groupby("failure_category")},
                 "no_code_by_coder": fails[fails["failure_category"] == "no gradable code"].groupby(
                     ["tier", "coder"]).size().rename("n").reset_index().to_dict("records"),
                 "no_code_failure_kind": fails.loc[fails["failure_category"] == "no gradable code", "failure_kind"]
                 .fillna("none").value_counts().to_dict(),
                 "by_tier": {t: g["failure_category"].value_counts().to_dict() for t, g in fails.groupby("tier")},
                 "hidden_fail_rate_given_public_pass": {
                     k: r(1 - g.loc[g["public_passed"] == 1, "private_passed"].mean())
                     for k, g in main.groupby("coder_model")},
                 "hidden_fail_rate_by_plan_source": {
                     k: r(1 - g.loc[g["public_passed"] == 1, "private_passed"].mean())
                     for k, g in m.groupby("plan_source")}}
reg = json.loads((EXP / "coding-opus-tier-20261204/measurement/regrade-fuel-x10.json").read_text())
A["failures"]["T4_fuel_x10_regrade"] = {k: reg[k] for k in ("failed_workflows", "gradable_candidates", "pass_with_more_fuel")}

# ---------------------------------------------------------------- H. noise floor (T3 reruns of the solo rows)
t3 = df[df["tier"] == "T3"]
noise = []
for coder in ("haiku-low", "hydrogen-low", "luna-low"):
    a = t3[(t3["condition"] == f"solo-{coder}")].set_index("task")["success"]
    b = t3[(t3["condition"] == f"solo-{coder}-rerun")].set_index("task")["success"].loc[a.index]
    both1, both0 = int(((a == 1) & (b == 1)).sum()), int(((a == 0) & (b == 0)).sum())
    n01, n10 = int(((a == 0) & (b == 1)).sum()), int(((a == 1) & (b == 0)).sum())
    po = (both1 + both0) / len(a)
    pe = a.mean() * b.mean() + (1 - a.mean()) * (1 - b.mean())
    kappa = (po - pe) / (1 - pe) if pe < 1 else np.nan
    mcn = stats.binom_test(min(n01, n10), n01 + n10, 0.5) if (n01 + n10) else 1.0
    noise.append({"coder": coder, "n": len(a), "first": r(a.mean()), "rerun": r(b.mean()), "agreement": r(po),
                  "kappa": r(kappa), "discordant": n01 + n10, "mcnemar_p": r(mcn)})
A["noise_floor"] = {"t3_reruns": noise,
                    "binomial_half_width_95_at_p0.8_n16": r(1.96 * np.sqrt(0.8 * 0.2 / 16)),
                    "pooled_rerun_disagreement": r(np.mean([1 - x["agreement"] for x in noise]))}

# ---------------------------------------------------------------- I. cost
cost = cond[~cond["condition"].str.endswith("-rerun")].copy()
A["cost"] = {t: {"cheapest_per_success": g.nsmallest(3, "tokens_per_success")[["condition", "rate", "tokens_per_success"]]
                 .round(3).to_dict("records")} for t, g in cost.groupby("tier")}
share = main.dropna(subset=["plan_tokens", "code_tokens"])
share = share[share["workflow"] != "direct"]
A["cost"]["plan_token_share_median"] = r((share["plan_tokens"] / (share["plan_tokens"] + share["code_tokens"])).median())
A["cost"]["tokens_success_spearman_by_tier"] = {
    t: r(stats.spearmanr(g["known_tokens"], g["success"])[0], 3) for t, g in main.groupby("tier")}

# ---------------------------------------------------------------- J. browser measurement (Dec 4)
b = pd.read_csv(EXP / "ui-browser-measurement-20261204" / "trials.csv")
b["success"] = b["success"].astype(str).eq("True").astype(int)
b["infra"] = b["status"].eq("error").astype(int)
b["leader_share"] = np.where(b["leader"].ne(b["worker"]), b["leader_tokens"] / b["tokens"], np.nan)
b["workflow"] = np.where(b["condition"].str.startswith("solo"), "solo", "pair")
brow = []
for cnd, g in b.groupby("condition"):
    ok = g[g["infra"] == 0]
    brow.append({"condition": cnd, "n": len(g), "infra_errors": int(g["infra"].sum()), "passed": int(g["success"].sum()),
                 "rate_excl_infra": ok["success"].mean(), "mean_tokens": ok["tokens"].mean(),
                 "mean_tool_calls": ok["tool_calls"].mean(), "mean_turns": ok["turns"].mean(),
                 "mean_seconds": ok["agent_seconds"].mean(), "leader_token_share": ok["leader_share"].mean(),
                 "protocol_errors": int(g["protocol_errors"].sum())})
brow = pd.DataFrame(brow)
brow.to_csv(OUT / "browser_by_condition.csv", index=False)
ok = b[b["infra"] == 0]
bc = ok[["success", "tokens", "tool_calls", "turns", "agent_seconds", "protocol_errors"]].corr(method="spearman")
bc.to_csv(OUT / "browser_correlations_spearman.csv")
A["browser"] = {"trials": len(b), "infra_errors": int(b["infra"].sum()), "passed": int(b["success"].sum()),
                "rate_excl_infra": r(ok["success"].mean()),
                "wrong_answers": b.loc[b["failure"].ne("pass") & b["infra"].eq(0), ["run_id", "condition", "failure"]]
                .to_dict("records"),
                "tokens_vs_tool_calls_spearman": r(bc.loc["tokens", "tool_calls"], 3),
                "seconds_vs_tool_calls_spearman": r(bc.loc["agent_seconds", "tool_calls"], 3),
                "success_vs_tokens_spearman": r(bc.loc["success", "tokens"], 3),
                "pair_vs_solo_token_ratio": r(ok.loc[ok["workflow"] == "pair", "tokens"].mean()
                                              / ok.loc[ok["workflow"] == "solo", "tokens"].mean(), 3),
                "family_rates": {k: r(v) for k, v in ok.groupby("family")["success"].mean().items()}}

(OUT / "analysis.json").write_text(json.dumps(A, indent=2, default=str))
print(json.dumps(A, indent=1, default=str)[:20000])
