# Mid tier (pre-registered) campaign

Pre-registration: [../../docs/mid-tier-preregistration.md](../../docs/mid-tier-preregistration.md),
SHA-256 `8cbf4e5a…` recorded in [preregistration.json](preregistration.json) before any
model call and unchanged afterward. Ran November 28, 21:25–22:21 ET: 240/240 workflows,
432 calls (144 per provider), zero unknown usage. Calibration 3/3.
[Tier analysis](analysis.md) · [all tiers + pooled](analysis-all-tiers.md) · [JSON](analysis.json).

## Results

235/240 passed (97.9%). As the pre-registration's threats anticipated, this tier is near
ceiling; its equivalence result is therefore weak on its own and the pooled result is
the primary claim.

- **Pre-registered pooled primary (36 task instances, low-effort cross-model pairs vs
  low-effort coder solo):** +1.9 pp, 95% CI [-3.2, +7.4], one-sided 95% upper bound
  **+6.5 pp < +10** → "pair is better by >= 10 pp" is rejected; the 90% interval
  [-2.3, +6.5] lies inside +/-10 pp → **equivalent within the margin**.
- All pairs vs solo, pooled (696 matched pairs): +1.4 pp [-1.6, +5.2], upper +4.5.
- Mid tier alone: pair vs solo 0.0 pp [-3.1, +3.1] (2 better / 2 worse); mean |difference|
  4.2 pp versus 2.1 pp for an identical solo re-run (noise floor -2.1 pp, 0/1).
- **Planning stage adds cost, not accuracy here:** direct (one call, no plan) passed 48/48
  with median 10.6K tokens / 14.6 s versus solo 20.9K / 23.0 s and pairs 17.6K / 23.7 s,
  i.e. 10.6 vs 4.7–4.9 successes per 100K tokens. Solo vs direct -2.1 pp, pair vs direct
  -2.1 pp (upper bounds 0.0).
- Failures: calc 4 (two candidates crashed on import/execution in the guest, both Haiku-low
  coding from another model's plan; two Luna-low solos failed the public unary-power
  example), justify 1 (Luna-low re-run). No output-limit or format failures.

What this does **not** show: that pairing is worse. Every interval includes zero or a small
positive value. The supported statement is "no meaningful benefit (upper bound +6.5 pp),
and on easy-to-mid tasks a single unplanned call is as accurate at about half the cost."

Source changes: `mid_cases.py` (oracles/generators), `compact_tasks.build_mid`, direct and
re-run conditions, skipped plan phase in the store, direct prompt variant (repair and
implement prompts byte-identical), CLI `--tier mid`. References in `tests/fixtures/mid/`.
468 non-integration tests and ruff passed before freezing. Pre-change snapshot:
`tmp/src-before-mid-tier-20261128/`.
