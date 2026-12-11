# Compact coding campaign

126/126 workflows finished; 95 passed. Role: calibration.

Two native completions per successful workflow: plan, then implement. Queue/window waiting is excluded from active time.

| Configuration | Observed | Passed | Median active seconds |
| --- | ---: | ---: | ---: |
| solo-luna-low | 18 | 10 | 41.6 |
| solo-haiku-low | 18 | 12 | 43.8 |
| solo-hydrogen-low | 18 | 16 | 38.0 |
| opus-low-plans-luna-low | 18 | 12 | 46.0 |
| opus-low-plans-haiku-low | 18 | 12 | 43.4 |
| opus-low-plans-hydrogen-low | 18 | 17 | 33.0 |
| solo-opus-low | 18 | 16 | 34.4 |

Quota-blocked work remains queued. Native policy violations remain failures. Uncertain requests are never replayed; their full reservation remains charged.

Dollar subscription cost is not attributable. CLI internal formatting, cached input and reported thinking/output are counted. Mutable aliases and finite tasks limit generalization.

[Trial CSV](trials.csv) · [Call/context CSV](calls.csv) · [Matched comparisons](paired-comparisons.json) · [Summary](summary.json) · [Live status](status.json) · [Frozen plan](plan.json)
