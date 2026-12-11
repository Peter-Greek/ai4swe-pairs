# Opus-planner coding tier: analysis (measurement)

256/256 finished. Status: {'passed': 230, 'incorrect': 24, 'output_format': 2}.
Bootstrap over task instances (4,000 resamples, seed 680). Margin 10 pp.

| condition | n | success | partial | median tokens | median s | successes/100K tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| direct-haiku-low | 16 | 87.5% | 93.3% | 5876 | 18.9 | 14.79 |
| direct-hydrogen-low | 16 | 93.8% | 94.6% | 13036 | 18.8 | 7.18 |
| direct-luna-low | 16 | 87.5% | 94.2% | 10609 | 20.4 | 8.14 |
| haiku-low-plans-hydrogen-low | 16 | 100.0% | 100.0% | 16553 | 26.5 | 5.90 |
| haiku-low-plans-luna-low | 16 | 75.0% | 99.2% | 14880 | 27.6 | 5.05 |
| hydrogen-low-plans-haiku-low | 16 | 93.8% | 98.7% | 20890 | 33.2 | 4.19 |
| hydrogen-low-plans-luna-low | 16 | 100.0% | 100.0% | 22917 | 32.3 | 3.70 |
| luna-low-plans-haiku-low | 16 | 68.8% | 76.4% | 16238 | 26.6 | 3.61 |
| luna-low-plans-hydrogen-low | 16 | 100.0% | 100.0% | 23070 | 27.3 | 4.31 |
| opus-low-plans-haiku-low | 16 | 87.5% | 89.4% | 9274 | 25.5 | 8.94 |
| opus-low-plans-hydrogen-low | 16 | 93.8% | 99.8% | 15822 | 25.5 | 5.83 |
| opus-low-plans-luna-low | 16 | 81.2% | 94.3% | 14078 | 27.8 | 5.74 |
| solo-haiku-low | 16 | 93.8% | 99.8% | 9773 | 24.7 | 9.03 |
| solo-hydrogen-low | 16 | 100.0% | 100.0% | 30406 | 32.3 | 3.28 |
| solo-luna-low | 16 | 81.2% | 97.7% | 20964 | 28.8 | 3.87 |
| solo-opus-low | 16 | 93.8% | 99.8% | 7130 | 19.8 | 13.10 |

| contrast | pairs | tasks | mean | 95% CI | 90% CI | one-sided 95% upper | rejects +10 | equivalent | better/worse |
| --- | ---: | ---: | ---: | --- | --- | ---: | :---: | :---: | ---: |
| PRIMARY opus-planned pair vs coder solo/success | 48 | 16 | -4.2 | [-14.6, +6.2] | [-12.5, +4.2] | +4.2 | yes | no | 3/5 |
| PRIMARY opus-planned pair vs coder solo/partial | 48 | 16 | -4.7 | [-10.0, +0.0] | [-9.0, -0.9] | -0.9 | yes | yes | 3/6 |
| opus planner vs mean small planner (same coder)/success | 48 | 16 | -2.1 | [-11.5, +8.3] | [-10.4, +6.2] | +6.2 | yes | no | 7/6 |
| opus planner vs mean small planner (same coder)/partial | 48 | 16 | -1.2 | [-4.7, +2.4] | [-4.1, +1.8] | +1.8 | yes | yes | 7/6 |
| small cross-model pair vs coder solo/success | 96 | 16 | -2.1 | [-7.3, +4.2] | [-6.2, +3.1] | +3.1 | yes | yes | 4/6 |
| small cross-model pair vs coder solo/partial | 96 | 16 | -3.5 | [-6.4, -1.0] | [-5.9, -1.2] | -1.2 | yes | yes | 6/7 |
| solo vs direct/success | 48 | 16 | +2.1 | [-10.4, +14.6] | [-8.3, +12.5] | +12.5 | no | no | 4/3 |
| solo vs direct/partial | 48 | 16 | +5.2 | [-0.3, +11.1] | [+1.1, +10.7] | +10.7 | no | no | 5/3 |
| opus-planned pair vs direct/success | 48 | 16 | -2.1 | [-10.4, +6.2] | [-10.4, +6.2] | +6.2 | yes | no | 4/5 |
| opus-planned pair vs direct/partial | 48 | 16 | +0.5 | [-6.3, +7.4] | [-5.0, +6.0] | +6.0 | yes | yes | 5/5 |
| opus solo vs mean coder solo (descriptive)/success | 16 | 16 | +2.1 | [-16.7, +16.7] | [-12.5, +14.6] | +14.6 | no | no | 3/1 |
| opus solo vs mean coder solo (descriptive)/partial | 16 | 16 | +0.6 | [-0.3, +1.9] | [-0.2, +1.7] | +1.7 | yes | yes | 3/1 |
| pooled small pairs (4 tiers) | 312 | 52 | +0.6 | [-3.2, +4.8] | [-2.6, +4.2] | +4.2 | yes | yes | 15/13 |

Per coder (success):

- luna-low: PRIMARY opus-planned pair: +0.0 [-25.0, +25.0]; opus planner: -6.2 [-28.1, +12.5]; small cross-model pair: +6.2 [-6.2, +18.8]
- haiku-low: PRIMARY opus-planned pair: -6.2 [-25.0, +12.5]; opus planner: +6.2 [-9.4, +21.9]; small cross-model pair: -12.5 [-25.0, +0.0]
- hydrogen-low: PRIMARY opus-planned pair: -6.2 [-18.8, +0.0]; opus planner: -6.2 [-18.8, +0.0]; small cross-model pair: +0.0 [+0.0, +0.0]
