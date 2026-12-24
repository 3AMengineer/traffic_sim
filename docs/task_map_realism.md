# Task: measure how realistic our generated road maps are

## Context
We generate random traffic scenarios in SUMO with mixed, lane-less Indian traffic: two-wheelers, cars,
autos, buses and trucks. The scenarios will train a traffic-signal controller that must work on **any real
city**, not just the maps it trained on (this is called domain randomization). The controller can only
transfer to real cities if the training maps look like real cities.

## Problem
The current map generator places random points, joins them by Delaunay triangulation and then deletes
random roads. Its maps often look unlike real cities:
- too many triangular blocks (real blocks are mostly four-sided)
- long zig-zag roads
- every road the same width, with no main roads or side streets
- too few T-junctions and dead ends, and junction angles that don't cluster near 90°

We want maps that look like real Indian cities, with **at most about 5% unrealistic outliers**, while still
covering the full variety of real cities. Before choosing how to fix the generator, we need to **measure**
realism. That measurement is this task.

## Your task
1. **Fingerprint tool (`fingerprint.py`).** Input: a road graph (networkx, junctions with x/y in metres).
   Output: about 15 numbers:
   - share of dead ends, 3-way, 4-way and 5+-way junctions
   - road segment length: median and spread
   - junctions per km²
   - junction angle distribution: share near 90°
   - block shape and size: share of triangular blocks, median block area
   - detour ratio: route length ÷ straight-line distance
   - meshedness: how many loops
   - road class shares (main / secondary / local; real maps only)

   Generated and real maps must go through **the same code**.
2. **Real reference maps.** Use `osmnx` to download random 1–3 km pieces of OpenStreetMap, about 30–50
   per city, for the cities in `docs/map_benchmark_plan.md`. Save them locally.
   - **Important:** clean them up first.
     - Merge nodes within about 15 m (`osmnx.consolidate_intersections`). A divided road is drawn as two
       lines, so one junction can appear as several nodes.
     - Merge chains of road pieces into single segments (`osmnx.simplify_graph`).
   - Without the cleanup, real maps look as if they have far more junctions than they do.
3. **Score the current generator.**
   - Generate about 500 maps: `build_graph(rng, p)` in `scenario_gen.py` returns `(G, pos)`, with
     parameters from `sample_params(rng)`.
   - Compare them with the real pieces:
     - **Coverage (recall):** the share of real maps that have a similar generated map. This is the most
       important number.
     - **Outlier rate (1 − precision):** the share of generated maps unlike any real map.
     - "Similar" means nearest neighbours in normalized fingerprint space.
   - Plot each measure for generated vs real maps, overlaid.

## Deliverables
- `fingerprint.py`
- the saved OpenStreetMap pieces, with a list of where each one came from
- a short report giving coverage, outlier rate, overlay plots, and the **3 measures where generated maps
  differ most from real ones**

## Out of scope (later tasks)
- building a new or fixed generator
- SUMO traffic runs on the real maps
- training any controller

## References
- `docs/map_benchmark_plan.md`: full benchmark plan and the proposed city list. Keep each city wholly in
  training or wholly in test, never split by patch.
- `scenario_gen.py`: the current generator.
- Libraries are already installed: osmnx 2.0.7, networkx, scipy, matplotlib, geopandas.
