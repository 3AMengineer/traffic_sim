# Level 1 benchmark: map realism of the current generator

Real: 320 patches from 8 cities (240 train-city, 80 test-city). Generated: 500 maps from `scenario_gen.build_graph`, seeds 1–500.

## Scores

| Comparison | Coverage (recall) | Realism (precision) | Outlier rate (Mahalanobis) | Sample size |
|---|---|---|---|---|
| Current generator vs all real cities | 0% ± 0% | 0% ± 0% | 100% | 256 |
| Current generator vs held-out test cities | 0% ± 0% | 0% ± 0% | 100% | 64 |
| Training-city patches vs held-out test cities (approach A preview) | 74% ± 8% | 78% ± 8% | 17% | 64 |

Coverage = share of real maps with a generated map nearby. Realism = share of generated maps near some real map (1 − realism = outlier rate). The last row is a reference: what real maps from other cities score, i.e. roughly the best a generator can hope for.

## Measures, ranked by gap

| Measure | Real p10 / median / p90 | Generated p10 / median / p90 | Gap (KS) |
|---|---|---|---|
| Dead-end share | 0.13 / 0.20 / 0.30 | 0.00 / 0.00 / 0.00 | 1.00 |
| Median segment length (m) | 52.06 / 63.96 / 94.75 | 157 / 198 / 231 | 1.00 |
| Segment length spread (std of log) | 0.58 / 0.67 / 0.79 | 0.20 / 0.29 / 0.37 | 1.00 |
| Triangular block share | 0.00 / 0.00 / 0.05 | 0.36 / 0.50 / 0.63 | 0.99 |
| Angles within 90 ± 15° | 0.38 / 0.49 / 0.61 | 0.18 / 0.24 / 0.30 | 0.95 |
| Meshedness (loops) | 0.08 / 0.15 / 0.21 | 0.25 / 0.30 / 0.36 | 0.91 |
| Segment straightness | 0.98 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.90 |
| Median block area (m²) | 4,565 / 7,018 / 17,041 | 16,058 / 27,339 / 48,558 | 0.81 |
| Junctions per km² | 31.44 / 101 / 185 | 19.30 / 26.65 / 38.48 | 0.78 |
| 4-way junction share | 0.12 / 0.19 / 0.28 | 0.25 / 0.39 / 0.55 | 0.74 |
| 3-way junction share | 0.68 / 0.78 / 0.86 | 0.43 / 0.58 / 0.73 | 0.71 |
| Four-cornered block share | 0.28 / 0.50 / 0.80 | 0.12 / 0.25 / 0.39 | 0.64 |
| Median detour ratio | 1.32 / 1.44 / 1.76 | 1.20 / 1.31 / 1.49 | 0.48 |
| 5+-way junction share | 0.00 / 0.03 / 0.06 | 0.00 / 0.01 / 0.06 | 0.39 |
| Angles below 45° | 0.01 / 0.03 / 0.07 | 0.01 / 0.04 / 0.07 | 0.11 |

Gap = Kolmogorov–Smirnov statistic: 0 = same distribution, 1 = no overlap at all.

![measures](measures.png)

![map space](map_space.png)
