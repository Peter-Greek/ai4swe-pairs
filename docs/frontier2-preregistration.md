# Second frontier coding tier: pre-registered design, band selection and analysis

Written December 6, 2026 by the claude4 session, **before any model call on this tier** (screening
included). Registration has the same two stages as the first frontier tier:

1. **Stage 1, before the screen:** this document's SHA-256, the screen plan hash and the frozen source hash
   go into `experiments/coding-frontier2-tier-20261206/screen/preregistration.json`.
2. **Stage 2, after the screen and before any measurement call:** the band assignment computed by the rule
   below and the measurement plan hashes go into `.../measurement-<band>/preregistration.json`. The rule
   cannot change between the stages, and this file is not edited after stage 1.

## Why a second tier

The first frontier tier ([frontier-tier-preregistration.md](frontier-tier-preregistration.md), screen in
`experiments/coding-frontier-tier-20261205/review.md`) found **both bands empty**. Five of its six families
were too easy: the three small coders passed at least 5 of 9 solos and Opus passed 3 of 3. Sheet was
excluded because only 6 of 9 small solos completed, although its passes (1 of 6 small, 1 of 3 Opus) fit
the hard band. As that pre-registration required, the tier stopped and was redesigned. The user's goal from
the December 5 meeting is unchanged: problems where a fast model at the same effort as Opus solves a task
**no more than half the time**, while Opus still solves it **some of the time**, in a **medium** and a
**hard** band. On December 6 the session proposed this redesign; the user replied "continue" without
choosing among the listed options, and the session went ahead with the options it had recommended (new
families with external validators, sheet carried over, the same band rule, a larger code allowance).

Two observations from that screen shaped this tier:

- Hydrogen at low effort passed 16 of 17 solos and Opus 16 of 18. Because the three small coders are
  pooled, a family reaches a band only if Hydrogen also fails often. Every family here is therefore
  rule-dense, with many independent ways to be wrong, and has a group that needs the right algorithm.
- Every Haiku failure in that screen was the 8,192-token code allowance (thinking counts toward it), not a
  wrong answer. The code allowance rises to **16,384 tokens**. 32,768 was considered and rejected: at the
  observed 50-60 output tokens per second, a call that uses a 32,768 allowance runs about 10 minutes,
  beyond any per-call time limit the workflow window can afford. 16,384 tokens is about 5 minutes and fits
  the 420-second call limit.

## Tasks (fixed)

- Task version `compact-frontier-2`, module `src/ai4swe/frontier2_cases.py`, five families:
  - **sheet**: spreadsheet evaluation with cycles, ranges and error order. Contract, oracle and case
    generator unchanged from the first tier; only the seeds are new.
  - **sqlmini**: a read-only SQL engine (SELECT with DISTINCT, inner and left joins, WHERE, GROUP BY,
    HAVING, ORDER BY with positions and aliases, LIMIT/OFFSET, three-valued logic, aggregates, a fixed
    precedence table and exact output naming), plus joins of tables with thousands of rows.
  - **rrule**: expansion of a subset of RFC 5545 recurrence rules (all five frequencies from yearly to
    hourly, the BY parts, BYSETPOS, WKST, ISO-style week numbers, COUNT and UNTIL), with queries thousands
    of years after the start.
  - **perft**: legal-move tree statistics of chess positions (nodes, captures, en passant, castles,
    promotions, checks, checkmates) with strict FEN validation.
  - **hm**: principal types of a small ML-like language by Hindley-Milner inference with let-polymorphism,
    `let rec`, the occurs check and one canonical type syntax.
- Each instance is an empty stub plus the complete contract, the grading compute budget (10 billion
  WebAssembly instructions per private group) and three public examples. The private groups are syntax and
  edge rules, seeded cases, and two or three holdout groups (scale or rare cases). Measurement instances
  `frontier2-<family>-r1..r4` and screen instances `frontier2-<family>-cal1..cal3` use disjoint seeds
  (base seed 261206100).
- **Validation (zero inference).** Each oracle was checked against a method outside the suite. Scripts and
  outputs are in `experiments/coding-frontier2-tier-20261206/tools/checks/`.
  - sqlmini against the host's SQLite (`sqlite3`): 6,000 random well-typed queries and every built case.
    Rows were compared exactly when ORDER BY is total, and output names too. No disagreement.
  - rrule against python-dateutil 2.8.1: 4,000 near-start cases, 666 far cases re-anchored at a
    grid-aligned period with dtstart's defaults written out, and 231 built cases. ISO weeks were also
    checked against `date.isocalendar()`. No disagreement outside three documented dateutil deviations,
    which are checked separately: dateutil intersects plain and ordinal BYDAY items (RFC 5545: union);
    its first WEEKLY period starts at dtstart rather than at the week start; and it raises errors for
    month ordinals beyond 5 and for weeks that reach year 10000.
  - perft against the published perft tables (18 rows, all seven statistics where published, plus the
    same positions colour-mirrored) and against python-chess 1.11.2 on 600 random positions and every built
    case (545,000 leaves). No disagreement.
  - hm against a separately written engine (Pratt parser, typing by let-expansion with `fix`, Robinson
    unification, separate printer): 56 edge programs, 3,000 random type-directed programs, 309 built cases
    and 3,000 token-level mutations. No disagreement.
  - In the real WASI grader, a straightforward reference passes every group of the r1, r2 and cal1
    instances. The highest use is 2.6 of the 10 billion instructions, of which about 1.1 billion is
    interpreter start-up. The stub fails, and each group's expected output stays under the 64 KB guest
    output limit (`tests/test_frontier2_cases.py`). Holdout groups that need the right algorithm were
    checked by running the same reference with that algorithm removed: a nested-loop join (sqlmini) and
    iterating from dtstart instead of skipping ahead (rrule) both exceed the budget.

## Screen (stage 1)

- Campaign band `screen` (calibration data only, never pooled with measurement): all five families, three
  calibration instances each (15 instances), seven conditions per instance: `solo-c` for each small coder
  (Luna, Hydrogen, Haiku at low effort), `opus-low-plans-c` for each, and `solo-opus-low`. That is 105
  workflows and at most 210 native calls (Codex 45, Google 45, Claude 120).
- **Band rule** (per family, over its three screen instances; identical to the first tier):
  - `s` = passes of the nine small-coder solos; `o` = passes of the three Opus solos.
  - **Excluded as too easy:** `s >= 5` (the fast models solve it more than half the time).
  - **Excluded as not solvable by Opus itself:** `o = 0`.
  - **Medium:** `2 <= s <= 4` and `o >= 1`. **Hard:** `s <= 1` and `o >= 1`.
  - **Missing workflows**, stated exactly: a workflow that never ran (campaign or account cap, deadline,
    stop) or whose final status is `unknown` or `interrupted_native_call` is missing, not a failure. A
    workflow that completed is a pass or a failure on its grade. Running over its own token or time
    allowance, wrong output, exceptions and format errors are all failures.
  - A family with fewer than seven of its nine small-coder solos, or fewer than two of its three Opus solos,
    completed is excluded and reported.
- If a band is empty, it is not run and that is reported. If both are empty, the tier stops and the
  families are redesigned with the user; nothing is relabelled.

## Measurement (stage 2)

- One campaign per non-empty band: its families, instances r1..r4, and the **16 conditions** of the Opus
  tier: per coder `solo-c`, `opus-low-plans-c`, `direct-c` (one coding call, no plan) and both small
  cross-model planners (`a-plans-c`, a different from c), plus `solo-opus-low`. That is 13 Claude calls per
  instance, so five families of four instances stay under the Claude cap of 300 requests per campaign.
- **Protocol** `plan-code-v6`: the unchanged two-stage pipeline (plan, then code). Plans are at most 4,000
  characters. Allowances are 8,192 tokens for the plan stage and 16,384 for the code stage, a 98,304-token
  context reservation, at most 420 seconds per native call, and per workflow 300K tokens and 900 active
  seconds. WASI grading, no repair loop, no resampling. Unknown or uncertain calls are never replayed and
  keep their reservation.

## Primary hypothesis and decision rule (per band, then both bands pooled)

Unchanged from the first frontier tier. Unit of independence: the task instance. Estimator: the mean of
matched differences, with a percentile bootstrap (4,000 resamples, seed 680) over task instances.

- **Δ_opus = success(`opus-low-plans-c`) − success(`solo-c`)**, same instance and coder, over the three
  coders.
- **Benefit:** a strong planner helps if Δ_opus > 0 and its 95% interval excludes zero.
- **No useful benefit:** if the one-sided 95% upper bound is below +10 pp.
- Reported whatever the result. A band whose measurement solo rate is far from its screen rate (regression
  to the mean) is reported as such, and the band label stays what the rule assigned.

## Secondary analyses

1. Opus plans against small cross-model plans for the same coder (capable versus any planner).
2. Planning at all: `solo-c` − `direct-c` and `opus-low-plans-c` − `direct-c`.
3. Opus solo against each Opus-planned pair (how much of Opus's own ability transfers through a plan).
4. Partial credit (fraction of private cases passed) for each contrast; per-family and per-coder tables.
5. Plan length against the 4,000-character cap, by planner; plan length versus pair success.
6. Correlations (Spearman, within band): planner solo rate, coder solo rate and pair success, demeaned
   within coder.
7. Cost (tokens, active seconds, calls) by condition. Failure taxonomy: wrong answer, budget, exception,
   output limit, format, unknown. Haiku's output-allowance failures are reported separately, because the
   allowance changed between tiers.

## Budgets and limits

- Campaign caps per provider: Codex 300 requests / 6M tokens; Google 300 / 6M; Claude team plan (Haiku and
  Opus) 300 / 5M. Explicit deadline on every session; collection cutoff December 9, 12:00 Eastern.
- **Account gauge (user rule):** weekly ≥ 0.40: no new Claude calls; weekly ≥ 0.45: stop all work; 5-hour
  ≥ 0.85: pause Claude until its reset (`PAUSE-claude-subscription` in the campaign folder). Lost cells are
  reported as missing, never imputed.
- **Account rule (December 5):** only the claude4 Claude session builds, runs and analyses this tier. Luna
  (Codex), Hydrogen (Antigravity) and Haiku and Opus (VM team-plan profile) appear only as study subjects
  called by the harness. Background jobs run without visible windows (user request, December 6).

## Threats recorded in advance

- The families, oracles, references and independent checkers were written by a Claude Opus model (the
  claude4 session). The contracts may suit Claude models, and Opus and Haiku also share a vendor. This is
  reported as a limitation of every Opus contrast. The hm checker shares its author with the oracle, though
  not its code or algorithm.
- All five families are well-known problem types (SQL, iCalendar, chess perft, type inference,
  spreadsheets). Models may recall reference implementations; the contracts deviate from the usual
  conventions in stated places (int-only `=` in hm, union BYDAY and full first weeks in rrule, strict FEN
  rules in perft).
- Band selection uses a small screen (nine small solos per family) on calibration instances of the same
  families, so band rates are noisy and may regress toward the middle in the measurement.
- Five families, low effort only, model-plus-CLI configurations with mutable aliases, hidden sampling
  parameters; private cases within an instance are not independent.
- The code allowance (16,384 instead of 8,192 tokens) and the families change at once, so this tier is
  compared with earlier tiers descriptively only.
