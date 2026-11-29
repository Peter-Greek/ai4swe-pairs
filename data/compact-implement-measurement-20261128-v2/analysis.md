# Compact campaign analysis

Descriptive. Bootstrap intervals resample task instances (the independent unit); conditions sharing a task are not independent samples.

## compact-implement-measurement-20261128-v2

288/288 finished; success 83.0%, mean private-case credit 96.5%. Status: {'incorrect': 43, 'output_format': 1, 'output_limit': 5, 'passed': 239}.

| kind | n | success | partial credit | median tokens | median s |
| --- | ---: | ---: | ---: | ---: | ---: |
| cross-model | 192 | 83.9% | 97.6% | 19750 | 29.1 |
| same-model-mixed-effort | 48 | 79.2% | 95.5% | 20668 | 28.2 |
| solo | 48 | 83.3% | 93.4% | 20680 | 27.6 |

| coder | n | success | partial credit | median tokens | median s |
| --- | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 48 | 81.2% | 99.2% | 15380 | 27.4 |
| haiku-medium | 48 | 91.7% | 96.6% | 16944 | 31.4 |
| hydrogen-low | 48 | 87.5% | 99.6% | 22394 | 26.5 |
| hydrogen-medium | 48 | 89.6% | 89.6% | 24404 | 37.6 |
| luna-low | 48 | 79.2% | 97.3% | 20640 | 27.4 |
| luna-medium | 48 | 68.8% | 96.9% | 20686 | 28.1 |

| planner | n | success | partial credit | median tokens | median s |
| --- | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 48 | 89.6% | 97.7% | 14581 | 26.2 |
| haiku-medium | 48 | 87.5% | 97.5% | 14738 | 27.2 |
| hydrogen-low | 48 | 83.3% | 97.1% | 27744 | 29.9 |
| hydrogen-medium | 48 | 83.3% | 96.8% | 27332 | 40.2 |
| luna-low | 48 | 72.9% | 92.9% | 20670 | 26.8 |
| luna-medium | 48 | 81.2% | 97.2% | 20666 | 25.9 |

| family | n | success | partial credit | median tokens | median s |
| --- | ---: | ---: | ---: | ---: | ---: |
| ledger | 72 | 98.6% | 98.8% | 20650 | 25.0 |
| packages | 72 | 91.7% | 97.0% | 20768 | 33.9 |
| portfolio | 72 | 43.1% | 90.4% | 20800 | 33.7 |
| route | 72 | 98.6% | 99.9% | 20356 | 23.9 |

| matched contrast | pairs | tasks | mean diff | 95% task-bootstrap CI | better | worse |
| --- | ---: | ---: | ---: | --- | ---: | ---: |
| pair_vs_coder_solo/success | 240 | 8 | -0.4 pp | [-5.4, +7.1] | 18 | 19 |
| pair_vs_coder_solo/partial | 240 | 8 | +3.8 pp | [-2.8, +13.3] | 25 | 26 |
| cross_vs_own_model_planner/success | 192 | 8 | +2.6 pp | [-3.1, +8.3] | 20 | 15 |
| cross_vs_own_model_planner/partial | 192 | 8 | +3.1 pp | [-2.4, +8.6] | 22 | 20 |
| medium_vs_low_planner/success | 144 | 8 | +2.1 pp | [-2.1, +5.6] | 14 | 11 |
| medium_vs_low_planner/partial | 144 | 8 | +1.3 pp | [-1.1, +4.4] | 16 | 14 |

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

