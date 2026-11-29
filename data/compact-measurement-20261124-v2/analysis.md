# Compact campaign analysis

Descriptive. Bootstrap intervals resample task instances (the independent unit); conditions sharing a task are not independent samples.

## compact-measurement-20261124-v2

432/432 finished; success 92.8%, mean private-case credit 93.4%. Status: {'incorrect': 6, 'output_format': 4, 'output_limit': 20, 'passed': 401, 'unknown': 1}.

| kind | n | success | partial credit | median tokens | median s |
| --- | ---: | ---: | ---: | ---: | ---: |
| cross-model | 288 | 92.7% | 93.1% | 18916 | 26.4 |
| same-model-mixed-effort | 72 | 95.8% | 95.8% | 21144 | 25.6 |
| solo | 72 | 90.3% | 91.9% | 21108 | 24.0 |

| coder | n | success | partial credit | median tokens | median s |
| --- | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 72 | 97.2% | 97.6% | 15800 | 24.2 |
| haiku-medium | 72 | 94.4% | 94.4% | 16364 | 26.6 |
| hydrogen-low | 72 | 98.6% | 99.8% | 22562 | 24.2 |
| hydrogen-medium | 72 | 72.2% | 72.2% | 24422 | 35.3 |
| luna-low | 72 | 95.8% | 97.5% | 21145 | 24.3 |
| luna-medium | 72 | 98.6% | 98.6% | 21134 | 26.2 |

| planner | n | success | partial credit | median tokens | median s |
| --- | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 72 | 91.7% | 93.2% | 15503 | 25.4 |
| haiku-medium | 72 | 94.4% | 94.9% | 15682 | 26.7 |
| hydrogen-low | 72 | 93.1% | 93.1% | 26920 | 26.3 |
| hydrogen-medium | 72 | 94.4% | 94.4% | 25870 | 34.8 |
| luna-low | 72 | 88.9% | 90.1% | 21114 | 22.4 |
| luna-medium | 72 | 94.4% | 94.4% | 21176 | 23.1 |

| family | n | success | partial credit | median tokens | median s |
| --- | ---: | ---: | ---: | ---: | ---: |
| ledger | 108 | 99.1% | 99.1% | 20718 | 23.8 |
| packages | 108 | 88.9% | 90.3% | 20913 | 27.3 |
| portfolio | 108 | 84.3% | 85.0% | 21338 | 30.1 |
| route | 108 | 99.1% | 99.1% | 20689 | 22.9 |

| matched contrast | pairs | tasks | mean diff | 95% task-bootstrap CI | better | worse |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| pair_vs_coder_solo/success | 360 | 12 | +3.1 pp | [-1.4, +8.3] | 24 | 13 |
| pair_vs_coder_solo/partial | 360 | 12 | +1.7 pp | [-1.7, +5.7] | 24 | 14 |
| cross_vs_own_model_planner/success | 288 | 12 | -0.3 pp | [-3.8, +2.8] | 13 | 14 |
| cross_vs_own_model_planner/partial | 288 | 12 | -0.8 pp | [-4.2, +2.4] | 13 | 14 |
| medium_vs_low_planner/success | 216 | 12 | +3.2 pp | [+0.5, +6.0] | 11 | 4 |
| medium_vs_low_planner/partial | 216 | 12 | +2.5 pp | [+0.1, +4.8] | 11 | 4 |

