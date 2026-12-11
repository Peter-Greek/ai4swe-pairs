# Browser frontier tier, second design (UI-4): pre-registered design, band rule and analysis

Written December 7-8, 2026 by the claude4 session, **before any model call on a UI-4 task**. Same two-stage
procedure as the first design (`docs/browser-frontier-preregistration.md`, UI-3), each stage registered before
its first call:

1. **Stage 1 (screen):** the plan hash, the 45 run IDs and their order go into
   `experiments/browser-frontier-ui4-20261208/screen/preregistration.json` with this file's SHA-256.
2. **Stage 2 (measurement):** the band assignment computed by the rule below goes into `bands.json`, then the
   measurement plan hash, the selected run IDs and their order into `.../measurement/preregistration.json`.

## Why a second design

The UI-3 screen (45 solo workflows, December 7 23:33 to December 8 03:19 UTC, no infrastructure exclusions)
ended with 44 passes. Hydrogen passed 15 of 15, Haiku 14 of 15 (the one failure: claims-cal2, 13 of 16
checks) and Opus 15 of 15. Every family was excluded as too easy (fast passes s = 6, 6, 6, 6 and 5 of 6 for
expenses, allocation, access, rota and claims), so both bands were empty (`bands.json`, December 8 03:19 UTC).

The UI-3 pre-registration says that in this case stage 2 does not run, nothing is relabelled, and the families
are redesigned. UI-3 stays on record as screened and too easy; none of its runs are reused here. The user's
December 7 request stands: harder browser tasks on which the fast models fail more than half the time and Opus
solves some, then a measurement of whether an Opus leader helps a fast worker.

## What changed from UI-3 (task version `ui-4`)

The same five back-office families on the same site engine (`Site3`; the worker's only change is that it builds
that engine for `ui-4`), generators in `src/ai4swe/ui4_tasks.py`, oracle in `src/ai4swe/ui4_oracle.py`. Each
family is harder in three ways at once: about half again as many records with running state, more interacting
rules, and **rules that are stated only on the site's own pages** (the goal names the page and says it is
binding), including **superseding information** that replaces what a page shows first.

| family | records (UI-3) | rules added in UI-4 |
| --- | --- | --- |
| expenses | 5 of 7 claims of one employee to process, 14 claims listed (3 of 8) | destination cost tiers with their own caps; travel-day meal cap at 75%; a dated amendment that changes one tier's lodging cap from a date on; published rate corrections that replace the table; cash advances deducted, floored at zero |
| allocation | 13 orders, 5 products (9, 4) | cycle counts that replace opening stock; Gold-before-Regular priority within each service; credit holds (Hold); a 2-unit reserve that Standard orders may not use |
| access | 16 users, two resources under review (12, one) | an HR change log (contract extensions, cancelled and added leave) that replaces the HR tables; break-glass exemptions; per-resource denied groups that remove access whatever the other groups |
| rota | 12 open shifts, 7 staff, five shift templates including a 12-hour Long day (7 shifts, 4 templates) | approved versus pending and denied time-off requests; at most 2 Night shifts a week; tie-break on fewer shifts before the alphabet |
| claims | 11 claims of a three-member family plan (7 claims, one member) | individual and family deductibles and out-of-pocket maximums (the smaller remainder applies); prior authorization required for three codes; corrected claims that replace the claim they name |

- **Instances:** screen `b4-<family>-cal1..cal3` (15) and measurement `b4-<family>-r1..r4` (20); seeds are
  disjoint from each other and from UI-3.
- **Oracles and traps:** each generator keeps only instances on which every one of the family's wrong-rule
  variants (seven to nine per family, 40 in all) changes the answer, so every rule matters in every instance.
  Claims already Approved show values that compute to Approve.
- **References:** `tests/fixtures/ui4_reference.py` solves all 35 instances from observations only in 18-40
  actions (UI-3: 12-28), with logic written separately from the oracle; the two agree on every instance. Each
  family's deliberately wrong policy breaks one rule new in UI-4 (rate corrections, the reserve, the change log,
  the Night limit, the family accumulators) and fails on every instance.
- **Grading:** unchanged from UI-3 (`ui3_oracle.grade`): one check per target form (per field on the sheet
  families), plus `others-unchanged` and `data-unchanged`; amounts compare as numbers to the cent.

## Modality, protocol and limits

- Semantic browser, the UI-2/UI-3 protocol unchanged (JSON actions, fresh no-egress action VM per workflow, solo
  or leader/worker; the leader sees the worker's observations). Luna is a leader only.
- **Frozen limits `UI4_LIMITS`** (all conditions, both stages): 3,000 s per workflow including 40 s of
  verification, 100 turns, 80 tool calls, 3,000,000 native tokens per workflow shared by all roles, 32,768
  output tokens per call, 600 s per native call, context reservation 262,144 per call (each call reserves
  983,040 tokens against the campaign caps). Action, turn, time and token limits grow in proportion to the
  longer references (about 2x the longest reference, as in UI-3); the per-call allowance and call time are
  UI-3's, set so that thinking does not hit them. The action VM runs 54 minutes.
- The December 4 and December 7 rules apply unchanged (usage-limit refusals pause the provider and the workflow
  is excluded and re-run; a tool-disabled Claude reply with exactly two native turns is a charged protocol
  error).

## Stage 1: screen (unchanged rule)

- Campaign `screen`: the 15 screen instances, three solo conditions each (`solo-hydrogen-low`,
  `solo-haiku-low`, `solo-opus-low`), 45 workflows, instance by instance (families interleaved, cal1 then cal2
  then cal3), conditions in an order seeded by 680 + instance index.
- **Band rule** per family over its three screen instances: `s` = passes of the six fast solos, `o` = passes of
  the three Opus solos. Excluded as too easy if `s >= 3`; excluded as not solvable by Opus if `o = 0`; medium if
  `s` is 1 or 2 and `o >= 1`; hard if `s = 0` and `o >= 1`. Completeness: at least five of six fast and two of
  three Opus solos valid, otherwise excluded and reported.
- **Valid outcomes** exactly as in UI-3 (infrastructure outcomes and harness refusals before delivery are
  excluded and re-run, at most three attempts per row, the first valid attempt counts).
- `bands.json` is written once by `tools/bands.py`. If both bands are empty again, stage 2 does not run and the
  browser frontier is reported as not reached by two designs.

## Stage 2: measurement, hypothesis and analyses (unchanged)

Exactly as in the UI-3 pre-registration: one measurement over every family in a non-empty band, instances r1..r4,
nine low-effort conditions per instance (for each fast worker w: `solo-w`, `opus-low-leads-w`,
`luna-low-leads-w`, the other fast model leading w; plus `solo-opus-low`), block A (the two fast solos and the
two Opus-led pairs) before block B, seeded order 680 + instance index. Primary contrast **Δ_opus =
success(opus-low-leads-w) − success(solo-w)**, instance-level mean of matched differences, percentile bootstrap
over instances (4,000 resamples, seed 680). **Benefit:** Δ_opus > 0 with a 95% interval excluding zero. **No
useful benefit:** one-sided 95% upper bound below +10 pp. Secondary analyses 1-6 and the regression-to-the-mean
note as in UI-3.

## Budgets, gauge and cutoff

- Conservative-charge caps per stage: screen Claude 2,400 requests / 36M tokens, Google 1,500 / 30M;
  measurement Claude 8,000 / 90M, Google 5,000 / 60M, Codex (Luna, leader only) 1,500 / 16M. Windows of at most
  3 h 50 min with per-model caps from each provider's remainder.
- **Account gauge (user rule), unchanged:** weekly ≥ 0.40 no new Claude workflow; weekly ≥ 0.45 stops all work;
  5-hour ≥ 0.85 pauses Claude until its reset; Codex rows only while both Codex windows are below 70%. The host
  session and the study profile share one seat, so the session's own work counts too. Cells lost to these rules
  or to the cutoff are reported as missing, never imputed; block A comes first so losses fall on block B.
- **Collection cutoff: December 9, 12:00 Eastern** (no window starts within 55 minutes of it).
- Account rule (December 5): only the claude4 session builds, runs and analyses this tier; the driver runs hidden.

## Threats recorded in advance

- Everything listed for UI-3 (author is a Claude model, synthetic business-rule sites, five families, low effort,
  one repeat, mutable aliases, noisy six-solo bands).
- This is a second design chosen after the first was too easy; the families and parameters were made harder
  without any model call on UI-4, but the redesign itself responds to UI-3's results. Any band and measurement
  result is reported together with the UI-3 screen.
- Rules on site pages test reading and integration as well as bookkeeping; a model that skips a page fails, by
  design. Larger limits make UI-4 rates not directly comparable with UI-3 or UI-2.
- Time: the measurement may not finish before the cutoff; partial blocks are reported as such.
