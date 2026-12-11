# UI-4 browser frontier tier: screen analysis

Valid workflows: 36/45; pending 9, at the attempt limit 0. Intervals: percentile bootstrap over task instances (4,000 resamples, seed 680).

### By condition

| group | n | passes | success | partial | median calls | median tokens | median active s | leader share | protocol errors | failures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| solo-hydrogen-low | 6 | 4 | 66.7% | 87.7% | 30 | 593570 | 357 | 0.0% | 0 | {'transport error': 1, 'wrong answer or not saved': 1} |
| solo-haiku-low | 15 | 15 | 100.0% | 100.0% | 37 | 774788 | 610 | 0.0% | 7 | {} |
| solo-opus-low | 15 | 15 | 100.0% | 100.0% | 32 | 511779 | 338 | 0.0% | 5 | {} |

### Family expenses

| group | n | passes | success | partial | median calls | median tokens | median active s | leader share | protocol errors | failures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| solo-hydrogen-low | 2 | 2 | 100.0% | 100.0% | 30 | 593570 | 357 | 0.0% | 0 | {} |
| solo-haiku-low | 3 | 3 | 100.0% | 100.0% | 39 | 915425 | 643 | 0.0% | 1 | {} |
| solo-opus-low | 3 | 3 | 100.0% | 100.0% | 30 | 474822 | 299 | 0.0% | 1 | {} |

### Family allocation

| group | n | passes | success | partial | median calls | median tokens | median active s | leader share | protocol errors | failures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| solo-hydrogen-low | 1 | 1 | 100.0% | 100.0% | 36 | 685124 | 472 | 0.0% | 0 | {} |
| solo-haiku-low | 3 | 3 | 100.0% | 100.0% | 37 | 646957 | 423 | 0.0% | 3 | {} |
| solo-opus-low | 3 | 3 | 100.0% | 100.0% | 37 | 609872 | 338 | 0.0% | 2 | {} |

### Family access

| group | n | passes | success | partial | median calls | median tokens | median active s | leader share | protocol errors | failures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| solo-hydrogen-low | 1 | 0 | 0.0% | 33.3% | 8 | 97649 | 190 | 0.0% | 0 | {'transport error': 1} |
| solo-haiku-low | 3 | 3 | 100.0% | 100.0% | 36 | 628054 | 581 | 0.0% | 2 | {} |
| solo-opus-low | 3 | 3 | 100.0% | 100.0% | 32 | 463053 | 302 | 0.0% | 0 | {} |

### Family rota

| group | n | passes | success | partial | median calls | median tokens | median active s | leader share | protocol errors | failures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| solo-hydrogen-low | 1 | 0 | 0.0% | 92.9% | 21 | 384121 | 324 | 0.0% | 0 | {'wrong answer or not saved': 1} |
| solo-haiku-low | 3 | 3 | 100.0% | 100.0% | 25 | 674507 | 790 | 0.0% | 0 | {} |
| solo-opus-low | 3 | 3 | 100.0% | 100.0% | 21 | 359230 | 338 | 0.0% | 0 | {} |

### Family claims

| group | n | passes | success | partial | median calls | median tokens | median active s | leader share | protocol errors | failures |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| solo-hydrogen-low | 1 | 1 | 100.0% | 100.0% | 44 | 1065021 | 580 | 0.0% | 0 | {} |
| solo-haiku-low | 3 | 3 | 100.0% | 100.0% | 52 | 1430197 | 660 | 0.0% | 1 | {} |
| solo-opus-low | 3 | 3 | 100.0% | 100.0% | 45 | 1030704 | 413 | 0.0% | 2 | {} |

### Band rule inputs (s of 6 fast solos, o of 3 Opus solos)

| family | s | fast valid | o | Opus valid |
| --- | ---: | ---: | ---: | ---: |
| expenses | 5 | 5 | 3 | 3 |
| allocation | 4 | 4 | 3 | 3 |
| access | 3 | 4 | 3 | 3 |
| rota | 3 | 4 | 3 | 3 |
| claims | 4 | 4 | 3 | 3 |

Budget (conservative charge over all runs of this stage):

- claude: 1079 requests, 22,073,096 tokens charged (22,073,096 known; 0 usage-limit calls, 0 unknown)
- google: 178 requests, 4,471,151 tokens charged (3,488,111 known; 0 usage-limit calls, 1 unknown)
