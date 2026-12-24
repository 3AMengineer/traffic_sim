# Level 1 benchmark: map realism of citygen learned (10 train cities)

Real: 640 patches from 16 cities (400 train-city, 240 test-city). Generated: 398 maps (citygen learned (10 train cities)), seeds 1–400.

## Scores

| Comparison | Coverage (recall) | Realism (precision) | Outlier rate (Mahalanobis) | Sample size |
|---|---|---|---|---|
| citygen learned (10 train cities) vs all real cities | 45% ± 2% | 50% ± 3% | 3% | 318 |
| citygen learned (10 train cities) vs held-out test cities | 47% ± 4% | 50% ± 3% | 3% | 192 |
| Training-city patches vs held-out test cities (approach A preview) | 76% ± 4% | 80% ± 3% | 2% | 192 |

Coverage = share of real maps with a generated map nearby. Realism = share of generated maps near some real map (1 − realism = outlier rate). The last row is a reference: what real maps from other cities score, i.e. roughly the best a generator can hope for.

## Measures, ranked by gap

| Measure | Real p10 / median / p90 | Generated p10 / median / p90 | Gap (KS) |
|---|---|---|---|
| Median detour ratio | 1.30 / 1.40 / 1.69 | 1.24 / 1.29 / 1.38 | 0.54 |
| Segment straightness | 0.99 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.36 |
| 5+-way junction share | 0.01 / 0.03 / 0.05 | 0.00 / 0.01 / 0.04 | 0.35 |
| Angles below 45° | 0.01 / 0.03 / 0.06 | 0.00 / 0.02 / 0.04 | 0.35 |
| Segment length spread (std of log) | 0.58 / 0.66 / 0.77 | 0.49 / 0.60 / 0.71 | 0.31 |
| Junctions per km² | 35.85 / 100 / 195 | 60.98 / 150 / 317 | 0.28 |
| Triangular block share | 0.00 / 0.00 / 0.06 | 0.00 / 0.02 / 0.08 | 0.25 |
| Four-cornered block share | 0.33 / 0.57 / 0.81 | 0.42 / 0.69 / 0.90 | 0.21 |
| Median segment length (m) | 51.51 / 65.49 / 92.85 | 45.00 / 59.64 / 87.06 | 0.20 |
| Dead-end share | 0.10 / 0.21 / 0.33 | 0.06 / 0.18 / 0.29 | 0.16 |
| 3-way junction share | 0.66 / 0.77 / 0.86 | 0.65 / 0.79 / 0.89 | 0.15 |
| Angles within 90 ± 15° | 0.41 / 0.51 / 0.62 | 0.37 / 0.51 / 0.65 | 0.10 |
| 4-way junction share | 0.12 / 0.20 / 0.30 | 0.10 / 0.20 / 0.32 | 0.09 |
| Median block area (m²) | 4,269 / 7,106 / 16,664 | 3,527 / 7,962 / 19,307 | 0.09 |
| Meshedness (loops) | 0.07 / 0.15 / 0.25 | 0.08 / 0.15 / 0.24 | 0.08 |

Gap = Kolmogorov–Smirnov statistic: 0 = same distribution, 1 = no overlap at all.

![measures](measures.png)

![map space](map_space.png)
