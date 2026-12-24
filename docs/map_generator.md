# The map generator: from random graphs to city-like maps

Status as of 2026-12-19. This explains what was built, why, and how it was checked.

## 1. The problem

`scenario_gen.py` builds each road network like this:
1. Scatter random points at least 120–200 m apart.
2. Join neighbours by Delaunay triangulation.
3. Delete some roads at random.

The maps looked unlike real cities, so before fixing anything we needed a way to **measure** realism.

## 2. Measuring a map: the fingerprint (`fingerprint.py`)

Every map, real or generated, becomes 15 numbers:

| Group | Measures |
|---|---|
| Junctions | junctions per km²; share of dead ends; share of 3-way, 4-way, 5+-way junctions |
| Road segments (junction to junction) | median length; spread of lengths (std of log length); straightness |
| Angles | share of angles between neighbouring roads within 90 ± 15°; share below 45° |
| Blocks (areas enclosed by roads) | median area; share with 3 corners (triangles); share with 4 corners |
| Whole network | meshedness = (E − V + 1)/(2V − 5): 0 = tree-like, 1 = all triangles; median detour = route length ÷ straight-line distance |

Same rules for both kinds of map:
- **Bend points are removed** (`contract`), so a segment always runs junction to junction.
- **Arms are counted on the full map.** A road leaving the measured square still counts as an arm, so cutting
  a patch never creates fake dead ends.
- **Two arms leaving a junction within 20° are one road.** That's the two carriageways of a divided road.
- **Thin strips under 20 m wide are not blocks.** That's the median between two carriageways.

The last two rules exist because OpenStreetMap draws a divided road as two one-way lines. Without them,
Chandigarh showed 6–9-arm junctions and 14% sharp angles.

## 3. Real reference maps (`osm_fetch.py`, `measure_maps.py real`)

- **Cities:** 29 Indian cities, each wholly training or wholly test, never split by patch:

| | Planned grid | Old core | Metro | Town |
|---|---|---|---|---|
| Training (23) | Chandigarh, Jaipur, Gandhinagar, Bhubaneswar | Varanasi, Old Delhi, Amritsar, Ahmedabad old city | Delhi, Mumbai, Bengaluru, Chennai, Pune, Surat | Indore, Coimbatore, Guwahati, Ludhiana, Patna, Nagpur, Kochi, Dehradun, Visakhapatnam |
| Test (6) | Navi Mumbai | Lucknow old city | Hyderabad, Kolkata | Mysuru, Bhopal |

- **Download:** one square per city (3–6 km across), drivable roads only (no service lanes or footpaths).
- **Cleanup:** junctions closer than about 40 m merged on divided main roads, about 16 m elsewhere.
- **Patches:** 40 random squares per city, 0.8–1.5 km across (the generator's size range), at least 300 m
  inside the download so arm counts are complete.

## 4. Scoring a generator (`measure_maps.py score`)

1. Each measure is standardized by the real maps' mean and spread, so 1 unit = 1 standard deviation among
   real cities. Each map is then a point in 15-D space.
2. Each real map gets a **neighbourhood**: a ball reaching its 5th-nearest real map. It's small in crowded
   regions (common layouts) and large in sparse ones (rare layouts).
3. **Coverage (recall):** share of real maps with a generated map inside their neighbourhood. This is the key
   number for domain randomization: a real layout never generated is never trained on.
4. **Realism (precision):** share of generated maps inside some real map's neighbourhood. 1 − realism = the
   outlier rate.
5. Both sets are subsampled to equal size (80% of the smaller set) 20 times, because ball sizes depend on
   sample size; ± is the spread over those repeats.
6. **Per-measure gap:** Kolmogorov–Smirnov statistic. 0 = same distribution, 1 = no overlap.
7. **Reference row:** real patches from training cities scored against test cities. That's what real data
   from *other* cities achieves, i.e. roughly the ceiling.

Method: k-nearest-neighbour precision/recall (Kynkäänniemi et al. 2019); coverage variant (Naeem et al. 2020).

## 5. Result for the old generator: 0% coverage, and more maps don't help

| Measure | Real median | Delaunay median |
|---|---|---|
| Dead-end share | 20% | 0% |
| Segment length | 65 m | 198 m |
| Triangular blocks | 0% | 50% |
| Angles near 90° | 49% | 24% |
| Meshedness | 0.15 | 0.30 |

5,000 maps instead of 500: coverage stayed 0%, and the distance to real maps went from 4.4 to only 4.3
neighbourhoods.

**Why:** Monte Carlo reduces random error, not bias. The recipe *cannot* make real layouts:
- points 120 m+ apart → no short segments;
- triangulation → triangles;
- the deletion rule → never a dead end.

## 6. Analysis of real maps (what the new generator must do)

Real Indian patches (5–95% range):

| Measure | Range |
|---|---|
| Junctions per km² | 30–230 |
| Dead ends | 7–35% |
| 3-way junctions | 61–89% (T-junctions dominate) |
| Segment length | 49–102 m |
| Blocks | 3,800–20,000 m², rarely triangles |

City *types* differ less than districts inside one city. Old cores differ mainly by irregular blocks (36%
four-sided vs 61–71%).

Strongest links between measures:
- more 3-way means fewer 4-way (r = −0.96);
- more dead ends means fewer loops (−0.82);
- denser junctions means shorter segments (−0.72).

## 7. The new generator: `citygen.py` (recursive block splitting)

1. **Start** with a square larger than the map (1.5 × side + 300 m).
2. **Split** each block across its long side, recursively, until it reaches its target size. A cut ends on
   the block's edge, which is an existing road, so every cut makes T-junctions.
3. **Hierarchy:** cuts of blocks larger than 400,000 m² are arterials; larger than 60,000 m² collectors;
   the rest local streets.
4. **Districts:** blocks smaller than `district_area_m2` draw an *organicness* o ∈ [0, 1]:
   - o = 0 (grid): straight cuts at right angles, often a crossing pair (a 4-way junction), sometimes a
     diagonal (a 5-way junction);
   - o = 1 (organic): random angles and offsets, curved or kinked cuts.
5. **Every road wiggles slightly** (amplitude `wiggle_m`, wavelength 80–250 m).
6. **Dead-end lanes:** 0–3 per final block, from the middle of an edge, 35–70% of the way in.
7. **Junctions** closer than `snap_m` are merged, as in the real-map cleanup.
8. **Empty land** (parks, campuses, water): `void_fraction` of the map loses its non-arterial roads, and
   roads end at its edge.
9. **Barriers** (rail lines, rivers): strips across the map that remove crossing roads except arterials and
   a few bridges. This is the main source of long detours.
10. **Deleted roads:** some local roads removed (keeping the network connected), which merges blocks into
    irregular shapes.
11. **Rotate** the whole network, then cut out the map square. Roads crossing its edge are the entries and
    exits, exactly as in a real patch.

Hand-tuned versions:

| Version | Change | Coverage | Realism |
|---|---|---|---|
| v1 | block splitting | 0% | 11–20% |
| v2 | empty areas, kinks, diagonals | 2–3% | 24–30% |
| v3 | wiggle, more crossings | 13–16% | 23–24% |
| v4 | larger blocks, void share, more lanes | 4–7% | 31–37% |

Lesson: fixing one measure by hand pushed others out. Coverage needs all 15 measures right *together*.

## 8. Learning the settings from real maps (`learn_params.py`): ABC

Approximate Bayesian Computation, rejection step:
1. **Prior:** every setting gets a wide range (`citygen.PRIOR`, 17 settings), and 3,000 maps are generated
   with random settings.
2. **Accept:** for each **training-city** map, find the 3 generated maps with the closest fingerprints and
   keep their settings. A setting that fits many real maps is kept many times.
3. **Posterior:** the kept settings. `sample_city_params` picks one and moves each value by a small random
   step (bandwidth = half the spread of kept values), so new maps are similar but not copies.
4. **Test:** score on the **test cities only**. They were never used, so the score is honest.

Sanity check: rotation stayed uniform 0–180°. Orientation says nothing about realism, and the learning
correctly found no preference.

First result (10 training cities, before the class fix): coverage 47%, realism 50%, outliers 3%.

**Final run (23 training cities, class fix):**
- **Prior:** 3,000 maps generated, 2,879 measurable.
- **Accepted:** 920 training-city maps × 3 nearest = 2,760 accepted settings, from 615 distinct maps (about 21%
  of the prior run).
- **Result on test cities:** coverage 52%, realism 69%, outliers 1%; 83% of maps pass conditions A1 + A2.

Why "k nearest per real map" and not "all maps within a distance":
- **Every real map gets its own matches,** so the learned mixture follows how common each real layout is. A
  single global threshold would keep mostly the easiest, most common layouts and drop rare ones, which is bad
  for coverage.
- **Whole setting vectors are resampled, not each setting separately,** so combinations that work together
  stay together. For example, dense blocks plus many dead-end lanes.

**Bug found 2026-12-19:** road class was looked up by bounding box, so most local lanes were labelled arterial
and survived void/barrier/deletion removal. After the fix, the old learned settings make maps that are too
sparse, so the settings are being re-learned.

## 9. Conditions for a generated map (`map_conditions.py`)

**Realism (learned from training cities):**
- **A1:** each measure within the training-city min–max, widened by a margin.
- **A2:** the whole fingerprint within s × some real map's neighbourhood ("looks like some real place").
- **Outlier budget:** up to 5% of maps that pass A1 but fail A2 may be kept on purpose, for robustness.

**Calibration:** leave-one-city-out on training cities, so that 95% of an unseen city's maps pass. Result:
margin 5%, s = 1.12.

Before calibration, plain 1–99% ranges rejected 54% of *real* test-city maps. A condition that rejects real
cities is wrong.

**Check on test cities: 84% of real test-city maps pass.** Slightly strict, mainly on junction density; the
13 added training cities should widen the range.

**Simulation validity (for SUMO):**

| Check | Condition |
|---|---|
| B1 | connected (≥ 95% of junctions in one network) |
| B2 | no segment under 10 m |
| B3 | no two arms under 20° apart |
| B4 | no junction over 6 arms |
| B5 | at least 15 junctions and 4 edge entries |

## 10. Known limitations

- **Divided roads** are still two lines in the real maps, so segments along them are counted twice.
- **OpenStreetMap gaps:** some old-city lanes are missing or tagged as service roads.
- **Not yet connected:** citygen is not yet used by `scenario_gen.py`, so SUMO scenarios still use Delaunay
  networks.
- **Level 1 only:** the fingerprint measures shape. Whether traffic behaves alike on generated and real maps
  (capacity, delay, lock-ups) is Level 2, not yet run.
