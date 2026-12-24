# Level 1 benchmark: map realism of citygen v3

Real: 640 patches from 16 cities (400 train-city, 240 test-city). Generated: 400 maps (citygen v3), seeds 1–400.

## Scores

| Comparison | Coverage (recall) | Realism (precision) | Outlier rate (Mahalanobis) | Sample size |
|---|---|---|---|---|
| citygen v3 vs all real cities | 13% ± 3% | 23% ± 5% | 5% | 320 |
| citygen v3 vs held-out test cities | 16% ± 4% | 24% ± 5% | 17% | 192 |
| Training-city patches vs held-out test cities (approach A preview) | 76% ± 4% | 80% ± 3% | 2% | 192 |

Coverage = share of real maps with a generated map nearby. Realism = share of generated maps near some real map (1 − realism = outlier rate). The last row is a reference: what real maps from other cities score, i.e. roughly the best a generator can hope for.

## Measures, ranked by gap

| Measure | Real p10 / median / p90 | Generated p10 / median / p90 | Gap (KS) |
|---|---|---|---|
| Median detour ratio | 1.30 / 1.40 / 1.69 | 1.22 / 1.26 / 1.32 | 0.75 |
| Junctions per km² | 35.85 / 100 / 195 | 134 / 259 / 513 | 0.61 |
| Median segment length (m) | 51.51 / 65.49 / 92.85 | 39.37 / 50.09 / 68.68 | 0.47 |
| Dead-end share | 0.10 / 0.21 / 0.33 | 0.03 / 0.11 / 0.22 | 0.46 |
| 5+-way junction share | 0.01 / 0.03 / 0.05 | 0.00 / 0.01 / 0.03 | 0.46 |
| Triangular block share | 0.00 / 0.00 / 0.06 | 0.00 / 0.03 / 0.09 | 0.44 |
| Segment straightness | 0.99 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.39 |
| Four-cornered block share | 0.33 / 0.57 / 0.81 | 0.51 / 0.75 / 0.92 | 0.36 |
| Meshedness (loops) | 0.07 / 0.15 / 0.25 | 0.14 / 0.20 / 0.24 | 0.35 |
| Segment length spread (std of log) | 0.58 / 0.66 / 0.77 | 0.50 / 0.59 / 0.68 | 0.34 |
| Angles below 45° | 0.01 / 0.03 / 0.06 | 0.01 / 0.02 / 0.04 | 0.30 |
| Median block area (m²) | 4,269 / 7,106 / 16,664 | 2,923 / 5,343 / 10,957 | 0.28 |
| 3-way junction share | 0.66 / 0.77 / 0.86 | 0.70 / 0.81 / 0.89 | 0.28 |
| Angles within 90 ± 15° | 0.41 / 0.51 / 0.62 | 0.32 / 0.46 / 0.65 | 0.27 |
| 4-way junction share | 0.12 / 0.20 / 0.30 | 0.10 / 0.18 / 0.27 | 0.19 |

Gap = Kolmogorov–Smirnov statistic: 0 = same distribution, 1 = no overlap at all.

![measures](measures.png)

![map space](map_space.png)
