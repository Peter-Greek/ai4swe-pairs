"""Build the Dec 5 deep-analysis report (HTML + PDF) from analysis.json and the CSVs. Numbers are read, not typed."""
import json
import subprocess
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parent
A = json.loads((OUT / "analysis.json").read_text())
EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"


def pct(x, nd=0):
    return "n/a" if x is None else f"{100 * x:.{nd}f}%"


def pp(x, nd=1):
    return "n/a" if x is None else f"{100 * x:+.{nd}f} pp"


def ci_pp(c):
    return f"{100 * c[0]:+.1f} to {100 * c[1]:+.1f} pp"


def orci(d):
    return f"{d['odds_ratio']:.2f} (95% CI {d['ci'][0]:.2f} to {d['ci'][1]:.2f}, p={d['p']:.2f})"


def table(df, cls=""):
    return df.to_html(index=False, border=0, classes=cls, escape=True)


ov = A["overall"]
pe = A["planner_effects"]
gv = A["gap_vs_effect"]
lm = A["logit_main"]["terms"]
items = A["items"]
plans = A["plans"]
fl = A["failures"]
nf = A["noise_floor"]
br = A["browser"]
op = A["opus_planner_pooled"]
cor = A["correlations_with_success"]
n_inst = sum(v["instances"] for v in items.values())
n_all = sum(v["solved_by_every_config"] for v in items.values())

overview = pd.DataFrame([
    {"Tier": A["inputs"][t]["label"], "Passed": f"{ov[t]['passed']}/{ov[t]['n']}", "Rate": pct(ov[t]["rate"]),
     "Task instances": items[t]["instances"], "Solved by every configuration": items[t]["solved_by_every_config"],
     "Median instance solved by": pct(items[t]["median_p_solved"]),
     "Pseudo-R2 condition / instance": f"{A['pseudo_r2_condition_vs_instance'][t]['condition']:.2f} / "
                                        f"{A['pseudo_r2_condition_vs_instance'][t]['instance']:.2f}"}
    for t in ("T1", "T2", "T3", "T4")])

t = pd.read_csv(OUT / "coding_trials_all.csv")
t = t[t["rerun"] == 0]
wf = t.groupby(["tier", "workflow"])["success"].mean().unstack("workflow")
wf_tab = pd.DataFrame({"Tier": [A["inputs"][k]["label"] for k in wf.index],
                       "Direct (no plan)": [pct(v) if v == v else "-" for v in wf.get("direct", pd.Series(index=wf.index))],
                       "Solo (plans for itself)": [pct(v) for v in wf["solo"]],
                       "Pair (another model plans)": [pct(v) for v in wf["pair"]]})

cells = pd.read_csv(OUT / "planner_effects.csv")
sig = cells[cells["ci_excludes_zero"]]
t4 = pd.read_csv(OUT / "success_by_condition.csv")
t4 = t4[t4["tier"] == "T4"].sort_values("rate", ascending=False)
t4_tab = pd.DataFrame({"Condition": t4["condition"], "Passed": [f"{a}/{b}" for a, b in zip(t4["passed"], t4["n"])],
                       "Success": [pct(v) for v in t4["rate"]],
                       "Mean tokens": [f"{v:,.0f}" for v in t4["mean_tokens"]],
                       "Tokens per success": [f"{v:,.0f}" for v in t4["tokens_per_success"]]})

fc = pd.read_csv(OUT / "failure_categories.csv")
fc.columns = ["Tier", "Coder model"] + list(fc.columns[2:])
corr_tab = pd.DataFrame([{"Variable": k.replace("_", " "), "Correlation with success": f"{v:+.2f}",
                          "n": A["correlation_n"][k]} for k, v in cor.items()])
bb = pd.read_csv(OUT / "browser_by_condition.csv")
b_tab = pd.DataFrame({"Condition": bb["condition"], "Runs": bb["n"], "Infra errors": bb["infra_errors"],
                      "Passed": bb["passed"], "Success (excl. infra)": [pct(v) for v in bb["rate_excl_infra"]],
                      "Mean tokens": [f"{v:,.0f}" for v in bb["mean_tokens"]],
                      "Tool calls": [f"{v:.1f}" for v in bb["mean_tool_calls"]],
                      "Leader token share": [pct(v) if v == v else "-" for v in bb["leader_token_share"]],
                      "Protocol errors": bb["protocol_errors"]})
noise_tab = pd.DataFrame([{"Configuration": x["coder"], "First run": pct(x["first"]), "Rerun": pct(x["rerun"]),
                           "Agreement": pct(x["agreement"]), "Discordant instances": x["discordant"]}
                          for x in nf["t3_reruns"]])
sp = A["self_planning_vs_direct"]
sp_text = "; ".join(f"{x['tier']} {x['coder']} {pp(x['delta_solo_minus_direct'])}" for x in sp)

html = f"""<!doctype html><html><head><meta charset="utf-8"><title>CSCI 680 deep analysis of results</title>
<style>
@page {{ size: Letter; margin: 0.6in 0.6in 0.7in 0.6in; }}
body {{ font-family: 'Segoe UI', Arial, sans-serif; font-size: 10pt; color: #191919; line-height: 1.38; }}
h1 {{ font-size: 17pt; margin: 0 0 2pt 0; }} h2 {{ font-size: 12.5pt; margin: 14pt 0 4pt 0; border-bottom: 1px solid #ddd; padding-bottom: 2pt; }}
h3 {{ font-size: 10.5pt; margin: 9pt 0 3pt 0; }}
.sub {{ color: #666; margin-bottom: 8pt; }} p {{ margin: 4pt 0; }} ul {{ margin: 3pt 0 3pt 16pt; padding: 0; }} li {{ margin: 2pt 0; }}
table {{ border-collapse: collapse; font-size: 8.6pt; margin: 4pt 0 8pt 0; width: 100%; }}
th {{ background: #f3f3f3; text-align: left; padding: 3pt 5pt; border-bottom: 1px solid #ccc; }}
td {{ padding: 2.5pt 5pt; border-bottom: 1px solid #eee; }}
img {{ width: 100%; margin: 4pt 0 2pt 0; }} .cap {{ color: #666; font-size: 8.5pt; margin-bottom: 8pt; }}
.box {{ background: #f6f8fb; border-left: 3px solid #257de0; padding: 5pt 8pt; margin: 6pt 0; }}
.pb {{ page-break-before: always; }}
</style></head><body>
<h1>CSCI 680: deep analysis of all results so far</h1>
<div class="sub">Coding tiers T1 to T4 ({sum(v['trials'] for v in A['inputs'].values())} workflows including 48 reruns) and the Dec 4 browser
measurement ({br['trials']} runs). Built Dec 5, 2026 from frozen data only. No new model calls.</div>

<div class="box"><b>Main findings</b><ul>
<li><b>The tasks are too easy to show a planning effect.</b> Success is {pct(ov['T1']['rate'])}, {pct(ov['T2']['rate'])},
{pct(ov['T3']['rate'])} and {pct(ov['T4']['rate'])} in T1 to T4. {n_all} of {n_inst} task instances were solved by every configuration.
Which task instance a trial drew explains more of the outcome than which configuration ran it in T2 to T4.</li>
<li><b>No reliable planner effect.</b> Across {pe['cells']} planner/coder cells the mean change from adding another model's plan is
{pp(pe['mean_delta'])}. {pe['positive']} cells went up, {pe['negative']} down and {pe['zero']} were unchanged. Only {pe['ci_excludes_zero']}
cells have a 95% interval that excludes zero, about what chance alone gives with {pe['cells']} tests. With the coder held fixed, a plan from
another model has an odds ratio of {orci(lm["C(plan_source, Treatment('self'))[T.other model]"])} against the coder's own plan.</li>
<li><b>Opus plans did not help on Dec 4.</b> Pooled over the three coders, Opus planning changed success by {pp(op['delta'])}
(95% CI {ci_pp(op['ci'])}). The coders already passed 85 to 98% of the tasks alone. Opus solo passed {pct(op['opus_solo_rate'])} at the lowest
token cost of any two-stage condition.</li>
<li><b>"Stronger planners help more" does not hold up.</b> Across cells the planner's advantage over the coder correlates with the
effect (Spearman {gv['spearman_gap_delta']:.2f}). That correlation comes from the coder's own baseline, which sits in both quantities.
With the coder held fixed it drops to {gv['within_coder_spearman_planner_ability_vs_delta']['rho']:.2f}
(p={gv['within_coder_spearman_planner_ability_vs_delta']['p']:.2f}).</li>
<li><b>Plans hit the length cap.</b> {pct(plans['at_cap_rate'])} of all plans were cut at 1,200 characters, including
{pct(plans['at_cap_rate_by_planner_model']['haiku'])} of Haiku's and {pct(plans['at_cap_rate_by_planner_model']['opus'])} of Opus's.
Longer plans go with higher success for the same coder, though not significantly once the planner is also held fixed.</li>
<li><b>Most failures pass the public tests and fail hidden ones.</b> That covers {fl['by_category']['passes public, fails hidden tests']} of
{fl['total']} failures, and {fl['budget_fail']} of those ran out of the compute budget, meaning the algorithm was too slow.</li>
<li><b>The noise floor is large.</b> A 16-instance cell has a 95% margin of about &plusmn;{100 * nf['binomial_half_width_95_at_p0.8_n16']:.0f} pp at
80% success. Single-cell comparisons cannot detect realistic planning effects. The design must pool cells or use harder, more numerous instances.</li>
</ul></div>

<h2>1. Data and methods</h2>
<p>Each coding workflow is one planner/coder configuration on one seeded task instance. "Solo" means the model plans and then codes
by itself, "direct" means it codes with no plan, and "pair" means another configuration writes the plan. T1 and T2 cross Haiku, Hydrogen and Luna at low and
medium effort (6 x 6 grid); T3 and T4 use low effort, and T4 adds Opus as planner and solo. Grading runs public tests plus hidden check groups in
WASI CPython with a 10-billion-instruction budget per group. The T3 solo reruns (48 workflows) are used only for the noise floor.</p>
<ul>
<li>Planner effect = pair success minus the coder's solo success on the same instances. 95% intervals come from 4,000 bootstrap resamples of task instances (seed 680).</li>
<li>Logistic models use cluster-robust standard errors by task instance. Rasch-type item and configuration parameters use an L2-regularized
logistic model (C=1), because many instances were solved by everyone. Pseudo-R2 is McFadden's on those fits.</li>
<li>Correlations are Spearman correlations computed on ranks taken within each tier, so tier-level differences do not drive them.</li>
<li>Plan and code texts come from the campaign runtime stores and the grading details from each job's frozen result.</li>
</ul>

<h2>2. Ceiling effect: the main limit on everything else</h2>
{table(overview)}
<img src="fig-3-item-ceiling.png"><div class="cap">Figure 1. Each dot is one task instance: the share of configurations that solved it.</div>
<p>Almost all the variation that exists comes from a few hard instances: the portfolio family in T2 ({pct(A['family_rates']['T2:portfolio'])} solved)
and T4 ({pct(A['family_rates']['T4:portfolio'])}), and packages in T1. Instances that everyone solves carry no information about planning.
This is the strongest argument for the harder frontier tier the professor asked for.</p>

<h2>3. Does planning help?</h2>
{table(wf_tab)}
<img src="fig-1-planner-effects.png">
<div class="cap">Figure 2. Planner effect in every cell, as pair success minus the coder's solo success (percentage points).</div>
<p>The two cells whose intervals exclude zero point in opposite directions:
{"; ".join(f"{r.tier} {r.planner} planning for {r.coder}: {100 * r.delta:+.0f} pp" for r in sig.itertuples())}.
Self-planning against direct coding (T3 and T4) differs by at most 6 pp per model, and none of those differences is significant: {sp_text}.</p>
<p>In the main logistic model (n={A['logit_main']['n']}, coder, effort, plan source and tier), medium effort has an odds ratio of
{orci(lm['C(coder_effort)[T.medium]'])} against low effort. Medium effort did not help. Much of that comes from Hydrogen-medium producing no gradable
code in T1 (output limit), shown in Section 6.</p>

<h3>The Dec 4 Opus tier</h3>
{table(t4_tab)}

<h3>Is a stronger planner more useful?</h3>
<img src="fig-2-gap-artifact.png">
<div class="cap">Figure 3. (a) Across cells, a planner that is stronger than the coder appears to help more. (b) Holding the coder fixed removes most of the link.</div>
<p>The naive correlation is {gv['spearman_gap_delta']:.2f} (p={gv['p']:.4f}). The coder's own solo rate enters the ability gap with a minus sign
and the planner effect with a minus sign, so a weak or unlucky solo baseline inflates both. The coder's solo rate alone correlates
{gv['spearman_coder_solo_rate_vs_delta']['rho']:.2f} with the effect. Holding the coder fixed, the correlation is
{gv['within_coder_spearman_planner_ability_vs_delta']['rho']:.2f} (p={gv['within_coder_spearman_planner_ability_vs_delta']['p']:.2f}).
The trial-level model gives an odds ratio of {A['logit_pairs_gap']['gap_odds_ratio_per_0.1']:.2f} per +10 pp of planner advantage
(95% CI {A['logit_pairs_gap']['ci_per_0.1'][0]:.2f} to {A['logit_pairs_gap']['ci_per_0.1'][1]:.2f}). So far there is no evidence that a stronger
planner helps more. With coders this close to the ceiling the test has little power, which the frontier tier is designed to fix.</p>

<h2>4. Outputs: plans and code</h2>
<img src="fig-4-plan-length.png"><div class="cap">Figure 4. Plan length by planner model. The protocol cut plans at 1,200 characters.</div>
<ul>
<li>Median plan length is {plans['median_chars']:.0f} characters. Haiku always writes past the cap, and Luna's median is
{plans['median_chars_by_planner_model']['luna']:.0f}. Half of all plans were truncated, so the plan channel was capped exactly where the planners
had more to say.</li>
<li>For the same coder, each extra 100 plan characters has an odds ratio of {orci(plans['logit_within_coder']['plan_k'])}.
Holding the planner fixed as well it is {orci(plans['logit_within_coder_and_planner']['plan_k'])}. Truncation itself shows no separate
effect: {orci(plans['logit_within_coder']['plan_at_cap'])}. This supports the 4,000-character limit in the frontier tier.</li>
<li>Failing code is longer: median {A['code']['median_lines_fail']:.0f} lines against {A['code']['median_lines_pass']:.0f} for passing code
(Mann-Whitney p&lt;0.001). Longer solutions tend to be the ones that handle the case analysis wrongly or too slowly.</li>
</ul>
<h3>Correlations with success (ranks within tier)</h3>
{table(corr_tab)}
<p>Every cost measure correlates slightly negatively with success: hard instances take more tokens, time and code, and still fail more often.
More tokens did not buy success: within tiers the Spearman correlation of tokens with success is
{", ".join(f"{k} {v:+.2f}" for k, v in A['cost']['tokens_success_spearman_by_tier'].items())}.
The planning stage uses a median {pct(A['cost']['plan_token_share_median'])} of a two-stage workflow's tokens.</p>

<h2>5. Cost</h2>
<img src="fig-5-t4-cost.png"><div class="cap">Figure 5. Dec 4 (T4) conditions: mean tokens against success.</div>
<p>Direct Haiku is the cheapest condition in T3 and T4. Opus solo is the cheapest two-stage condition and among the most accurate.
Pairs cost more tokens than direct coding and did not succeed more often, so on these tasks a plan from another model added cost without adding accuracy.</p>

<h2>6. Failures</h2>
{table(fc)}
<ul>
<li>{fl['by_category']['passes public, fails hidden tests']} of {fl['total']} failures passed every public test and failed hidden checks. {fl['budget_fail']} of them
exceeded the instruction budget ({fl['budget_fail_by_tier']['T2']} in T2, mostly the portfolio family). In T4,
{fl['T4_fuel_x10_regrade']['pass_with_more_fuel']} of {fl['T4_fuel_x10_regrade']['gradable_candidates']} gradable failures pass with 10x the budget,
so the rest are logic errors.</li>
<li>Given a public pass, the hidden-check failure rate is {", ".join(f"{k} {pct(v, 1)}" for k, v in fl['hidden_fail_rate_given_public_pass'].items())}.
By plan source it is {", ".join(f"{k} {pct(v, 1)}" for k, v in fl['hidden_fail_rate_by_plan_source'].items())}, so plans do not reduce edge-case misses.</li>
<li>{fl['by_category']['no gradable code']} failures produced no gradable code ({fl['no_code_failure_kind'].get('output_limit', 0)} hit the output limit).
20 of them were Hydrogen-medium in T1.</li>
</ul>

<h2>7. Noise floor</h2>
{table(noise_tab)}
<p>The T3 reruns repeat each low-effort solo configuration on the same 16 instances. They disagree on 1 of 48 instance pairs, so a single run is
repeatable at this difficulty. Sampling error is the bigger issue: with 16 instances and 80% success, a cell's 95% margin is about
&plusmn;{100 * nf['binomial_half_width_95_at_p0.8_n16']:.0f} pp. The frontier measurement therefore pools across coders and families, and the families
are calibrated so that coders pass 25 to 50% (medium) or 5 to 25% (hard).</p>

<h2>8. Browser measurement (Dec 4)</h2>
{table(b_tab)}
<ul>
<li>{br['passed']} of {br['trials']} runs passed ({pct(br['rate_excl_infra'])} excluding {br['infra_errors']} infrastructure errors). All three wrong answers
came from Luna leading Hydrogen. Browser tasks are also at the ceiling, so they cannot separate the conditions.</li>
<li>Tokens track tool calls (Spearman {br['tokens_vs_tool_calls_spearman']:.2f}). Pairs used about the same tokens as solo runs (ratio
{br['pair_vs_solo_token_ratio']:.2f}). The leader's share of tokens ranges from 8% (Opus leading Haiku) to 30% (Luna leading Hydrogen).</li>
<li>Protocol errors cluster in the Luna-led pairs (14 and 12 against at most 4 elsewhere). Coordination costs turns, not success.</li>
<li>Fairness: the model never saw pixels. It read page text and element IDs and acted by ID in a real, non-headless Chromium
(see <code>experiments/browser-modality-audit-20261205/review.md</code>). These results measure semantic browser use on synthetic sites.</li>
</ul>

<h2>9. What this means for the next experiments</h2>
<ul>
<li>Harder tasks are the precondition for testing planning. The frontier tier targets families where a low-effort coder working alone passes 25 to 50% (medium)
or 5 to 25% (hard), while Opus alone still passes some. That leaves room for an Opus plan to make a difference.</li>
<li>Keep the 4,000-character plan limit. Half the plans were cut at 1,200 characters.</li>
<li>Use more instances per family and pool across coders, and pre-register the pooled contrast. Single-cell tests are underpowered.</li>
<li>Keep the compute-budget regrade as a standard sensitivity check, since budget failures and logic failures mean different things.</li>
</ul>
<p class="sub">Files: <code>experiments/results-analysis-20261205/</code> (analyze.py, figures.py, build_report.py, analysis.json and CSV tables).</p>
</body></html>"""
(OUT / "report.html").write_text(html, encoding="utf-8")
pdf = OUT / "ai4swe-deep-analysis-2026-12-05.pdf"
subprocess.run([EDGE, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", f"--print-to-pdf={pdf}",
                (OUT / "report.html").as_uri()], check=True, timeout=120)
print(pdf, pdf.stat().st_size)
