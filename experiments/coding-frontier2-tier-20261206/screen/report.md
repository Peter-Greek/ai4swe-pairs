# Compact coding campaign

105/105 workflows finished; 42 passed. Role: calibration.

Two native completions per successful workflow: plan, then implement. Queue/window waiting is excluded from active time.

| Configuration | Observed | Passed | Median active seconds |
| --- | ---: | ---: | ---: |
| solo-luna-low | 15 | 0 | 83.8 |
| solo-haiku-low | 15 | 2 | 295.7 |
| solo-hydrogen-low | 15 | 11 | 63.0 |
| opus-low-plans-luna-low | 15 | 4 | 93.1 |
| opus-low-plans-haiku-low | 15 | 0 | 307.3 |
| opus-low-plans-hydrogen-low | 15 | 11 | 58.0 |
| solo-opus-low | 15 | 14 | 60.4 |

Quota-blocked work remains queued. Native policy violations remain failures. Uncertain requests are never replayed; their full reservation remains charged.

Dollar subscription cost is not attributable. CLI internal formatting, cached input and reported thinking/output are counted. Mutable aliases and finite tasks limit generalization.

[Trial CSV](trials.csv) · [Call/context CSV](calls.csv) · [Matched comparisons](paired-comparisons.json) · [Summary](summary.json) · [Live status](status.json) · [Frozen plan](plan.json)
