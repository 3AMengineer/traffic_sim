# Level 1 benchmark: map realism of citygen v1

Real: 640 patches from 16 cities (400 train-city, 240 test-city). Generated: 400 maps (citygen v1), seeds 1–400.

## Scores

| Comparison | Coverage (recall) | Realism (precision) | Outlier rate (Mahalanobis) | Sample size |
|---|---|---|---|---|
| citygen v1 vs all real cities | 0% ± 0% | 11% ± 6% | 14% | 320 |
| citygen v1 vs held-out test cities | 0% ± 0% | 20% ± 9% | 7% | 192 |
| Training-city patches vs held-out test cities (approach A preview) | 76% ± 4% | 80% ± 3% | 2% | 192 |

Coverage = share of real maps with a generated map nearby. Realism = share of generated maps near some real map (1 − realism = outlier rate). The last row is a reference: what real maps from other cities score, i.e. roughly the best a generator can hope for.

## Measures, ranked by gap

| Measure | Real p10 / median / p90 | Generated p10 / median / p90 | Gap (KS) |
|---|---|---|---|
| Segment straightness | 0.99 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.90 |
| 5+-way junction share | 0.01 / 0.03 / 0.05 | 0.00 / 0.00 / 0.00 | 0.89 |
| Median detour ratio | 1.30 / 1.40 / 1.69 | 1.23 / 1.27 / 1.31 | 0.78 |
| Four-cornered block share | 0.33 / 0.57 / 0.81 | 0.74 / 0.91 / 0.99 | 0.70 |
| Angles below 45° | 0.01 / 0.03 / 0.06 | 0.00 / 0.01 / 0.02 | 0.67 |
| 3-way junction share | 0.66 / 0.77 / 0.86 | 0.81 / 0.87 / 0.91 | 0.67 |
| Junctions per km² | 35.85 / 100 / 195 | 129 / 176 / 226 | 0.56 |
| 4-way junction share | 0.12 / 0.20 / 0.30 | 0.09 / 0.13 / 0.19 | 0.53 |
| Median block area (m²) | 4,269 / 7,106 / 16,664 | 6,645 / 10,744 / 16,308 | 0.38 |
| Median segment length (m) | 51.51 / 65.49 / 92.85 | 46.96 / 56.03 / 69.93 | 0.36 |
| Triangular block share | 0.00 / 0.00 / 0.06 | 0.00 / 0.04 / 0.13 | 0.32 |
| Segment length spread (std of log) | 0.58 / 0.66 / 0.77 | 0.63 / 0.68 / 0.72 | 0.27 |
| Meshedness (loops) | 0.07 / 0.15 / 0.25 | 0.10 / 0.13 / 0.18 | 0.22 |
| Dead-end share | 0.10 / 0.21 / 0.33 | 0.09 / 0.19 / 0.26 | 0.21 |
| Angles within 90 ± 15° | 0.41 / 0.51 / 0.62 | 0.39 / 0.51 / 0.70 | 0.19 |

Gap = Kolmogorov–Smirnov statistic: 0 = same distribution, 1 = no overlap at all.

![measures](measures.png)

![map space](map_space.png)
