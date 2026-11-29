# Compact campaign analysis

Bootstrap intervals resample task instances (the independent unit), within tier when pooled.
Pre-registered margin: 10 pp. 'Rejects +10' means the one-sided 95% upper bound of (pair - solo) is below +10 pp; 'equivalent' means the 90% interval lies inside +/-10 pp.

## compact-mid-measurement-20261128

240/240 finished; success 97.9%, mean private-case credit 99.0%. Status: {'incorrect': 5, 'passed': 235}.

| role | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| cross-model | 96 | 97.9% | 97.9% | 17609 | 23.7 | 4.90 |
| direct | 48 | 100.0% | 100.0% | 10564 | 14.6 | 10.63 |
| solo | 48 | 97.9% | 100.0% | 20862 | 23.0 | 4.68 |
| solo-rerun | 48 | 95.8% | 99.2% | 20890 | 22.8 | 5.12 |

| coder | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 80 | 97.5% | 97.5% | 10984 | 21.5 | 7.78 |
| hydrogen-low | 80 | 100.0% | 100.0% | 22337 | 21.2 | 4.56 |
| luna-low | 80 | 96.2% | 99.5% | 20460 | 25.0 | 5.08 |

| planner | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 64 | 100.0% | 100.0% | 14048 | 22.7 | 7.94 |
| hydrogen-low | 64 | 98.4% | 98.4% | 24262 | 24.4 | 3.68 |
| luna-low | 64 | 93.8% | 97.8% | 20862 | 22.7 | 4.61 |
| none | 48 | 100.0% | 100.0% | 10564 | 14.6 | 10.63 |

| family | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| calc | 60 | 93.3% | 96.7% | 18776 | 34.0 | 4.68 |
| holds | 60 | 100.0% | 100.0% | 16756 | 23.0 | 5.64 |
| justify | 60 | 98.3% | 99.3% | 15407 | 20.8 | 5.89 |
| lfu | 60 | 100.0% | 100.0% | 15311 | 20.1 | 5.95 |

| matched contrast | pairs | tasks | mean | 95% CI | 90% CI | one-sided 95% upper | rejects +10 | equivalent | better/worse |
| --- | ---: | ---: | ---: | --- | --- | ---: | :---: | :---: | ---: |
| pair_vs_coder_solo/success | 96 | 16 | +0.0 pp | [-3.1, +3.1] | [-2.1, +2.1] | +2.1 | yes | yes | 2/2 |
| pair_vs_coder_solo/partial | 96 | 16 | -2.1 pp | [-5.2, +0.0] | [-4.2, +0.0] | +0.0 | yes | yes | 0/2 |
| low_cross_pair_vs_low_solo/success | 96 | 16 | +0.0 pp | [-3.1, +3.1] | [-2.1, +2.1] | +2.1 | yes | yes | 2/2 |
| low_cross_pair_vs_low_solo/partial | 96 | 16 | -2.1 pp | [-5.2, +0.0] | [-4.2, +0.0] | +0.0 | yes | yes | 0/2 |
| cross_vs_own_model_planner/success | 96 | 16 | +0.0 pp | [-3.1, +3.1] | [-2.1, +2.1] | +2.1 | yes | yes | 2/2 |
| cross_vs_own_model_planner/partial | 96 | 16 | -2.1 pp | [-5.2, +0.0] | [-4.2, +0.0] | +0.0 | yes | yes | 0/2 |
| solo_rerun_vs_solo (noise floor)/success | 48 | 16 | -2.1 pp | [-6.2, +0.0] | [-6.2, +0.0] | +0.0 | yes | yes | 0/1 |
| solo_rerun_vs_solo (noise floor)/partial | 48 | 16 | -0.8 pp | [-2.5, +0.0] | [-2.5, +0.0] | +0.0 | yes | yes | 0/1 |
| solo_vs_direct/success | 48 | 16 | -2.1 pp | [-6.2, +0.0] | [-6.2, +0.0] | +0.0 | yes | yes | 0/1 |
| solo_vs_direct/partial | 48 | 16 | +0.0 pp | [+0.0, +0.0] | [+0.0, +0.0] | +0.0 | yes | yes | 0/0 |
| pair_vs_direct/success | 96 | 16 | -2.1 pp | [-5.2, +0.0] | [-4.2, +0.0] | +0.0 | yes | yes | 0/2 |
| pair_vs_direct/partial | 96 | 16 | -2.1 pp | [-5.2, +0.0] | [-4.2, +0.0] | +0.0 | yes | yes | 0/2 |

## compact-implement-measurement-20261128-v2

288/288 finished; success 83.0%, mean private-case credit 96.5%. Status: {'incorrect': 43, 'output_format': 1, 'output_limit': 5, 'passed': 239}.

| role | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| cross-model | 192 | 83.9% | 97.6% | 19750 | 29.1 | 3.91 |
| same-model-mixed-effort | 48 | 79.2% | 95.5% | 20668 | 28.2 | 3.94 |
| solo | 48 | 83.3% | 93.4% | 20680 | 27.6 | 4.04 |

| coder | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 48 | 81.2% | 99.2% | 15380 | 27.4 | 4.72 |
| haiku-medium | 48 | 91.7% | 96.6% | 16944 | 31.4 | 4.94 |
| hydrogen-low | 48 | 87.5% | 99.6% | 22394 | 26.5 | 3.93 |
| hydrogen-medium | 48 | 89.6% | 89.6% | 24404 | 37.6 | 3.51 |
| luna-low | 48 | 79.2% | 97.3% | 20640 | 27.4 | 3.62 |
| luna-medium | 48 | 68.8% | 96.9% | 20686 | 28.1 | 3.29 |

| planner | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 48 | 89.6% | 97.7% | 14581 | 26.2 | 6.41 |
| haiku-medium | 48 | 87.5% | 97.5% | 14738 | 27.2 | 6.09 |
| hydrogen-low | 48 | 83.3% | 97.1% | 27744 | 29.9 | 3.01 |
| hydrogen-medium | 48 | 83.3% | 96.8% | 27332 | 40.2 | 2.81 |
| luna-low | 48 | 72.9% | 92.9% | 20670 | 26.8 | 3.60 |
| luna-medium | 48 | 81.2% | 97.2% | 20666 | 25.9 | 3.99 |

| family | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ledger | 72 | 98.6% | 98.8% | 20650 | 25.0 | 4.83 |
| packages | 72 | 91.7% | 97.0% | 20768 | 33.9 | 4.22 |
| portfolio | 72 | 43.1% | 90.4% | 20800 | 33.7 | 1.90 |
| route | 72 | 98.6% | 99.9% | 20356 | 23.9 | 5.06 |

| matched contrast | pairs | tasks | mean | 95% CI | 90% CI | one-sided 95% upper | rejects +10 | equivalent | better/worse |
| --- | ---: | ---: | ---: | --- | --- | ---: | :---: | :---: | ---: |
| pair_vs_coder_solo/success | 240 | 8 | -0.4 pp | [-5.4, +7.1] | [-5.0, +6.2] | +6.2 | yes | yes | 18/19 |
| pair_vs_coder_solo/partial | 240 | 8 | +3.8 pp | [-2.8, +13.3] | [-2.2, +11.7] | +11.7 | no | no | 25/26 |
| low_cross_pair_vs_low_solo/success | 48 | 8 | -2.1 pp | [-18.8, +12.5] | [-14.6, +8.3] | +8.3 | yes | no | 3/4 |
| low_cross_pair_vs_low_solo/partial | 48 | 8 | +3.8 pp | [-0.6, +12.1] | [-0.5, +12.0] | +12.0 | no | no | 4/7 |
| cross_vs_own_model_planner/success | 192 | 8 | +2.6 pp | [-3.1, +8.3] | [-2.6, +7.3] | +7.3 | yes | yes | 20/15 |
| cross_vs_own_model_planner/partial | 192 | 8 | +3.1 pp | [-2.4, +8.6] | [-1.5, +7.8] | +7.8 | yes | yes | 22/20 |
| medium_vs_low_planner/success | 144 | 8 | +2.1 pp | [-2.1, +5.6] | [-1.4, +5.6] | +5.6 | yes | yes | 14/11 |
| medium_vs_low_planner/partial | 144 | 8 | +1.3 pp | [-1.1, +4.4] | [-1.0, +3.8] | +3.8 | yes | yes | 16/14 |

## compact-measurement-20261124-v2

432/432 finished; success 92.8%, mean private-case credit 93.4%. Status: {'incorrect': 6, 'output_format': 4, 'output_limit': 20, 'passed': 401, 'unknown': 1}.

| role | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| cross-model | 288 | 92.7% | 93.1% | 18916 | 26.4 | 4.33 |
| same-model-mixed-effort | 72 | 95.8% | 95.8% | 21144 | 25.6 | 4.56 |
| solo | 72 | 90.3% | 91.9% | 21108 | 24.0 | 4.36 |

| coder | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 72 | 97.2% | 97.6% | 15800 | 24.2 | 5.64 |
| haiku-medium | 72 | 94.4% | 94.4% | 16364 | 26.6 | 5.53 |
| hydrogen-low | 72 | 98.6% | 99.8% | 22562 | 24.2 | 4.27 |
| hydrogen-medium | 72 | 72.2% | 72.2% | 24422 | 35.3 | 2.73 |
| luna-low | 72 | 95.8% | 97.5% | 21145 | 24.3 | 4.45 |
| luna-medium | 72 | 98.6% | 98.6% | 21134 | 26.2 | 4.47 |

| planner | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 72 | 91.7% | 93.2% | 15503 | 25.4 | 6.18 |
| haiku-medium | 72 | 94.4% | 94.9% | 15682 | 26.7 | 6.32 |
| hydrogen-low | 72 | 93.1% | 93.1% | 26920 | 26.3 | 3.35 |
| hydrogen-medium | 72 | 94.4% | 94.4% | 25870 | 34.8 | 3.30 |
| luna-low | 72 | 88.9% | 90.1% | 21114 | 22.4 | 4.31 |
| luna-medium | 72 | 94.4% | 94.4% | 21176 | 23.1 | 4.57 |

| family | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ledger | 108 | 99.1% | 99.1% | 20718 | 23.8 | 4.82 |
| packages | 108 | 88.9% | 90.3% | 20913 | 27.3 | 4.19 |
| portfolio | 108 | 84.3% | 85.0% | 21338 | 30.1 | 3.67 |
| route | 108 | 99.1% | 99.1% | 20689 | 22.9 | 4.91 |

| matched contrast | pairs | tasks | mean | 95% CI | 90% CI | one-sided 95% upper | rejects +10 | equivalent | better/worse |
| --- | ---: | ---: | ---: | --- | --- | ---: | :---: | :---: | ---: |
| pair_vs_coder_solo/success | 360 | 12 | +3.1 pp | [-1.4, +8.3] | [-0.8, +7.5] | +7.5 | yes | yes | 24/13 |
| pair_vs_coder_solo/partial | 360 | 12 | +1.7 pp | [-1.7, +5.7] | [-1.2, +5.0] | +5.0 | yes | yes | 24/14 |
| low_cross_pair_vs_low_solo/success | 72 | 12 | +6.9 pp | [-2.8, +20.8] | [-1.4, +18.1] | +18.1 | no | no | 6/1 |
| low_cross_pair_vs_low_solo/partial | 72 | 12 | +4.8 pp | [-0.5, +13.2] | [-0.2, +11.7] | +11.7 | no | no | 6/1 |
| cross_vs_own_model_planner/success | 288 | 12 | -0.3 pp | [-3.8, +2.8] | [-3.1, +2.4] | +2.4 | yes | yes | 13/14 |
| cross_vs_own_model_planner/partial | 288 | 12 | -0.8 pp | [-4.2, +2.5] | [-3.6, +1.9] | +1.9 | yes | yes | 13/14 |
| medium_vs_low_planner/success | 216 | 12 | +3.2 pp | [+0.5, +6.0] | [+0.9, +5.6] | +5.6 | yes | yes | 11/4 |
| medium_vs_low_planner/partial | 216 | 12 | +2.5 pp | [+0.1, +4.8] | [+0.5, +4.5] | +4.5 | yes | yes | 11/4 |

## pooled (all tiers, stratified)

960/960 finished; success 91.1%, mean private-case credit 95.7%. Status: {'incorrect': 54, 'output_format': 5, 'output_limit': 25, 'passed': 875, 'unknown': 1}.

| role | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| cross-model | 576 | 90.6% | 95.4% | 18916 | 26.6 | 4.28 |
| direct | 48 | 100.0% | 100.0% | 10564 | 14.6 | 10.63 |
| same-model-mixed-effort | 120 | 89.2% | 95.7% | 20894 | 26.8 | 4.32 |
| solo | 168 | 90.5% | 94.6% | 20845 | 24.3 | 4.36 |
| solo-rerun | 48 | 95.8% | 99.2% | 20890 | 22.8 | 5.12 |

| coder | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 200 | 93.5% | 98.0% | 14690 | 23.5 | 6.09 |
| haiku-medium | 120 | 93.3% | 95.3% | 16500 | 28.0 | 5.29 |
| hydrogen-low | 200 | 96.5% | 99.8% | 22550 | 22.8 | 4.30 |
| hydrogen-medium | 120 | 79.2% | 79.2% | 24422 | 35.7 | 3.03 |
| luna-low | 200 | 92.0% | 98.2% | 20707 | 25.4 | 4.47 |
| luna-medium | 120 | 86.7% | 97.9% | 20878 | 26.5 | 4.01 |

| planner | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| haiku-low | 184 | 94.0% | 96.7% | 14684 | 24.2 | 6.80 |
| haiku-medium | 120 | 91.7% | 95.9% | 15416 | 27.0 | 6.23 |
| hydrogen-low | 184 | 92.4% | 96.0% | 24843 | 26.4 | 3.37 |
| hydrogen-medium | 120 | 90.0% | 95.4% | 26346 | 36.6 | 3.10 |
| luna-low | 184 | 86.4% | 93.5% | 20845 | 23.6 | 4.23 |
| luna-medium | 120 | 89.2% | 95.6% | 20980 | 24.2 | 4.34 |
| none | 48 | 100.0% | 100.0% | 10564 | 14.6 | 10.63 |

| family | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| calc | 60 | 93.3% | 96.7% | 18776 | 34.0 | 4.68 |
| holds | 60 | 100.0% | 100.0% | 16756 | 23.0 | 5.64 |
| justify | 60 | 98.3% | 99.3% | 15407 | 20.8 | 5.89 |
| ledger | 180 | 98.9% | 99.0% | 20650 | 24.1 | 4.82 |
| lfu | 60 | 100.0% | 100.0% | 15311 | 20.1 | 5.95 |
| packages | 180 | 90.0% | 93.0% | 20810 | 30.7 | 4.20 |
| portfolio | 180 | 67.8% | 87.2% | 21309 | 30.8 | 2.97 |
| route | 180 | 98.9% | 99.4% | 20398 | 23.3 | 4.97 |

| matched contrast | pairs | tasks | mean | 95% CI | 90% CI | one-sided 95% upper | rejects +10 | equivalent | better/worse |
| --- | ---: | ---: | ---: | --- | --- | ---: | :---: | :---: | ---: |
| pair_vs_coder_solo/success | 696 | 36 | +1.4 pp | [-1.6, +5.2] | [-1.1, +4.5] | +4.5 | yes | yes | 44/34 |
| pair_vs_coder_solo/partial | 696 | 36 | +1.9 pp | [-1.1, +5.7] | [-0.7, +5.0] | +5.0 | yes | yes | 49/42 |
| low_cross_pair_vs_low_solo/success | 216 | 36 | +1.9 pp | [-3.2, +7.4] | [-2.3, +6.5] | +6.5 | yes | yes | 11/7 |
| low_cross_pair_vs_low_solo/partial | 216 | 36 | +1.5 pp | [-1.1, +4.9] | [-0.8, +4.3] | +4.3 | yes | yes | 10/10 |
| cross_vs_own_model_planner/success | 576 | 36 | +0.7 pp | [-1.9, +3.1] | [-1.4, +2.8] | +2.8 | yes | yes | 35/31 |
| cross_vs_own_model_planner/partial | 576 | 36 | +0.3 pp | [-2.1, +2.7] | [-1.7, +2.4] | +2.4 | yes | yes | 35/36 |
| medium_vs_low_planner/success | 360 | 20 | +2.8 pp | [+0.6, +5.0] | [+0.8, +4.7] | +4.7 | yes | yes | 25/15 |
| medium_vs_low_planner/partial | 360 | 20 | +2.0 pp | [+0.3, +3.9] | [+0.5, +3.6] | +3.6 | yes | yes | 27/18 |
| solo_rerun_vs_solo (noise floor)/success | 48 | 16 | -2.1 pp | [-6.2, +0.0] | [-6.2, +0.0] | +0.0 | yes | yes | 0/1 |
| solo_rerun_vs_solo (noise floor)/partial | 48 | 16 | -0.8 pp | [-2.5, +0.0] | [-2.5, +0.0] | +0.0 | yes | yes | 0/1 |
| solo_vs_direct/success | 48 | 16 | -2.1 pp | [-6.2, +0.0] | [-6.2, +0.0] | +0.0 | yes | yes | 0/1 |
| solo_vs_direct/partial | 48 | 16 | +0.0 pp | [+0.0, +0.0] | [+0.0, +0.0] | +0.0 | yes | yes | 0/0 |
| pair_vs_direct/success | 96 | 16 | -2.1 pp | [-5.2, +0.0] | [-4.2, +0.0] | +0.0 | yes | yes | 0/2 |
| pair_vs_direct/partial | 96 | 16 | -2.1 pp | [-5.2, +0.0] | [-4.2, +0.0] | +0.0 | yes | yes | 0/2 |

