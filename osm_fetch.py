#!/usr/bin/env python3
"""Download one road map per benchmark city from OpenStreetMap and clean it up.

    python3 osm_fetch.py            # every city not yet downloaded
    python3 osm_fetch.py Chandigarh # one city
    python3 osm_fetch.py --mirror https://overpass.kumi.systems/api --reverse   # 2nd process, other end of list

Per city: a square around the centre (half side `half_km`), drivable roads only (no service lanes, footpaths
or tracks). Cleanup:
- nearby nodes are merged into one junction (`consolidate_intersections`). A divided road is drawn as two
  one-way lines, so one real junction can appear as several nodes. Merge radius: 20 m (nodes up to ~40 m apart)
  around junctions on one-way main/secondary/tertiary roads, 8 m elsewhere, so tightly spaced junctions in old
  cities stay separate;
- the graph is made undirected (one edge per road, not one per direction).
Bend points are removed later, by fingerprint.canonical_osm.

Output: benchmark/osm/<city>.graphml (projected to metres). The city list and split live in benchmark/cities.json.
"""

import json
import sys
import time
from pathlib import Path

import osmnx as ox

ROOT = Path(__file__).parent / "benchmark"
CITIES_FILE = ROOT / "cities.json"
OUT = ROOT / "osm"

# Proposed list from docs/map_benchmark_plan.md (not yet confirmed). Each city is wholly train or wholly test.
CITIES = [
    # name,              lat,      lon,      half_km, type,           split
    ("Chandigarh",       30.7380,  76.7800,  2.5, "planned_grid",    "train"),
    ("Navi Mumbai",      19.0500,  73.0150,  2.5, "planned_grid",    "test"),
    ("Varanasi",         25.3120,  83.0050,  1.5, "organic_core",    "train"),
    ("Old Delhi",        28.6560,  77.2300,  1.5, "organic_core",    "train"),
    ("Lucknow old city", 26.8600,  80.9200,  1.5, "organic_core",    "test"),
    ("Delhi",            28.5650,  77.2300,  3.0, "mixed_metro",     "train"),
    ("Mumbai",           19.0400,  72.8550,  3.0, "mixed_metro",     "train"),
    ("Bengaluru",        12.9716,  77.5946,  3.0, "mixed_metro",     "train"),
    ("Chennai",          13.0450,  80.2350,  3.0, "mixed_metro",     "train"),
    ("Hyderabad",        17.4000,  78.4800,  3.0, "mixed_metro",     "test"),
    ("Kolkata",          22.5600,  88.3550,  3.0, "mixed_metro",     "test"),
    ("Indore",           22.7196,  75.8577,  2.0, "town",            "train"),
    ("Coimbatore",       11.0168,  76.9558,  2.0, "town",            "train"),
    ("Guwahati",         26.1600,  91.7700,  2.0, "town",            "train"),
    ("Mysuru",           12.3050,  76.6500,  2.0, "town",            "test"),
    ("Bhopal",           23.2450,  77.4100,  2.0, "town",            "test"),
    # Added 2026-12-19 to widen the training range (all train; the test cities above are unchanged).
    ("Jaipur",           26.9200,  75.8100,  2.0, "planned_grid",    "train"),
    ("Gandhinagar",      23.2200,  72.6500,  2.0, "planned_grid",    "train"),
    ("Bhubaneswar",      20.2900,  85.8300,  2.0, "planned_grid",    "train"),
    ("Amritsar",         31.6200,  74.8765,  1.5, "organic_core",    "train"),
    ("Ahmedabad old city", 23.0250, 72.5900, 1.5, "organic_core",    "train"),
    ("Pune",             18.5204,  73.8567,  3.0, "mixed_metro",     "train"),
    ("Surat",            21.1900,  72.8300,  3.0, "mixed_metro",     "train"),
    ("Ludhiana",         30.9010,  75.8573,  2.0, "town",            "train"),
    ("Patna",            25.6000,  85.1300,  2.0, "town",            "train"),
    ("Nagpur",           21.1458,  79.0882,  2.0, "town",            "train"),
    ("Kochi",             9.9700,  76.2900,  2.0, "town",            "train"),
    ("Dehradun",         30.3165,  78.0322,  2.0, "town",            "train"),
    ("Visakhapatnam",    17.7200,  83.3000,  2.0, "town",            "train"),
]
DIVIDED_CLASSES = {"motorway", "trunk", "primary", "secondary", "tertiary",
                   "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link"}
RADIUS_DIVIDED_M = 20
RADIUS_OTHER_M = 8
ROAD_FILTER = ('["highway"~"motorway|trunk|primary|secondary|tertiary|unclassified|residential|living_street|'
               'motorway_link|trunk_link|primary_link|secondary_link|tertiary_link"]["area"!~"yes"]')


def slug(name):
    return name.lower().replace(" ", "_")


def merge_radius(G):
    """Per-node merge radius: larger where a junction sits on a divided (one-way, major) road."""
    tol = {n: RADIUS_OTHER_M for n in G.nodes}
    for u, v, d in G.edges(data=True):
        hw = d.get("highway")
        hw = set(hw) if isinstance(hw, list) else {hw}
        if d.get("oneway") in (True, "True", "yes") and hw & DIVIDED_CLASSES:
            tol[u] = tol[v] = RADIUS_DIVIDED_M
    return tol


def download(lat, lon, half_km, tries=6, wait_s=30):
    """The public Overpass server refuses requests when busy: retry, doubling the wait each time."""
    for k in range(tries):
        try:
            return ox.graph_from_point((lat, lon), dist=half_km * 1000, dist_type="bbox",
                                       custom_filter=ROAD_FILTER, simplify=True, retain_all=False)
        except Exception as e:      # osmnx raises its own errors for 429/502/504
            if k == tries - 1:
                return None
            print(f"  server busy ({type(e).__name__}); retrying in {wait_s} s", flush=True)
            time.sleep(wait_s)
            wait_s *= 2
    return None


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    ox.settings.use_cache = True
    ox.settings.cache_folder = str(ROOT / "osm_cache")
    ox.settings.requests_timeout = 300
    CITIES_FILE.write_text(json.dumps(
        [dict(name=n, lat=la, lon=lo, half_km=h, type=t, split=s, file=f"osm/{slug(n)}.graphml")
         for n, la, lo, h, t, s in CITIES], indent=1))
    argv = sys.argv[1:]
    if "--mirror" in argv:          # another public Overpass server, to download in parallel
        i = argv.index("--mirror")
        ox.settings.overpass_url = argv[i + 1]
        ox.settings.overpass_rate_limit = False
        del argv[i:i + 2]
    order = CITIES[::-1] if "--reverse" in argv else CITIES
    wanted = {a for a in argv if not a.startswith("--")}
    for name, lat, lon, half_km, _, _ in order:
        path = OUT / f"{slug(name)}.graphml"
        if (wanted and name not in wanted) or (path.exists() and "--force" not in sys.argv):
            continue
        G = download(lat, lon, half_km)
        if G is None:
            print(f"{name}: server still busy after retries, skipped (re-run to try again)", flush=True)
            continue
        G = ox.project_graph(G)
        G = ox.consolidate_intersections(G, tolerance=merge_radius(G), rebuild_graph=True, dead_ends=True)
        G = ox.convert.to_undirected(G)
        ox.save_graphml(G, path)
        print(f"{name}: {G.number_of_nodes()} nodes, {G.number_of_edges()} roads -> {path.name}", flush=True)
        time.sleep(10)              # be gentle with the shared public server


if __name__ == "__main__":
    main()
