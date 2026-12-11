# UI-2 browser measurement: analysis

Valid workflows: 77/80; pending or missing: 3. Intervals: percentile bootstrap over task instances (4,000 resamples, seed 680). Margin 10 pp.

| condition | n | passes | success | partial | median calls | median tokens | median active s | leader share | protocol errors | failures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| solo-hydrogen-low | 16 | 15 | 93.8% | 98.7% | 18 | 235103 | 178 | 0.0% | 0 | {'transport error': 1} |
| solo-haiku-low | 16 | 16 | 100.0% | 100.0% | 22 | 206503 | 157 | 0.0% | 4 | {} |
| luna-low-leads-hydrogen-low | 16 | 12 | 75.0% | 83.8% | 18 | 238568 | 193 | 14.1% | 12 | {'transport error': 1, 'wrong answer': 3} |
| luna-low-leads-haiku-low | 16 | 16 | 100.0% | 100.0% | 22 | 184246 | 160 | 16.4% | 14 | {} |
| opus-low-leads-haiku-low | 13 | 12 | 92.3% | 94.2% | 24 | 210075 | 154 | 7.8% | 2 | {'transport error': 1} |

| contrast | instances | mean | 95% CI | 90% CI | one-sided 95% upper | rejects +10 | equivalent | better/worse |
| --- | ---: | ---: | --- | --- | ---: | :---: | :---: | ---: |
| PRIMARY pairs vs worker solo (success) | 16 | -8.3 pp | [-18.8, +0.0] | [-16.7, -2.1] | -2.1 pp | yes | no | 0/3 |
| pairs vs worker solo (partial credit) | 16 | -6.5 pp | [-14.3, +0.0] | [-12.8, -1.6] | -1.6 pp | yes | no | 0/3 |
| luna leads hydrogen vs hydrogen solo | 16 | -18.8 pp | [-37.5, +0.0] | [-37.5, -6.2] | -6.2 pp | yes | no | 0/3 |
| luna leads haiku vs haiku solo | 16 | +0.0 pp | [+0.0, +0.0] | [+0.0, +0.0] | +0.0 pp | yes | yes | 0/0 |
| opus leads haiku vs haiku solo | 13 | -7.7 pp | [-23.1, +0.0] | [-23.1, +0.0] | +0.0 pp | yes | no | 0/1 |
| small-model pairs only (3, 4) vs solo | 16 | -9.4 pp | [-18.8, +0.0] | [-18.8, -3.1] | -3.1 pp | yes | no | 0/3 |
| EXPLORATORY opus leader vs luna leader (haiku worker) | 13 | -7.7 pp | [-23.1, +0.0] | [-23.1, +0.0] | +0.0 pp | yes | no | 0/1 |
| opus leader vs luna leader (partial) | 13 | -5.8 pp | [-17.3, +0.0] | [-17.3, +0.0] | +0.0 pp | yes | no | 0/1 |

Pooled (coding 36 + browser, all pairs): +0.0 pp, 95% CI [-4.6, +4.7], one-sided upper +3.9 pp, 261 matched pairs over 52 instances {'mid': 16, 'implement': 8, 'repair': 12, 'browser': 16}; partial +0.1 pp.

Pooled (coding 36 + browser, without Opus): +0.4 pp, 95% CI [-4.4, +5.2], one-sided upper +4.4 pp, 248 matched pairs over 52 instances {'mid': 16, 'implement': 8, 'repair': 12, 'browser': 16}; partial +0.4 pp.

Budget (conservative charge over all measurement runs):

- codex: 87 requests, 1,119,122 tokens charged (1,119,122 known; 0 usage-limit calls, 0 unknown)
- claude: 980 requests, 8,910,515 tokens charged (8,910,515 known; 0 usage-limit calls, 0 unknown)
- google: 498 requests, 6,921,983 tokens charged (6,921,983 known; 0 usage-limit calls, 0 unknown)
