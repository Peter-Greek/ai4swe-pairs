# Frontier coding tier: pre-registered design, band selection and analysis

Written December 5, 2026 by the claude4 session, **before any model call on this tier** (screening
included). Registration has two stages, because band membership depends on the screen:

1. **Stage 1, before the screen:** this document's SHA-256, the screen plan hash and the frozen source hash
   go into `experiments/coding-frontier-tier-20261205/screen/preregistration.json`.
2. **Stage 2, after the screen and before any measurement call:** the band assignment computed by the rule
   below and the measurement plan hashes go into `.../measurement-<band>/preregistration.json`. The rule
   cannot change between the stages; this file is not edited after stage 1.

## Why this tier

The four finished coding tiers sat near the ceiling (26 of 52 instances solved by every configuration), so
planning could not show an effect. In the meeting of December 5 the user asked for much harder problems,
where a fast model at the same effort as Opus solves a task **no more than half the time**, but Opus still
solves it itself **some of the time**, in two bands, **medium** and **hard**. The plan limit rises from 1,200
to **4,000 characters** (half of all earlier plans hit the 1,200 cap), and the measurement keeps the full
16-condition design of the Opus tier.

## Tasks (fixed)

- Task version `compact-frontier-1`, module `src/ai4swe/frontier_cases.py`, six families written for this
  tier: **regexcount** (count strings matched by a small regular-expression dialect, n up to 10^18),
  **kcover** (maximum-weight intervals with coverage depth at most k), **transit** (earliest arrival, then
  fewest trains, on periodic timetables), **polynorm** (expand a polynomial into one canonical string),
  **sheet** (spreadsheet evaluation with cycles, ranges and error order) and **cron** (next fire times of a
  five-field cron schedule with the day-of-month/day-of-week rule).
- Each instance is an empty stub plus the complete contract, the grading compute budget (10 billion
  WebAssembly instructions per private group) and three public examples. Private groups: syntax and edge
  rules, seeded cases, and a full-size or rare-case group. Measurement instances `frontier-<family>-r1..r4`
  and screen instances `frontier-<family>-cal1..cal3` use disjoint seeds.
- **Validation (zero inference, `tests/test_frontier_cases.py`):** every oracle was checked against an
  independent method (subset brute force for kcover, exhaustive journey search for transit, a parse-tree
  matcher over all strings up to length 6 for regexcount, numeric evaluation for polynorm, minute-by-minute
  search for cron) and against an independently written reference for each family (about 7,000 cases, no
  disagreement). The references pass every group of every r1..r6 and cal1..cal3 instance in the real WASI
  grader, using at most 1.9 of the 10 billion instructions (about 1.1 billion is interpreter start-up); the
  stub fails; each group's expected output stays under the 64 KB guest output limit.

## Screen (stage 1)

- Campaign band `screen` (calibration data only, never pooled with measurement): all six families, three
  calibration instances each (18 instances), seven conditions per instance: `solo-c` for each small coder
  (Luna, Hydrogen, Haiku at low effort), `opus-low-plans-c` for each, and `solo-opus-low`. 126 workflows,
  at most 252 native calls (Codex 54, Google 54, Claude 144).
- **Band rule** (per family, over its three screen instances):
  - `s` = passes of the nine small-coder solos; `o` = passes of the three Opus solos.
  - **Excluded as too easy:** `s >= 5` (the fast models solve it more than half the time).
  - **Excluded as not solvable by Opus itself:** `o = 0`.
  - **Medium:** `2 <= s <= 4` and `o >= 1`. **Hard:** `s <= 1` and `o >= 1`.
  - Workflows lost to infrastructure or caps count as missing; a family with fewer than seven of its nine
    small-coder solos or fewer than two of its three Opus solos completed is excluded and reported.
- If a band is empty, it is not run and that is reported. If both are empty, the tier stops and the families
  are redesigned with the user; nothing is relabelled.

## Measurement (stage 2)

- One campaign per non-empty band: its families, instances r1..r4 (r1..r3 if the band has six families, to
  stay under the Claude cap of 300 requests per campaign), and the **16 conditions** of the Opus tier: per
  coder `solo-c`, `opus-low-plans-c`, `direct-c` (one coding call, no plan) and both small cross-model
  planners (`a-plans-c`, a different from c), plus `solo-opus-low`.
- **Protocol** `plan-code-v5`: the unchanged two-stage pipeline (plan, then code) with plans of at most 4,000
  characters, 8,192-token stage allowance, per-workflow 300K tokens and 480 active seconds, WASI grading, no
  repair loop, no resampling. Unknown or uncertain calls are never replayed and keep their reservation.

## Primary hypothesis and decision rule (per band, then both bands pooled)

Unit of independence: the task instance. Estimator: the mean of matched differences, with a percentile
bootstrap (4,000 resamples, seed 680) over task instances.

- **Δ_opus = success(`opus-low-plans-c`) − success(`solo-c`)**, same instance and coder, over the three coders.
- **Benefit:** a strong planner helps if Δ_opus > 0 and its 95% interval excludes zero.
- **No useful benefit:** if the one-sided 95% upper bound is below +10 pp.
- Reported whatever the result. A band whose measurement solo rate is far from its screen rate (regression to
  the mean) is reported as such; the band label stays what the rule assigned.

## Secondary analyses

1. Opus plans against small cross-model plans for the same coder (capable versus any planner).
2. Planning at all: `solo-c` − `direct-c` and `opus-low-plans-c` − `direct-c`.
3. Opus solo against each Opus-planned pair (how much of Opus's own ability transfers through a plan).
4. Partial credit (fraction of private cases passed) for each contrast; per-family and per-coder tables.
5. Plan length against the 4,000-character cap, by planner; plan length versus pair success.
6. Correlations (Spearman, within band): planner solo rate, coder solo rate and pair success, demeaned
   within coder to avoid the baseline artifact found in the December 5 analysis.
7. Cost (tokens, active seconds, calls) by condition; failure taxonomy (wrong answer, budget, exception,
   output limit, format, unknown).

## Budgets and limits

- Campaign caps per provider: Codex 300 requests / 6M tokens; Google 300 / 6M; Claude team plan (Haiku and
  Opus) 300 / 5M. Explicit deadline on every session; collection cutoff December 9, 12:00 Eastern.
- **Account gauge (user rule):** weekly ≥ 0.40: no new Claude calls; weekly ≥ 0.45: stop all work; 5-hour ≥
  0.85: pause Claude until its reset (`PAUSE-claude-subscription` in the campaign folder). Lost cells are
  reported as missing, never imputed.
- **Account rule (December 5):** only the claude4 Claude session builds, runs and analyses this tier. Luna
  (Codex), Hydrogen (Antigravity) and Haiku and Opus (VM team-plan profile) appear only as study subjects
  called by the harness.

## Threats recorded in advance

- The families, oracles and references were written by a Claude Opus model (the claude4 session). Contracts
  may suit Claude models; Opus and Haiku also share a vendor. Reported as a limitation of every Opus contrast.
- Band selection uses a small screen (nine small solos per family) on calibration instances of the same
  families, so band rates are noisy and may regress toward the middle in the measurement.
- Six families, low effort only, model-plus-CLI configurations with mutable aliases, hidden sampling
  parameters; private cases within an instance are not independent.
- The longer plan limit and the new families change both difficulty and protocol at once, so this tier is
  compared with earlier tiers descriptively only.
