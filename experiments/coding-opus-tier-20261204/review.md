# Opus-planner coding tier (Dec 4-5, 2026)

The user asked for harder coding problems with Claude Opus 5.5 as the planner for the small coders, to see
whether a stronger planner helps where small planners did not. Design and decision rules:
[pre-registration](../../docs/opus-tier-preregistration.md). This file keeps verified facts separate from
plans and interpretation.

## Prepared before any call (verified)

- Built and tested in a staging copy (`tmp/opus-tier-staging/`) while the browser measurement held the
  frozen `src/`; merged only after browser collection ended.
- Task version `compact-implement-2`: the implementation families (portfolio, route, ledger, packages) on fresh
  seeds, with the grading compute budget (10 billion WebAssembly instructions per private group) stated in the
  contract. 16 measurement instances (r1..r4) and separate calibration instances.
- Validation (`tests/test_compact_opus_tier.py`, 44 tests, zero inference): references pass every group of
  all 20 instances (at most about 1.2 of 10 billion instructions, of which about 1.13 billion is interpreter
  startup); one realistic mutant per family fails all 16 measurement instances; plain 2^18 subset
  enumeration passes the small groups but exhausts the budget on both 18-project groups; oracles agree
  with the references on 30 extra seeds per family; frozen implementation-tier tasks are byte-identical.
- Campaign changes (`compact_campaign`): tier `opus` with 16 conditions per instance (3 solos, 3
  Opus-planned pairs, 3 direct, 6 small cross-model pairs, 1 Opus solo), per-provider caps (Codex 300 / 5M,
  Google 300 / 5M, Claude 300 / 4M) and an operator pause file `PAUSE-<provider>` for the account gauge.
  Earlier plans are unaffected (they lack the new keys).
- Tools: [run_coding.py](tools/run_coding.py) (bounded sessions under the gauge),
  [register_coding.py](tools/register_coding.py); analysis `scripts/analyze_opus_tier.py`.

- Merged into `src/` at about 14:56 UTC after the browser runs ended (staging and `src` byte-identical afterwards).
  Full non-UI suite **579 passed, 12 failed** (the same 12 date-dependent compact tests; 54/54 with the pinned
  clock), ruff passed ([readiness/](readiness/)). Source hash `f7698f87…` ([source-hashes.json](source-hashes.json));
  guest bridge unchanged (`f60fa261…`).
- Plans: [calibration/plan.json](calibration/plan.json) (14 workflows, hash `80e5bbcd…`) and
  [measurement/plan.json](measurement/plan.json) (256 workflows, hash `556bdeb2…`), deadline Dec 9 16:00 UTC.
- [measurement/preregistration.json](measurement/preregistration.json): document SHA-256
  `85994b59623de4aa19d1bf5b13523ecc90f1c77eaf4a886fe9ecba236389f196`, registered 14:59 UTC with zero calls on
  either plan.

## Collection

### Calibration (verified; separate instances, not analysed)

Started after the 15:30 UTC five-hour reset (gauge 5-hour 0, weekly 0.10). 15:31-15:36 UTC, 14/14 workflows, 28
calls, 0 unknown usage, no infrastructure error ([trials](calibration/trials.csv), [calls](calibration/calls.csv)).
Every route worked, including Opus as planner and as solo. Route passed 7/7; portfolio passed 3/7 (Luna solo,
Opus plans for Luna and Opus plans for Haiku incorrect; Haiku solo output-format failure), so the tier is below
ceiling and solvable (Opus solo, Hydrogen solo and Opus plans for Hydrogen passed portfolio).

### Measurement (verified)

15:37-16:47 UTC in one session under [run_coding.py](tools/run_coding.py): **256/256 workflows, 230 passed
(89.8%)**, 464 calls, 0 unknown usage, no provider deferral or pause. Gauge: 5-hour 0.03 → 0.27, weekly 0.10 →
0.12. Files: [trials](measurement/trials.csv), [calls](measurement/calls.csv),
[analysis](measurement/analysis.md) ([JSON](measurement/analysis.json)),
[10x-fuel re-grade](measurement/regrade-fuel-x10.json), [driver log](measurement-driver-log.jsonl).

| Provider | Requests (cal + meas.) | Tokens (cal + meas.) | Cap |
| --- | ---: | ---: | --- |
| Codex (Luna) | 6 + 128 = 134 | 64,093 + 1,358,543 = 1,422,636 | 300 / 5M |
| Claude team plan (Haiku + Opus) | 16 + 208 = 224 | 74,923 + 1,015,388 = 1,090,311 | 300 / 4M |
| Google (Hydrogen) | 6 + 128 = 134 | 76,453 + 1,821,982 = 1,898,435 | 300 / 5M |

| Coder | Solo | Opus plans | Small planners (2 each) | Direct |
| --- | ---: | ---: | ---: | ---: |
| Luna | 13/16 | 13/16 | 28/32 (Haiku 12, Hydrogen 16) | 14/16 |
| Haiku | 15/16 | 14/16 | 26/32 (Luna 11, Hydrogen 15) | 14/16 |
| Hydrogen | 16/16 | 15/16 | 32/32 | 15/16 |
| Opus solo | 15/16 | | | |

- **Primary (pre-registered): Opus-planned pair minus the coder's solo = −4.2 pp, 95% CI [−14.6, +6.2],
  90% CI [−12.5, +4.2], one-sided 95% upper bound +4.2 pp** (48 matched pairs, 16 instances; 3 better, 5
  worse). A strong-planner benefit of 10 pp or more is rejected; equivalence within ±10 pp is not shown.
  Hydrogen's solo passed 16/16, so its contrast is ceiling-limited.
- Opus planner vs the mean small planner for the same coder: −2.1 pp [−11.5, +8.3].
- Small cross-model pair vs coder solo: −2.1 pp [−7.3, +4.2], equivalent within ±10 pp. Pooled with the three
  earlier coding tiers (52 instances): +0.6 pp [−3.2, +4.8], one-sided upper +4.2 pp.
- Planning at all: solo − direct +2.1 pp [−10.4, +14.6]; Opus-planned pair − direct −2.1 pp [−10.4, +6.2].
  Opus solo minus the mean coder solo +2.1 pp [−16.7, +16.7] (descriptive).
- Partial credit: Opus-planned pair − solo −4.7 pp [−10.0, 0.0].
- Cost (median tokens per workflow): direct 5.9-13.0K, Opus-planned 9.3-15.8K, solo 9.8-30.4K, Opus solo 7.1K.
- **By family:** route 64/64, ledger 58/64, packages 58/64, portfolio 50/64. Failures: 24 incorrect, 2
  output-format (both portfolio). With 10x fuel, 7 of the 24 gradable failures would pass (the implementation
  tier: 34 of 43), so stating the budget removed most budget failures; the rest are wrong logic (ledger atomicity
  and replay, package assignment, portfolio oracle cases).

## Interpretation (mine, not part of the verified record)

A stronger planner did not help the small coders on these harder problems: the Opus-planned pairs were slightly
below the coders' own solos and below the same coders with small planners, and every interval includes zero.
The weakest pairs were Luna planning for Haiku (11/16) and Haiku planning for Luna (12/16), so a bad plan can
hurt, but a good plan from Opus did not lift a competent coder. Opus solo was not clearly better than the best
small solo (Hydrogen 16/16). Together with the small-planner result, planning by another model adds cost without
a measurable accuracy gain on these tasks.
