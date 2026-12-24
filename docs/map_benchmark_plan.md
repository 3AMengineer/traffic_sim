# Realistic maps for domain randomization: benchmark plan

Status: concluded as a plan on 2026-12-18. Nothing here is built yet.

## Problem
The current generator (Poisson-disk points, Delaunay triangulation, then random thinning) produces maps that
real cities rarely have:
- too many triangular blocks
- long zig-zag chains of bends
- no road hierarchy (every road is the same 20 m width)
- the wrong junction mix: too few T-junctions and dead ends, and angles not clustered near 90 degrees

Goal: realistic maps with only a few, controlled outliers.

## The deciding question
A generator is best for domain randomization if **a controller trained only on its maps performs best on
real cities it has never seen**. This test is called TSTR (train on synthetic, test on real). All cheaper
measures are proxies for it.

## Benchmark levels (cheapest first)

### Level 1: map structure (minutes, no simulation)
Each map gets a fingerprint:
- junction type shares (dead end / 3-way / 4-way / 5+)
- segment length distribution
- junctions per km²
- junction angle distribution
- block shape and size
- detour ratio (route length ÷ straight-line distance)
- meshedness (how many loops)
- road class shares

Generated maps are compared with real maps using these metrics:

| Metric | Meaning | Use |
|---|---|---|
| Precision | Share of generated maps close to some real map | 1 − precision = outlier rate |
| **Recall** | Share of real maps close to some generated map | **Main Level 1 metric**: a real map type that is never generated is never learned |
| Distribution distance | Overall gap between generated and real fingerprints | One summary number |
| Novelty | Distance to the nearest map in the generator's own source set | Catches generators that only copy |

Precision and recall use k-nearest neighbours in normalized fingerprint space.
Each map's outlier score is its Mahalanobis distance from the real distribution.

### Level 2: traffic behaviour (hours, SUMO)
Generated and real maps run through the same SUMO setup at the same demand ratios x. Compare:
- capacity per km of road
- the delay vs x curve
- spillback frequency
- junction lock-up rate
- detour lengths

### Level 3: transfer (days; the deciding test)
For each generator:
- **Training:** train with the same number of maps and the same compute.
- **Testing:** test on held-out real cities.

Report:
- delay reduction against fixed-time signals and against Max-Pressure
- the generalization gap (performance on training maps minus performance on test maps)
- the spread across training seeds

Until RL exists, use a cheap stand-in:
- tune Max-Pressure's minimum green on each generator's maps and test it on real maps, or
- train a congestion predictor on each generator's maps and test it on real maps.

## Decision rule
1. Pick the generator with the best Level 3 result on the held-out cities.
2. If two are within noise, prefer the one with the higher Level 1 recall, then the cheaper one.
3. Outlier budget: at most about 5% of training maps outside the real range. A few outliers are kept for
   robustness.

## Candidate generators

| Approach | Expected strength | Expected weakness |
|---|---|---|
| A. Real OSM patches | Highest precision | Recall limited to source cities; no novelty |
| B. Synthetic + fingerprint filter | High precision, high novelty | Cannot create map types the generator never makes |
| C. Synthetic tuned to real statistics | Good balance | Matching averages can miss rare map types |
| D. Learned generator | Potentially best overall | Research-level cost; outliers hard to control |

The table's strengths and weaknesses are predictions; the benchmark tests them. Build order:
1. A and B (cheap)
2. C
3. D only if A–C fall short

## City plan (proposal; confirm before any comparison is run)
- The split is **by city**, never by patch.
- The list is fixed before generators are compared.

| City type | Training cities | Held-out test cities |
|---|---|---|
| Planned grid | Chandigarh | Navi Mumbai |
| Old organic core | Varanasi, Old Delhi | Lucknow (old city) |
| Mixed metro | Delhi, Mumbai, Bengaluru, Chennai | Hyderabad, Kolkata |
| Smaller towns | Indore, Coimbatore, Guwahati | Mysuru, Bhopal |
| Outside India | dropped 2026-12-19: not needed for Indian traffic | — |

Patch size is decided by the benchmark: compare 1, 2 and 3 km patches and keep the size that transfers best.

## Next steps
1. Build the fingerprint tool and download the OSM patches for the city list above.
2. Run Level 1 on the current generator (the baseline) and on A and B.
3. Run Level 2 on the approaches that pass Level 1.
4. Run the Level 3 stand-in (Max-Pressure tuning) until an RL controller exists.
