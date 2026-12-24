# Level 1 benchmark: map realism of citygen v4

Real: 640 patches from 16 cities (400 train-city, 240 test-city). Generated: 400 maps (citygen v4), seeds 1–400.

## Scores

| Comparison | Coverage (recall) | Realism (precision) | Outlier rate (Mahalanobis) | Sample size |
|---|---|---|---|---|
| citygen v4 vs all real cities | 4% ± 1% | 31% ± 5% | 4% | 320 |
| citygen v4 vs held-out test cities | 7% ± 4% | 37% ± 5% | 10% | 192 |
| Training-city patches vs held-out test cities (approach A preview) | 76% ± 4% | 80% ± 3% | 2% | 192 |

Coverage = share of real maps with a generated map nearby. Realism = share of generated maps near some real map (1 − realism = outlier rate). The last row is a reference: what real maps from other cities score, i.e. roughly the best a generator can hope for.

## Measures, ranked by gap

| Measure | Real p10 / median / p90 | Generated p10 / median / p90 | Gap (KS) |
|---|---|---|---|
| Median detour ratio | 1.30 / 1.40 / 1.69 | 1.24 / 1.28 / 1.34 | 0.66 |
| 5+-way junction share | 0.01 / 0.03 / 0.05 | 0.00 / 0.01 / 0.02 | 0.59 |
| Junctions per km² | 35.85 / 100 / 195 | 92.83 / 194 / 407 | 0.42 |
| Segment straightness | 0.99 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.41 |
| Angles below 45° | 0.01 / 0.03 / 0.06 | 0.00 / 0.02 / 0.04 | 0.41 |
| Triangular block share | 0.00 / 0.00 / 0.06 | 0.00 / 0.03 / 0.09 | 0.38 |
| Four-cornered block share | 0.33 / 0.57 / 0.81 | 0.52 / 0.78 / 0.94 | 0.37 |
| 3-way junction share | 0.66 / 0.77 / 0.86 | 0.73 / 0.83 / 0.91 | 0.37 |
| Median segment length (m) | 51.51 / 65.49 / 92.85 | 40.94 / 56.31 / 79.43 | 0.32 |
| 4-way junction share | 0.12 / 0.20 / 0.30 | 0.09 / 0.16 / 0.26 | 0.27 |
| Dead-end share | 0.10 / 0.21 / 0.33 | 0.06 / 0.18 / 0.30 | 0.19 |
| Angles within 90 ± 15° | 0.41 / 0.51 / 0.62 | 0.33 / 0.49 / 0.67 | 0.18 |
| Segment length spread (std of log) | 0.58 / 0.66 / 0.77 | 0.54 / 0.63 / 0.72 | 0.18 |
| Meshedness (loops) | 0.07 / 0.15 / 0.25 | 0.10 / 0.15 / 0.21 | 0.12 |
| Median block area (m²) | 4,269 / 7,106 / 16,664 | 3,731 / 7,428 / 17,370 | 0.10 |

Gap = Kolmogorov–Smirnov statistic: 0 = same distribution, 1 = no overlap at all.

![measures](measures.png)

![map space](map_space.png)
