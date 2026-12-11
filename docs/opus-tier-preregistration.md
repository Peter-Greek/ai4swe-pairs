# Opus-planner coding tier: pre-registered analysis

Written December 4, 2026, after the three coding tiers and **before any model call on this tier**
(calibration included). The campaign plan hash is recorded in the measurement folder's `plan.json`;
this file's SHA-256 is recorded in that folder's `preregistration.json`.

## Why this tier

Across the three finished coding tiers (36 task instances), low-effort cross-model pairs minus the
coder's solo was +1.9 pp (one-sided 95% upper bound +6.5 pp): small planners did not help small
coders. The planners there were the same small models. The user asked whether a **stronger planner**
improves small coders on **harder** problems. This tier adds Claude Opus 5.5 (low effort, team plan)
as the planner for each small coder, on problems harder than the near-ceiling mid tier (235/240).

## Design (fixed)

- **Tasks:** the four implementation families (portfolio, route, ledger, packages) on fresh seeds, task
  version `compact-implement-2`: the full original contract from an empty stub, every private group plus a
  fresh full-size instance. The implementation tier (239/288) failed mostly because the compute budget was
  not stated, so the contract now states it: each private group runs in one WebAssembly CPython interpreter
  limited to 10 billion instructions, and plain enumeration at the largest size does not fit. Four
  instances per family (`implement2-<family>-r1..r4`) = **16 measurement instances**, never shown to a model.
  Calibration uses separate instances (`implement2-portfolio-cal1`, `implement2-route-cal1`).
- **Oracles and validation** (`tests/test_compact_opus_tier.py`): expected outputs come from the oracles in
  `reasoning_cases`/`measurement_tasks`, written separately from the reference fixtures. The references pass
  every group of all 20 instances in the real WASI grader using at most about 1.2 of the 10 billion
  instructions; a realistic mutant per family fails all 16 measurement instances; plain subset enumeration
  exceeds the budget on the full-size groups; oracles and references agree on 30 extra seeds per family. The
  frozen implementation-tier tasks are byte-identical (task hashes checked).
- **Models:** coders Luna, Haiku and Hydrogen at low effort; Opus 5.5 low as a planner, and as a solo
  reference. Opus never codes for another model.
- **Conditions per instance (16):** for each coder c: `solo-c` (c plans, then c codes), `opus-low-plans-c`,
  `direct-c` (one coding call, no plan) and both small cross-model planners (`a-plans-c`, a ≠ c); plus
  `solo-opus-low`. 256 workflows, at most 464 native calls (Codex 128, Google 128, Claude 208).
- **Protocol:** the unchanged two-stage compact pipeline (plan of at most 1,200 characters, then code),
  8,192-token stage allowance, per-workflow 300K tokens and 480 active seconds, WASI grading, no repair loop,
  no resampling; unknown or uncertain calls are never replayed and keep their full reservation.

## Primary hypothesis and decision rule

Unit of independence: the task instance. Estimator as in the earlier coding tiers
(`scripts/analyze_compact.py`): the mean of all matched differences, with a percentile bootstrap (4,000
resamples, seed 680) over task instances.

- **Δ_opus = success(`opus-low-plans-c`) − success(`solo-c`)**, same instance and coder, over the three coders.
- **Benefit:** report evidence that a strong planner helps if Δ_opus > 0 and its 95% interval excludes zero.
- **Non-superiority:** reject "the Opus-planned pair is better by at least +10 pp" if the one-sided 95% upper
  bound is below +10 pp. **Equivalence:** within ±10 pp if the 90% interval lies inside (−10, +10) pp.
- Whatever the result, it is reported. If a coder's solo passes 15/16 or more, its contrast is reported as
  ceiling-limited.

## Secondary analyses

1. **Capable vs any planner:** per instance and coder, `opus-low-plans-c` minus the mean of the two
   small-planned pairs for c.
2. **Small planners (continuity):** small cross-model pair − coder solo; pooled with the three earlier coding
   tiers (36 + 16 = 52 instances, bootstrap within tier).
3. **Does planning help at all:** `solo-c` − `direct-c`; `opus-low-plans-c` − `direct-c`.
4. **Opus solo** against each coder's solo and Opus-planned pair (descriptive reference).
5. Partial credit (fraction of private cases passed) for each contrast; per-coder and per-family tables
   (descriptive only).
6. Cost: median known tokens, active seconds and calls by condition; successes per 100K tokens.
7. Failure taxonomy (wrong answer, budget exceeded, exception, output limit, format, unknown), and a
   descriptive 10x-fuel re-grade of failed candidates (`scripts/regrade_fuel.py`), as for the implementation tier.

## Budgets and limits

- Campaign caps per provider (conservative charge, admission probes included): Codex 300 requests / 5M
  tokens; Google 300 / 5M; Claude team plan (Haiku + Opus) 300 / 4M. Codex 80% quota ceiling. Explicit
  deadline on every session; collection cutoff December 9, 12:00 Eastern.
- **Account gauge (user rule):** the host agent and the study share one team seat. Weekly ≥ 0.40: no new
  Claude calls; weekly ≥ 0.45: stop all work; 5-hour ≥ 0.85: pause Claude until its reset. A Claude pause
  is a `PAUSE-claude-subscription` file in the campaign folder (no new Claude call; running calls finish).
  Cells lost to caps, the gauge or the cutoff are reported as missing, never imputed.

## Threats recorded in advance

Model+CLI configurations, not raw models; mutable aliases; four families; low effort only; Opus and Haiku
share a vendor; the plan is capped at 1,200 characters, which may limit a strong planner; the planner sees the
same contract as the coder; subscription CLIs hide sampling parameters; private cases within an instance are
not independent; the budget sentence changes the contract relative to the implementation tier, so the two
tiers are compared descriptively only.
