#!/usr/bin/env python3
"""Shareable figure: Approach A (real map patches) vs Approach C (citygen, learned settings), same scale.

    python3 figure_approaches.py --out images/approaches_A_vs_C.png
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
from map_conditions import Conditions
from measure_maps import GEN_COLOUR, REAL_COLOUR, REAL_CSV, ROOT, read_csv

TYPES = [("planned_grid", "planned grid"), ("organic_core", "old core"), ("mixed_metro", "metro"), ("town", "town")]
REAL_LW = {"primary": 2.2, "trunk": 2.2, "motorway": 2.2, "secondary": 1.4, "tertiary": 1.4}
GEN_LW = {"arterial": 2.2, "collector": 1.4, "local": 0.8}

ap = argparse.ArgumentParser()
ap.add_argument("--out", type=Path, default=Path(__file__).parent / "images" / "approaches_A_vs_C.png")
ap.add_argument("--seed", type=int, default=11)
a = ap.parse_args()

real = [r for r in read_csv(REAL_CSV) if r["split"] == "train"]
cities = {c["name"]: c for c in json.loads((ROOT / "cities.json").read_text())}
cond = Conditions.load()
rng = np.random.default_rng(a.seed)
picks = []
for t, _ in TYPES:            # one typical patch per city type: density between the type's 25th and 75th percentile
    rows = [r for r in real if r["type"] == t]
    d = np.array([r["junction_density_km2"] for r in rows])
    lo, hi = np.percentile(d, [25, 75])
    rows = [r for r in rows if lo <= r["junction_density_km2"] <= hi]
    picks.append(rows[rng.integers(len(rows))])

gens, seed = [], 1
while len(gens) < 4:          # citygen maps that pass the realism conditions (as they would be used)
    g = np.random.default_rng(seed)
    p = cg.sample_city_params(g)
    G, region = cg.build_city(g, p)
    f = fingerprint(contract(G), region, np.random.default_rng(0))
    if f is not None:
        a1, a2, _ = cond.realism(f)
        if a1 and a2:
            gens.append((seed, G, region, f))
    seed += 1

fig, axes = plt.subplots(2, 4, figsize=(18, 10.2))
half = 720
for ax, r, (_, tname) in zip(axes[0], picks, TYPES):
    G = canonical_osm(ox.load_graphml(ROOT / cities[r["city"]]["file"]))
    for u, v, d in G.edges(data=True):
        x, y = d["geometry"].xy
        ax.plot(np.array(x) - r["cx"], np.array(y) - r["cy"], color=REAL_COLOUR, lw=REAL_LW.get(d.get("highway"), 0.8))
    h = r["side_m"] / 2
    ax.plot([-h, h, h, -h, -h], [-h, -h, h, h, -h], color="#666666", lw=1, ls="--")
    ax.set_title(f"{r['city']} ({tname})\n{r['junction_density_km2']:.0f} junctions/km², "
                 f"{r['deadend_share']:.0%} dead ends", fontsize=11)
for ax, (s, G, region, f) in zip(axes[1], gens):
    for u, v, d in G.edges(data=True):
        x, y = d["geometry"].xy
        ax.plot(x, y, color=GEN_COLOUR, lw=GEN_LW[d["cls"]])
    x, y = region.exterior.xy
    ax.plot(x, y, color="#666666", lw=1, ls="--")
    ax.set_title(f"Generated map, seed {s}\n{f['junction_density_km2']:.0f} junctions/km², "
                 f"{f['deadend_share']:.0%} dead ends", fontsize=11)
for ax in axes.flat:
    ax.set_xlim(-half, half); ax.set_ylim(-half, half); ax.set_aspect("equal")
    ax.set_xticks([]); ax.set_yticks([])
    for sp in ax.spines.values():
        sp.set_visible(False)
axes[0, 0].plot([-half + 40, -half + 540], [-half + 30] * 2, color="#191919", lw=2.5)
axes[0, 0].text(-half + 290, -half + 65, "500 m", ha="center", fontsize=10)
fig.text(0.008, 0.73, "Approach A\nReal map patches\n(OpenStreetMap)", fontsize=13, fontweight="bold",
         color=REAL_COLOUR, va="center", ha="left")
fig.text(0.008, 0.30, "Approach C\nGenerated maps\n(citygen, settings\nlearned from\nreal cities)",
         fontsize=13, fontweight="bold", color=GEN_COLOUR, va="center", ha="left")
fig.suptitle("Road maps for traffic-simulation training: real patches vs generated maps (same scale)",
             fontsize=15, y=0.995)
fig.text(0.5, 0.012,
         "Scores on 6 Indian test cities never used for learning (coverage = share of real map types the approach "
         "produces; realism = share of its maps that resemble a real map):\n"
         "Approach A: coverage 74%, realism 84%   |   Approach C: coverage 52%, realism 69%   |   "
         "old random generator: 0%, 0%.   Thicker line = bigger road. Dashed square = map area.",
         ha="center", fontsize=10.5, color="#444444")
fig.tight_layout(rect=(0.11, 0.05, 1, 0.97))
a.out.parent.mkdir(parents=True, exist_ok=True)
fig.savefig(a.out, dpi=110)
print(a.out, "| real:", [p["city"] for p in picks], "| generated seeds:", [g[0] for g in gens])
