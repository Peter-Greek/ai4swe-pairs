# UI-2 browser measurement: pre-registered analysis

Written December 4, 2026, after the UI-2 pilot (20 calibration workflows) and **before any call on a
measurement instance**. The plan hash, the selected run IDs and the run order are recorded in
`experiments/ui-browser-measurement-20261204/preregistration.json`, together with this file's SHA-256.
The design was approved by the user on December 4 (`experiments/ui-tasks-v2-20261202/measurement-design-proposal.md`).

## Question

Coding is finished: pooled over 36 task instances, low-effort cross-model pairs minus the coder's solo
was +1.9 pp, with a one-sided 95% upper bound of +6.5 pp. This measurement asks the same question for
browser use: **does a planner/worker pair beat the worker working alone under the same limits?**

## Design (fixed)

- **Instances:** the 16 unseen measurement instances `b2-{invoices,shop,calendar,tickets}-{1..4}`
  (task version `ui-2`). No model has seen them; the pilot used only the `-cal` instances. The
  instance is the unit of independence.
- **Conditions** (low effort, one repeat, 16 workflows each, 80 in total):
  1. `solo-hydrogen-low`
  2. `solo-haiku-low`
  3. `luna-low-leads-hydrogen-low`
  4. `luna-low-leads-haiku-low`
  5. `opus-low-leads-haiku-low` (Claude Opus 5.5 low on the team plan; leader only)
- **Why Luna is only a leader:** in the pilot Luna failed 0/5 executor workflows through Codex. It
  said the listed tools were unavailable, added prose or sent two JSON objects, and its per-call
  Codex overhead (about 9K tokens plus internal multi-request turns) reached the 600K cap. As a leader
  it worked (1/1). Opus is used nowhere except as the leader in condition 5.
- **Limits per workflow (all conditions, frozen `UI2_LIMITS`):** 900 s including 40 s verification,
  44 turns, 36 tool calls, 600K native tokens, 8,192 output tokens per call, 180 s per native call.
  The per-call budget reservation is (context + output + 32,768) x 3. Codex calls require less than
  80% used quota in both windows. All roles of a pair share one workflow budget.
- **Protocol:** unchanged from the pilot (`suite run`, fresh no-egress action VM per workflow, JSON
  actions, host-side grading of saved state). The leader delegates; the worker acts and reports;
  the leader sees the worker's observations and closes.
- **Order:** conditions 1-4 interleaved by instance (instance by instance, the four conditions in a
  seeded order), then condition 5 for all instances, so a Claude budget limit affects the exploratory
  arm first. The exact order is in `preregistration.json`.

## Two rule changes made before this measurement (user decisions, Dec 4)

- **Usage limits.** A Claude reply with exit code 1, HTTP 429 `usage_limit_reached`, zero tokens,
  zero cost, no model usage and one turn pauses the Claude provider for the rest of that run. The
  call keeps its full reservation charged, the global unknown-usage stop is not triggered, the
  interrupted workflow is marked `infrastructure_interrupted`, excluded and re-run fresh in a later
  run, and rows of other providers continue. Any other refusal shape keeps the earlier conservative
  stop. The same pause mechanism is used when the account usage gauge (below) asks for a Claude pause.
- **Claude two native turns.** If Claude Code reports exactly 2 native turns, no permission denial, no
  error, success, no server tool or subagent use, and the call's argv disabled all tools (`--tools ""`),
  the reply is charged but its action is not executed. The engine logs a `protocol_error` and asks
  for a valid action, as for malformed JSON. It costs a turn. Three or more turns, any denial or any
  tool use still ends the workflow. Admission probes stay strict.

## Valid outcomes and exclusions (mechanical)

- A workflow outcome is **valid** unless it is one of: `infrastructure_interrupted`; `cancelled`;
  `cleanup_error`; `error`/`worker_crash` before the first model request (VM or fixture start
  failure); or an `error` caused by a harness refusal before delivery (window end, budget cap, stop
  switch, provider pause, host resource reserve). Those are excluded and the row is re-run fresh in a
  later run (at most three attempts per row). A row's first valid attempt is the one analysed.
- Every other result counts, including model protocol errors, wrong answers, unsaved states, turn,
  tool, token and time limits, and transport errors with known usage.
- Rows that cannot be collected within the budget or before the cutoff are reported as missing and
  never imputed.

## Primary hypothesis and decision rule

- For instance *i* and each pair *p* on it, d(p, i) = success(p, i) - success(solo of p's worker, i)
  (condition 3 vs 1; conditions 4 and 5 vs 2). Δ_i is the mean of d over that instance's pairs, and
  **Δ is the mean of Δ_i over instances**. Pairs whose matched solo is missing are dropped.
- **Interval:** percentile bootstrap, 4,000 resamples of the 16 instances with replacement, seed 680.
- **Non-superiority (primary):** reject "pairs are better by at least +10 pp" if the one-sided 95%
  upper bound of Δ (95th percentile) is below +10 pp.
- **Equivalence (secondary):** equivalent within ±10 pp if the 90% interval lies inside (-10, +10) pp.
- The result is reported whatever its sign. A positive Δ whose 95% interval excludes zero is reported as
  evidence for pairing. **Ceiling note:** if a worker's solo passes 15/16 or more, its contrasts are
  reported as ceiling-limited, and I do not claim equivalence from them.

## Secondary analyses

1. **Pooled with coding:** the coding tiers' low-effort cross-model pairs (36 instances) plus these 16
   browser instances (52), with the coding pooled estimator from `scripts/analyze_compact.py` (mean of
   all matched differences, bootstrap resampling instances within each tier/domain stratum). Reported
   with and without condition 5.
2. **Per pair type:** each of conditions 3, 4 and 5 against its worker's solo, with intervals.
3. **Capable vs small leader (exploratory):** condition 5 minus condition 4 per instance (Opus vs Luna
   leading Haiku).
4. **Partial credit:** the same contrasts on the fraction of grader checks passed.
5. **Cost:** calls, native tokens, active seconds per workflow by condition; leader share of tokens;
   successes per 1M tokens.
6. **Failure taxonomy:** wrong answer, not saved or duplicate, protocol error, transport error,
   turn/tool/token/time limit, infrastructure (excluded).
7. Per-family results are descriptive only.

## Budgets, gauge and cutoff

- Totals across all measurement runs (conservative charge, including admission probes, which probe
  only the models used by a run's selected rows): Google (Hydrogen) 700 requests / 10M tokens; Claude
  team plan (Haiku + Opus) 1,000 / 10M; Codex (Luna, leader only) 200 / 3M. The pilot's usage is not
  counted here.
- Every `suite run` has an explicit deadline within 4 hours (the account VM limit), trial, request and
  token caps, and per-model caps equal to the remaining budget. No workflow starts unless the run's
  window can hold its full 900 s limit plus 120 s.
- **Account gauge (user rule):** the host agent and the study share one team seat; the weekly budget
  must stay below 50%. Before and during Claude windows I read the gauge: weekly ≥ 0.40 means no new
  Claude workflows; weekly ≥ 0.45 means stop all work; 5-hour ≥ 0.85 pauses Claude until its reset.
  Cells lost to this rule are reported as missing.
- Unknown or uncertain usage is never replayed; it stops the collection for review.
- **Collection cutoff: December 9, 12:00 Eastern.** Analysis and report: December 9-10.

## Threats recorded in advance

Model+CLI configurations, not raw models; mutable subscription aliases; synthetic fixtures with four
families; browser solos are near ceiling; Luna only as a leader because of Codex transport behaviour;
Opus and Haiku share a vendor in condition 5; low effort only; one repeat per condition; leaders see
the worker's observations only after delegating; desktop (computer use) is out of scope after the pilot
(0/6), so the final scope is coding plus browser.
