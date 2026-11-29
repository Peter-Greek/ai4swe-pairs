# Implementation tier (hard) campaign

Added November 28 because the repair tier was at ceiling (92.8%, 6/432 wrong
code) and no matched contrast excluded zero except a marginal planner-effort
one. Same 3 models x 2 efforts, 36 conditions and plan-then-code pipeline; the
coder implements from an empty stub under the full original contracts (18
projects, 60 nodes, 2,000 events, 8 packages), every private group plus a fresh
full-size instance per repeat. Two repeats, 288 workflows, 576 calls (192 per
provider, zero unknown). Uniform 8,192-token stage allowance (the guest bridge
maximum). Ran 05:18-06:45 ET in one window. A first attempt with 12,288/3-way
parallelism was rejected by guest/store guards before any model ran; it is kept
as `../compact-implement-measurement-20261128` and `../compact-implement-calibration-20261128`
(superseded). Final-source calibration passed 6/6.

Results: 239/288 passed (83.0%); mean private-case credit 96.5%. Failures concentrate
in portfolio (31/72 passed). [Analysis tables](analysis.md), [JSON](analysis.json),
[fuel sensitivity](regrade-fuel-x10.json).

- Pair vs coder's solo: -0.4 pp [-5.4, +7.1] success; cross-model vs own-model planner
  +2.6 pp [-3.1, +8.3]; medium vs low planner +2.1 pp [-2.1, +5.6]. Task-bootstrap, 8 tasks.
- 34 of 43 incorrect candidates pass with 10x WASI fuel: mostly unpruned 2^18
  enumeration exceeding the deterministic budget. The contract states sizes, not a
  compute budget, so report strict and 10x-fuel outcomes separately.
- Portfolio success varies more by coder (luna-medium 1/12 .. haiku-medium 9/12)
  than by planner (3/12 .. 7/12). Small cells; descriptive only.

Source change for this tier: `compact_tasks.build_hard`, implement-mode prompts
(repair prompts byte-identical), tier-specific output/caps in `compact_campaign`,
`measurement_tasks.holdout_scale` extraction (holdout tasks byte-identical), CLI
`--tier`. Pre-change source snapshot: `tmp/src-before-hard-tier-20261128/`.
450 non-integration tests and ruff passed before the 8192/2 constant change;
36 focused compact tests passed after it.
