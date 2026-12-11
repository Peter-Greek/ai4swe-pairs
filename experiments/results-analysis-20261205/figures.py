"""Figures for the Dec 5 deep analysis. Reads the CSVs written by analyze.py; writes fig-*.png.

Palette (validated with the dataviz validator, light mode): one fixed color per model everywhere.
Diverging scale for planner effects: red (worse) <-> neutral gray <-> blue (better).
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.colors import LinearSegmentedColormap  # noqa: E402

OUT = Path(__file__).resolve().parent
MODEL = {"haiku": "#257de0", "hydrogen": "#f47230", "luna": "#00b894", "opus": "#f2a600"}
INK, INK2, GRID = "#191919", "#666666", "#e6e6e6"
DIV = LinearSegmentedColormap.from_list("div", ["#ec4647", "#efefef", "#257de0"])
TIER_LABEL = {"T1": "T1 repair (Nov 24)", "T2": "T2 implement (Nov 28)", "T3": "T3 mid (Nov 28)",
              "T4": "T4 implement2 + Opus (Dec 4)"}
MARK = {"T1": "o", "T2": "s", "T3": "^", "T4": "D"}
plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 9, "axes.edgecolor": GRID, "axes.labelcolor": INK2,
                     "xtick.color": INK2, "ytick.color": INK2, "axes.titlecolor": INK, "axes.titlesize": 10,
                     "axes.spines.top": False, "axes.spines.right": False})


def short(cfg):
    return cfg.replace("-low", " L").replace("-medium", " M")


def grid(ax, axis="both"):
    ax.grid(True, axis=axis, color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


cells = pd.read_csv(OUT / "planner_effects.csv")
trials = pd.read_csv(OUT / "coding_trials_all.csv")
items = pd.read_csv(OUT / "item_analysis.csv")
cond = pd.read_csv(OUT / "success_by_condition.csv")

# ---- Fig 1: planner effect heatmaps (pair minus coder's solo, percentage points) per tier
fig, axes = plt.subplots(1, 4, figsize=(15.5, 4.2), gridspec_kw={"width_ratios": [6, 6, 3.4, 3.4], "wspace": 0.42})
for ax, tier in zip(axes, ["T1", "T2", "T3", "T4"]):
    g = cells[cells["tier"] == tier]
    planners = sorted(g["planner"].unique(), key=lambda s: (s.startswith("opus"), s))
    coders = sorted(g["coder"].unique())
    M = np.full((len(planners), len(coders)), np.nan)
    for _, row in g.iterrows():
        M[planners.index(row["planner"]), coders.index(row["coder"])] = 100 * row["delta"]
    ax.imshow(np.ma.masked_invalid(M), cmap=DIV, vmin=-40, vmax=40, aspect="auto")
    for i in range(len(planners)):
        for j in range(len(coders)):
            if np.isnan(M[i, j]):
                ax.text(j, i, "solo", ha="center", va="center", color=INK2, fontsize=7)
                continue
            v = M[i, j]
            sig = bool(g[(g["planner"] == planners[i]) & (g["coder"] == coders[j])]["ci_excludes_zero"].iat[0])
            ax.text(j, i, f"{v:+.0f}" + ("*" if sig else ""), ha="center", va="center", fontsize=7.5,
                    color="#ffffff" if abs(v) >= 28 else INK, fontweight="bold" if sig else "normal")
    ax.set_xticks(range(len(coders)))
    ax.set_xticklabels([short(c) for c in coders], rotation=45, ha="right")
    ax.set_yticks(range(len(planners)))
    ax.set_yticklabels([short(p) for p in planners])
    ax.set_title(TIER_LABEL[tier], loc="left")
    ax.set_xlabel("coder")
    for s in ax.spines.values():
        s.set_visible(False)
axes[0].set_ylabel("planner")
sm = plt.cm.ScalarMappable(cmap=DIV, norm=plt.Normalize(-40, 40))
cb = fig.colorbar(sm, ax=axes, fraction=0.015, pad=0.01)
cb.set_label("pair minus coder's solo success (pp)", color=INK2)
cb.outline.set_visible(False)
fig.suptitle("Planner effect per planner/coder cell. * = 95% bootstrap CI excludes 0 (instances resampled)",
             x=0.01, ha="left", color=INK, fontsize=10)
fig.savefig(OUT / "fig-1-planner-effects.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# ---- Fig 2: the apparent "stronger planner helps more" link is a baseline artifact
c = cells.copy()
c["delta_w"] = c["delta"] - c.groupby(["tier", "coder"])["delta"].transform("mean")
c["planner_w"] = c["planner_solo_rate"] - c.groupby(["tier", "coder"])["planner_solo_rate"].transform("mean")
fig, (a1, a2) = plt.subplots(1, 2, figsize=(10.5, 4.0))
for ax, x, y, title, xl in (
        (a1, "gap", "delta", "(a) Across cells: planner minus coder solo rate", "ability gap (planner solo - coder solo)"),
        (a2, "planner_w", "delta_w", "(b) Same coder held fixed (demeaned within tier and coder)",
         "planner solo rate, relative to the coder's other planners")):
    for model, col in MODEL.items():
        for tier, mk in MARK.items():
            g = c[(c["coder_model"] == model) & (c["tier"] == tier)]
            if len(g):
                ax.scatter(100 * g[x], 100 * g[y], s=34, marker=mk, color=col, edgecolor="#ffffff", linewidth=1.2,
                           label=None)
    k, b0 = np.polyfit(100 * c[x], 100 * c[y], 1)
    xs = np.linspace(100 * c[x].min(), 100 * c[x].max(), 10)
    ax.plot(xs, k * xs + b0, color=INK2, linewidth=1.5, linestyle="--")
    ax.axhline(0, color=INK2, linewidth=0.8)
    grid(ax)
    ax.set_title(title, loc="left")
    ax.set_xlabel(xl + " (pp)")
    ax.set_ylabel("planner effect (pp)" if ax is a1 else "planner effect, demeaned (pp)")
handles = [plt.Line2D([], [], marker="o", linestyle="", color=col, label=f"coder: {m}") for m, col in MODEL.items()
           if m != "opus"]
handles += [plt.Line2D([], [], marker=mk, linestyle="", color=INK2, label=t) for t, mk in MARK.items()]
fig.legend(handles=handles, loc="lower center", ncol=7, frameon=False, bbox_to_anchor=(0.5, -0.06), fontsize=8)
a1.text(0.02, 0.96, "Spearman 0.41 (p<0.001)", transform=a1.transAxes, va="top", color=INK)
a2.text(0.02, 0.96, "Spearman 0.16 (p=0.18)", transform=a2.transAxes, va="top", color=INK)
fig.savefig(OUT / "fig-2-gap-artifact.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# ---- Fig 3: item informativeness (share of configurations solving each task instance)
fig, ax = plt.subplots(figsize=(8.5, 2.9))
rng = np.random.default_rng(680)
for i, tier in enumerate(["T1", "T2", "T3", "T4"]):
    g = items[items["tier"] == tier]
    y = i + rng.uniform(-0.18, 0.18, len(g))
    ax.scatter(100 * g["p_solved"], y, s=30, color="#257de0", edgecolor="#ffffff", linewidth=1.2)
    n_all = int((g["p_solved"] == 1).sum())
    ax.text(101.5, i, f"{n_all}/{len(g)} solved by every configuration", va="center", color=INK, fontsize=8)
ax.set_yticks(range(4))
ax.set_yticklabels([TIER_LABEL[t] for t in ["T1", "T2", "T3", "T4"]])
ax.set_xlim(35, 100.8)
ax.invert_yaxis()
grid(ax, "x")
ax.set_xlabel("configurations that solved the task instance (%)")
ax.set_title("Ceiling effect: most task instances are solved by nearly every configuration", loc="left")
fig.savefig(OUT / "fig-3-item-ceiling.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# ---- Fig 4: plan length by planner model against the 1,200-character cap
pl = trials[trials["plan_chars"].notna() & (trials["rerun"] == 0)]
fig, axes = plt.subplots(1, 4, figsize=(12, 2.8), sharey=False)
bins = np.arange(0, 1250, 50)
for ax, (model, col) in zip(axes, MODEL.items()):
    v = pl.loc[pl["planner_model"] == model, "plan_chars"].clip(upper=1200)
    ax.hist(v, bins=bins, color=col, edgecolor="#ffffff", linewidth=1)
    ax.axvline(1200, color=INK, linewidth=1, linestyle="--")
    share = (v >= 1200).mean()
    ax.set_title(f"{model} plans (n={len(v)})\n{share:.0%} reach the cap", loc="left", fontsize=9)
    ax.set_xlabel("plan length (characters)")
    grid(ax, "y")
axes[0].set_ylabel("plans")
fig.suptitle("Plan length versus the 1,200-character cap (dashed)", x=0.01, ha="left", color=INK, fontsize=10, y=1.08)
fig.savefig(OUT / "fig-4-plan-length.png", dpi=200, bbox_inches="tight")
plt.close(fig)

# ---- Fig 5: T4 cost versus success per condition
t4 = cond[(cond["tier"] == "T4")].copy()
t4["coder_model"] = t4["coder"].str.split("-").str[0]
fig, ax = plt.subplots(figsize=(7.5, 4.2))
for _, row in t4.iterrows():
    mk = {"direct": "s", "solo": "o", "pair": "^"}[row["workflow"]]
    ax.scatter(row["mean_tokens"] / 1000, 100 * row["rate"], s=60, marker=mk, color=MODEL[row["coder_model"]],
               edgecolor="#ffffff", linewidth=1.5, zorder=3)
for _, row in t4.iterrows():
    if row["workflow"] != "pair" or row["rate"] <= 0.76:
        ax.annotate(row["condition"].replace("-low", "").replace("-plans-", " plans "),
                    (row["mean_tokens"] / 1000, 100 * row["rate"]), xytext=(5, 3), textcoords="offset points",
                    fontsize=7, color=INK)
grid(ax)
ax.set_xlabel("mean tokens per workflow (thousands)")
ax.set_ylabel("success (%)")
ax.set_title("T4 (Dec 4): cost and success per condition. Color = coder; shape = workflow", loc="left")
handles = [plt.Line2D([], [], marker="o", linestyle="", color=col, label=f"coder: {m}") for m, col in MODEL.items()]
handles += [plt.Line2D([], [], marker=mk, linestyle="", color=INK2, label=w)
            for w, mk in (("direct", "s"), ("solo", "o"), ("pair", "^"))]
ax.legend(handles=handles, frameon=False, fontsize=7.5, loc="upper center", bbox_to_anchor=(0.5, -0.14), ncol=7)
fig.savefig(OUT / "fig-5-t4-cost.png", dpi=200, bbox_inches="tight")
plt.close(fig)
print("figures written")
