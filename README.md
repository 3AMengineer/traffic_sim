# traffic_sim: Monte Carlo traffic scenarios for domain randomization

Goal: generate many random but **realistic** SUMO traffic scenarios of Indian mixed, lane-less traffic, so a
controller trained on them works on **any real city**. Real data is used wherever it exists. Distributions
are assumed only where data cannot be derived.

Last updated: 2026-12-24.

## Setup

```bash
git clone git@github.com:3AMengineer/traffic_sim.git && cd traffic_sim
pip install --user -r requirements.txt      # Python 3.10; includes SUMO 1.27.1 (sumo, netconvert, sumo-gui)
python3 sumo_check.py citygen --n 12        # quick check: 12 generated maps through SUMO
python3 scenario_gen.py --seed 1 --count 1 --run
```

Included: code, docs, figures, the 29 cleaned city maps (`benchmark/osm/`), all fingerprints, the learned
settings and reports. Not included (regenerable): raw OpenStreetMap downloads, speed-test output, and the
scenarios' simulation outputs (re-run `scenario_gen.py --run`).

## Pipeline

```
road map ─► junction control ─► traffic demand ─► vehicles & drivers ─► SUMO run ─► outputs
(citygen or   (signal / round-   (Poisson arrivals,   (Dirichlet mix,        (sublane,     (summary, trips,
 Delaunay)     about / priority)  gravity-model trips)  lognormal behaviour)   0.5 s step)   collisions)
```

Every random choice comes from one seed and is saved in `params.json`, so any scenario can be rebuilt exactly.

## Scripts

| Script | What it does |
|---|---|
| `scenario_gen.py` | Full scenario generator. **Still uses the old Delaunay road network** (citygen not yet connected) |
| `disturb.py` | "Rogue" drivers via TraCI: random braking, speeding, swerving |
| `validate_capacity.py` | Checks the capacity calibration (does demand ratio x > 1 really overload?) |
| `snapshot.py`, `make_sheet.py` | sumo-gui screenshots of a scenario and a labelled contact sheet |
| **Map realism (benchmark)** | |
| `osm_fetch.py` | Downloads and cleans one OpenStreetMap road map per benchmark city |
| `fingerprint.py` | Turns any road map into 15 numbers (junction types, segment lengths, angles, blocks, loops, detours) |
| `measure_maps.py` | Cuts real patches, fingerprints real and generated maps, scores coverage and realism, draws charts |
| `map_conditions.py` | Conditions a generated map must pass (realism A1/A2, simulation validity B1–B5) |
| **New map generator** | |
| `citygen.py` | City-like road networks by recursive block splitting (replaces Delaunay) |
| `learn_params.py` | Learns citygen's settings from real training-city maps (Approximate Bayesian Computation) |
| `show_maps.py` | Draws real test-city patches next to generated maps, same scale |
| `figure_approaches.py` | Shareable figure: Approach A (real patches) vs Approach C (citygen) → `images/approaches_A_vs_C.png` |
| **Into SUMO** | |
| `sumo_build.py` | One SUMO builder for any road graph (real or citygen): lane-less width, speed and bus/truck access by road class; signals by the classes that meet; U-turns only at dead ends |
| `speed_test.py` | Times lane-less SUMO on a whole real city at several traffic loads |
| `sumo_check.py` | Builds every citygen map / real city in SUMO and runs a 10-min traffic test → `benchmark/sumo_check_*.csv` |

## Common commands

```bash
# Scenarios (old network)
python3 scenario_gen.py --seed 1 --count 5 --run
python3 disturb.py scenarios/scenario_0005 --count 1

# Map benchmark
python3 osm_fetch.py                                   # download cities (slow: public server)
python3 measure_maps.py real                           # fingerprint real patches
python3 map_conditions.py build                        # calibrate realism conditions
python3 measure_maps.py synth --gen citygen --prior --n 3000 --csv benchmark/citygen_prior.csv
python3 learn_params.py benchmark/citygen_prior.csv    # -> benchmark/citygen_posterior.json
python3 measure_maps.py synth --gen citygen --n 400 --csv benchmark/citygen_learned.csv
python3 measure_maps.py score --csv benchmark/citygen_learned.csv --out benchmark/report_citygen --name citygen
python3 map_conditions.py check benchmark/citygen_learned.csv
python3 show_maps.py --out benchmark/report_citygen/maps.png

# SUMO checks
python3 speed_test.py chandigarh --rates 3000 6000 12000 --sim 1800
python3 sumo_check.py citygen --n 400                  # all generated maps through SUMO
python3 sumo_check.py real                             # all real city maps through SUMO
```

Python: run with plain `python3`, not `-I`, because the libraries are in the user site-packages.
SUMO 1.27.1 from pip (`~/.local/bin`).

## Folders

| Folder | Contents |
|---|---|
| `scenarios/` | Generated scenarios (`scenario_NNNN/`: net, routes, config, params.json, outputs) |
| `benchmark/osm/` | Cleaned city road maps (.graphml). `benchmark/cities.json` = city list + train/test split |
| `benchmark/*.csv` | Fingerprints: `real_fingerprints.csv`, generated runs |
| `benchmark/report*/` | Benchmark reports and charts per generator version |
| `docs/` | Notes: `map_generator.md` (in depth), `map_benchmark_plan.md`, `lane_models.md`, `task_map_realism.md`, `rl_plan.md` |

## Status

**Done**
- Scenario generator: random network, signals (random cycle and splits), clockwise roundabouts (left-hand
  traffic), lane-less sublane driving by road width, Poisson arrivals, gravity-model trips, Dirichlet vehicle
  mix, demand set relative to the measured capacity (light / near / overloaded).
- Rogue-driver tool, screenshot tools.
- Map benchmark: fingerprint, 29 Indian cities (23 training, 6 test), 1,160 real patches, coverage/realism scoring.
- Finding: the old Delaunay generator makes **no** realistic maps (coverage 0%, even with 5,000 maps).
- citygen (block splitting) + learned settings + calibrated realism conditions.

**Results so far** (held-out test cities)

| Generator | Coverage | Realism | Pass conditions |
|---|---|---|---|
| Delaunay (old) | 0% | 0% | 0% |
| citygen, hand-tuned | ≤ 16% | ≤ 37% | 59% |
| citygen, learned settings (10 cities, before class fix) | 47% | 50% | 66% |
| **citygen, learned settings (23 cities, class fix)** | **52%** | **69%** | **83%** |
| Real patches from training cities (reference) | 74% | 84% | — |

Latest report: `benchmark/report_citygen/` (report.md, measures.png, map_space.png, maps.png). Outliers 1%;
every measure's gap (KS) ≤ 0.33, against up to 1.00 for Delaunay.

**SUMO check (2026-12-20)** — 10 min of random lane-less traffic at 3 veh/h per junction

| Maps | Built & simulated | Unroutable trips | Stuck vehicles (median / worst) | Maps with a collision | Run time |
|---|---|---|---|---|---|
| citygen, 400 learned maps (25–899 junctions, median 200) | 400 / 400 | 0% | 0% / 3.9% | 3 (1 each) | ≤ 10 s |
| Real cities, 29 downloaded areas (3–6 km, 618–7,551 junctions) | 29 / 29 | 0% | 0.4% / 2.3% | 14 (1–9 each) | 4–139 s |

- Bug found and fixed: `--no-turnarounds` overrode the dead-end exception, so dead-end lanes trapped
  vehicles (a third of trips unroutable). Now U-turns only at dead ends. `scenario_gen.py` has the same
  flags but no internal dead ends, so it is unaffected.
- citygen maps passing realism A1+A2 **and** validity B1–B5: 271 / 400 (68%). B1 failures (49) are mild:
  median 91% of the road length is in the main piece; SUMO drops the detached fragments.
- Speed (Chandigarh, 2,251 junctions, lane-less): 181× real time at 300 vehicles on the road, 25× at 1,700.
  Cost scales with vehicles on the road (≈ 50,000 vehicle-seconds per second per core); lane-less ≈ 2.4×
  the cost of normal lanes. At 12,000 veh/h of random trips, 299 vehicles got stuck (junction lock-ups).
- Real "cities" are the downloaded 3–6 km areas around each centre, not full city limits.

**Running / next**
1. Mysuru gap: user decided (2026-12-19) not to add more cities. Accepted as a known coverage gap.
2. A second learning round (use the learned settings as the new starting point).
3. Connect `sumo_build.py` to the demand side (replaces the Delaunay part of `scenario_gen.py`).
   Proposed demand (not yet approved): activity-based — population grid + OSM activities for real cities,
   a place model (road features → population/activities) learned from real cities for citygen.
4. Level 2 benchmark: compare traffic behaviour (capacity, delay, lock-ups) on generated vs real maps.

**RL (proposal, not started)** — city-wide signal control with one shared graph-neural-network policy;
baselines (fixed-time, actuated, max-pressure) first, then domain-randomized training, test on held-out
cities. Full plan: `docs/rl_plan.md`.

**Open decisions (user)**
- Junction lock-ups at unsignalised junctions: (A) driver impatience, or (B) keep jams and label them.
- Visual check that roundabouts run clockwise.
- Lane-model randomization (plan in `docs/lane_models.md`).

## Known limitations
- OpenStreetMap: divided roads are two lines (segments along them counted twice); some old-city lanes are
  missing or tagged as service roads (excluded).
- Realism conditions (23 training cities) pass 81% of real test-city maps (target 95%): Bhopal 100%,
  Lucknow 100%, Hyderabad 92%, Kolkata 90%, Navi Mumbai 75%, **Mysuru 30%**. Mysuru is a tightly meshed grid
  (loops 0.31, dead ends 6%, 4-way 36%), a layout no training city has. Decision 2026-12-19: no more
  cities are added; this stays a known gap.
- Signal locations are not in the map data and stay randomized.
- `sumo_build.py` makes every road two-way: real divided roads (two one-way lines in OSM) are not yet one-way.
- Lane-less SUMO gives occasional collisions on real cities (1–9 in a 10-min run); not yet investigated.
- OpenStreetMap data is ODbL-licensed: attribution needed if a dataset built from it is published.

## Data attribution
Road maps in `benchmark/osm/` and everything derived from them: © OpenStreetMap contributors, available
under the Open Database License (ODbL), https://www.openstreetmap.org/copyright.
