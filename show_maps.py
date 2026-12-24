#!/usr/bin/env python3
"""Contact sheet: real test-city patches (top row) and maps from citygen's learned settings, same scale.

    python3 show_maps.py --seeds 1 2 3 4 5 6 7 8 --out benchmark/report_citygen_learned_pre/maps.png
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import osmnx as ox

import citygen as cg
from fingerprint import canonical_osm, contract, fingerprint
from measure_maps import GEN_COLOUR, REAL_COLOUR, REAL_CSV, ROOT, read_csv

LW = {"arterial": 2.2, "collector": 1.4, "local": 0.8}
REAL_LW = {"primary": 2.2, "trunk": 2.2, "motorway": 2.2, "secondary": 1.4, "tertiary": 1.4}

ap = argparse.ArgumentParser()
ap.add_argument("--seeds", type=int, nargs="+", default=list(range(1, 9)))
ap.add_argument("--out", type=Path, default=ROOT / "report_citygen_learned_pre" / "maps.png")
a = ap.parse_args()

real = [r for r in read_csv(REAL_CSV) if r["split"] == "test"]
cities = {c["name"]: c for c in json.loads((ROOT / "cities.json").read_text())}
rng = np.random.default_rng(5)
picks, seen = [], set()
for r in (real[i] for i in rng.permutation(len(real))):
    if r["city"] not in seen:
        seen.add(r["city"]); picks.append(r)
picks = picks[:4]

ncol = 4
nrow = 1 + int(np.ceil(len(a.seeds) / ncol))
fig, axes = plt.subplots(nrow, ncol, figsize=(4.6 * ncol, 4.9 * nrow))
half = 760
for ax, r in zip(axes[0], picks):
    G = canonical_osm(ox.load_graphml(ROOT / cities[r["city"]]["file"]))
    for u, v, d in G.edges(data=True):
        x, y = d["geometry"].xy
        ax.plot(np.array(x) - r["cx"], np.array(y) - r["cy"], color=REAL_COLOUR, lw=REAL_LW.get(d.get("highway"), 0.8))
    h = r["side_m"] / 2
    ax.plot([-h, h, h, -h, -h], [-h, -h, h, h, -h], color="#666666", lw=1, ls="--")
    ax.set_title(f"REAL: {r['city']}\n{r['junction_density_km2']:.0f} junctions/km², dead ends {r['deadend_share']:.0%}", fontsize=10)
for ax, seed in zip(axes[1:].flat, a.seeds):
    g = np.random.default_rng(seed)
    p = cg.sample_city_params(g)
    G, region = cg.build_city(g, p)
    f = fingerprint(contract(G), region, np.random.default_rng(0))
    for u, v, d in G.edges(data=True):
        x, y = d["geometry"].xy
        ax.plot(x, y, color=GEN_COLOUR, lw=LW[d["cls"]])
    x, y = region.exterior.xy
    ax.plot(x, y, color="#666666", lw=1, ls="--")
    sub = f"{f['junction_density_km2']:.0f} junctions/km², dead ends {f['deadend_share']:.0%}" if f else ""
    ax.set_title(f"GENERATED (learned): seed {seed}\n{sub}", fontsize=10)
for ax in axes.flat:
    ax.set_xlim(-half, half); ax.set_ylim(-half, half); ax.set_aspect("equal")
    ax.set_xticks([]); ax.set_yticks([])
    for s in ax.spines.values():
        s.set_visible(False)
axes[0, 0].plot([-half + 40, -half + 540], [-half + 30] * 2, color="#191919", lw=2)
axes[0, 0].text(-half + 290, -half + 60, "500 m", ha="center", fontsize=9)
fig.suptitle("Top: real patches from held-out test cities (blue). Below: citygen with learned settings (orange).\n"
             "Dashed square = measured map area. Thicker line = bigger road class. All at the same scale.", fontsize=12)
fig.tight_layout()
a.out.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(a.out, dpi=75)
print(a.out)
