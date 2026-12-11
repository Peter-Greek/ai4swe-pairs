# Browser frontier tier (UI-3): pre-registered design, band rule and analysis

Written December 7, 2026 by the claude4 session, **before any model call on a UI-3 task**. Two stages, each
registered before its first call:

1. **Stage 1 (screen):** the plan hash, the 45 run IDs and their order go into
   `experiments/browser-frontier-tier-20261207/screen/preregistration.json` with this file's SHA-256.
2. **Stage 2 (measurement):** the band assignment computed by the rule below goes into `bands.json`, then the
   measurement plan hash, the selected run IDs and their order into `.../measurement/preregistration.json`.

## Why

The UI-2 browser measurement (December 4) was near ceiling: Hydrogen solo 15/16, Haiku solo 16/16, and pairs
were 8.3 pp below the worker's solo. On December 7 the user asked for harder browser use "just the same" as the
coding frontier tier: tasks on which the fast models fail more than half the time and Opus solves some, a
screen, a band rule, then a measurement of whether an Opus leader helps a fast worker.

## Tasks (task version `ui-3`)

Five new families on one server-rendered site engine (`Site3` in `src/ai4swe/assets/vm-ui2-worker.py`;
generators in `src/ai4swe/ui3_tasks.py`). Each instance is a small synthetic website with information pages, a
paged list with item pages, and one or more edit forms. All rules are stated in the goal; numbers are on the
site. Success means every graded form value is right and nothing else changed.

| family | what the worker must do | main difficulty |
| --- | --- | --- |
| expenses | approve or reject an employee's submitted claims with the reimbursable USD amount | per-line currency conversion with an earlier-date fallback, per-day meal caps, per-night lodging caps, trip-date and Personal exclusions, a whole-claim rejection rule |
| allocation | allocate nine orders to three warehouses or Backorder | priority order, home-region preference, fallback to the warehouse with most remaining stock, running stock after each allocation |
| access | revoke one resource from users who must lose it | HR dates (strict and inclusive bounds), nested groups at any depth, untick only the memberships that lead to the resource |
| rota | assign seven open shifts | skills, unavailable days, overlaps, 11-hour rest across overnight shifts, weekly hour limits, fewest-hours choice with running totals |
| claims | adjudicate seven insurance claims | service-date order, duplicates, network status, allowed amounts, copays, running deductible and out-of-pocket maximum, rounding |

- **Instances:** screen `b3-<family>-cal1..cal3` (15) and measurement `b3-<family>-r1..r4` (20), disjoint seeds.
- **Oracles:** `src/ai4swe/ui3_oracle.py` computes the expected form values from each instance's raw data,
  which never leaves the controller. The guest receives only the rendered site.
- **References:** `tests/fixtures/ui3_reference.py` solves every instance from observations only (12-27
  actions), with logic written separately from the oracle. Each family's deliberately wrong policy breaks one
  rule and fails. Each generator rejects any instance on which one of the family's wrong-rule variants
  (four or five per family) gives the same answer, so every trap matters.
- **Grading:** host side, from the guest's saved form state: one check per target form (per field on the
  sheet families, which gives partial credit), plus `others-unchanged` and `data-unchanged`. Amounts compare
  as numbers to the cent (`$`, commas and trailing zeros are accepted).

## Modality, protocol and limits

- **Semantic browser** (page text plus element ids; `browser.observe`, `browser.click`, `browser.fill`),
  the UI-2 protocol unchanged: JSON actions, a fresh no-egress action VM per workflow, solo or leader/worker
  (the leader delegates, the worker acts and reports, the leader sees the worker's observations and closes).
  Screenshot-only browsing is out: Hydrogen's transport is text-only and the visual twin is not validated.
- **Frozen limits `UI3_LIMITS`** (all conditions, both stages): 1,800 s per workflow including 40 s of
  verification, 64 turns, 52 tool calls, 1,500,000 native tokens per workflow shared by all roles, **32,768
  output tokens per call**, **600 s per native call**, and a context reservation of 262,144 per call. The
  allowance and call time are set so that thinking does not hit them; the coding frontier's lesson was that a
  16K allowance measured Haiku's allowance instead of its coding. Each call reserves (262,144 + 32,768 +
  32,768) x 3 = 983,040 tokens against the campaign caps.
- The December 4 rules apply unchanged: a proven zero-usage usage-limit refusal pauses that provider and the
  workflow is excluded and re-run; a tool-disabled Claude reply with exactly two native turns is a charged
  protocol error and costs a turn.
- **Luna is a leader only**, as in UI-2 (it failed 0/5 executor workflows in the UI-2 pilot).

## Stage 1: screen

- Campaign `screen` (screen data only, never pooled with the measurement): the 15 screen instances, three
  solo conditions each: `solo-hydrogen-low`, `solo-haiku-low`, `solo-opus-low`. 45 workflows. Order:
  instance by instance (families interleaved, cal1 then cal2 then cal3), the three conditions in an order
  seeded by 680 + instance index.
- **Band rule** (per family, over its three screen instances):
  - `s` = passes of the six fast-model solos (Hydrogen and Haiku); `o` = passes of the three Opus solos.
  - **Excluded as too easy:** `s >= 3` (the fast models solve at least half).
  - **Excluded as not solvable by Opus itself:** `o = 0`.
  - **Medium:** `s` is 1 or 2 and `o >= 1`. **Hard:** `s = 0` and `o >= 1`.
  - **Completeness:** a family with fewer than five of its six fast solos or fewer than two of its three
    Opus solos valid is excluded and reported.
- **Valid outcomes** (as in UI-2): a workflow is valid unless it is `infrastructure_interrupted`,
  `cancelled`, `cleanup_error`, an error before the first model request, or an error from a harness refusal
  before delivery (window end, budget cap, stop switch, provider pause, host resource reserve). Excluded rows
  are re-run fresh later, at most three attempts per row; the first valid attempt counts. Wrong answers,
  unsaved forms, protocol errors, transport errors with known usage, and turn, tool, token, time and
  output-allowance limits are all valid failures.
- `bands.json` is written once, by `tools/bands.py`, from the valid screen results. If both bands are empty,
  stage 2 does not run, nothing is relabelled, and the families are redesigned with the user.

## Stage 2: measurement

- One measurement campaign over every family in a non-empty band, instances r1..r4, analysed per band and
  pooled. Families keep the band the rule gave them.
- **Nine conditions** per instance (low effort): for each fast worker w (Hydrogen, Haiku): `solo-w`,
  `opus-low-leads-w`, `luna-low-leads-w`, and the other fast model leading w; plus `solo-opus-low`.
- **Order:** block A first (the primary contrast): for each instance (families interleaved, r1 to r4),
  `solo-hydrogen-low`, `solo-haiku-low`, `opus-low-leads-hydrogen-low`, `opus-low-leads-haiku-low` in a
  seeded order (680 + instance index). Then block B (secondary): for each instance, `luna-low-leads-*`, the
  fast cross pairs and `solo-opus-low`, seeded the same way. A budget, gauge or cutoff loss therefore falls
  on block B first. The exact order is in the measurement registration.

## Primary hypothesis and decision rule (per band, then pooled)

Unit of independence: the task instance. Estimator: the mean over instances of each instance's mean matched
difference; percentile bootstrap over instances, 4,000 resamples, seed 680.

- **Δ_opus = success(`opus-low-leads-w`) − success(`solo-w`)**, same instance and worker, over both workers.
- **Benefit:** Δ_opus > 0 and its 95% interval excludes zero. **No useful benefit:** the one-sided 95% upper
  bound is below +10 pp. Reported whatever the result. A pair whose matched solo is missing is dropped.
- A band whose measurement solo rate is far from its screen rate (regression to the mean) is reported as such.

## Secondary analyses

1. Capable versus small leaders: `opus-low-leads-w` minus `luna-low-leads-w` and minus the fast cross pair.
2. Small-leader pairs versus the worker's solo (the UI-2 question on harder tasks).
3. Opus solo versus each Opus-led pair (how much of Opus's ability transfers through delegation).
4. Partial credit (fraction of checks passed) for each contrast; per-family and per-worker tables.
5. Cost: calls, native tokens, active seconds, leader share of tokens, successes per million tokens.
6. Failure taxonomy: wrong answer, not saved or changed something else, protocol error, transport error,
   turn, tool, token, time or output-allowance limit; infrastructure (excluded).

## Budgets, gauge and cutoff

- Conservative-charge caps per stage, across all of its runs (including admission probes): screen Claude
  (Haiku and Opus) 1,600 requests / 24M tokens, Google (Hydrogen) 900 / 12M; measurement Claude 4,000 / 45M,
  Google 2,500 / 25M, Codex (Luna, leader only) 1,000 / 12M. Each `suite run` has a deadline within 3 h 50 min
  (the account VM limit), and per-model caps that split each provider's remainder by expected use.
- **Account gauge (user rule):** read before each window and every 40 minutes during one: weekly ≥ 0.40 means
  no new Claude workflow; weekly ≥ 0.45 stops all work; 5-hour ≥ 0.85 pauses Claude until its reset. Codex
  rows run only while both Codex windows are below 70% used (the per-call ceiling stays 80%). Cells lost to
  these rules or to the cutoff are reported as missing, never imputed.
- Unknown or uncertain usage is never replayed; it stops collection for review.
- **Collection cutoff: December 9, 12:00 Eastern.**
- **Account rule (December 5):** only the claude4 Claude session builds, runs and analyses this tier. Luna,
  Hydrogen, Haiku and Opus appear only as study subjects called by the harness. The driver runs hidden.

## Threats recorded in advance

- The families, oracles and references were written by a Claude Opus model (this session); the task style
  may suit Claude models, and Opus and Haiku share a vendor.
- Business-rule tasks on synthetic sites; five families; low effort only; one repeat per condition; mutable
  subscription aliases; model-plus-CLI configurations.
- Band selection uses six fast solos per family, so bands are noisy and may regress toward the middle.
- The output allowance (32,768 vs 8,192), call time and workflow limits differ from UI-2, so UI-3 and UI-2
  rates are not directly comparable.
- Leaders see the worker's observations only after delegating, and every role shares one workflow budget.
