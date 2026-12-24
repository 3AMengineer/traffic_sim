# Level 1 benchmark: map realism of citygen learned

Real: 1160 patches from 29 cities (920 train-city, 240 test-city). Generated: 395 maps (citygen learned), seeds 1–400.

## Scores

| Comparison | Coverage (recall) | Realism (precision) | Outlier rate (Mahalanobis) | Sample size |
|---|---|---|---|---|
| citygen learned vs all real cities | 63% ± 3% | 72% ± 3% | 1% | 316 |
| citygen learned vs held-out test cities | 52% ± 3% | 69% ± 3% | 1% | 192 |
| Training-city patches vs held-out test cities (approach A preview) | 74% ± 5% | 84% ± 3% | 2% | 192 |

Coverage = share of real maps with a generated map nearby. Realism = share of generated maps near some real map (1 − realism = outlier rate). The last row is a reference: what real maps from other cities score, i.e. roughly the best a generator can hope for.

## Measures, ranked by gap

| Measure | Real p10 / median / p90 | Generated p10 / median / p90 | Gap (KS) |
|---|---|---|---|
| Angles below 45° | 0.01 / 0.03 / 0.06 | 0.00 / 0.02 / 0.04 | 0.33 |
| 5+-way junction share | 0.01 / 0.03 / 0.05 | 0.00 / 0.01 / 0.04 | 0.32 |
| Meshedness (loops) | 0.08 / 0.16 / 0.24 | 0.05 / 0.12 / 0.20 | 0.25 |
| Segment straightness | 0.99 / 1.00 / 1.00 | 1.00 / 1.00 / 1.00 | 0.24 |
| 3-way junction share | 0.66 / 0.76 / 0.84 | 0.70 / 0.79 / 0.89 | 0.22 |
| Median segment length (m) | 51.51 / 65.52 / 90.56 | 45.56 / 60.18 / 83.65 | 0.20 |
| Median detour ratio | 1.30 / 1.39 / 1.66 | 1.30 / 1.38 / 1.49 | 0.16 |
| Segment length spread (std of log) | 0.57 / 0.64 / 0.75 | 0.53 / 0.62 / 0.73 | 0.15 |
| 4-way junction share | 0.13 / 0.21 / 0.31 | 0.11 / 0.19 / 0.28 | 0.15 |
| Median block area (m²) | 4,417 / 7,190 / 15,029 | 3,488 / 6,728 / 15,685 | 0.14 |
| Triangular block share | 0.00 / 0.01 / 0.06 | 0.00 / 0.01 / 0.08 | 0.09 |
| Four-cornered block share | 0.33 / 0.61 / 0.82 | 0.39 / 0.62 / 0.82 | 0.07 |
| Angles within 90 ± 15° | 0.41 / 0.52 / 0.62 | 0.38 / 0.51 / 0.62 | 0.07 |
| Junctions per km² | 43.01 / 111 / 198 | 54.81 / 109 / 209 | 0.06 |
| Dead-end share | 0.11 / 0.20 / 0.32 | 0.09 / 0.21 / 0.32 | 0.06 |

Gap = Kolmogorov–Smirnov statistic: 0 = same distribution, 1 = no overlap at all.

![measures](measures.png)

![map space](map_space.png)
