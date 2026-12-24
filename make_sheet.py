#!/usr/bin/env python3
"""Combines scenario screenshots into one labelled sheet: network view + busiest junction per scenario.

    python3 make_sheet.py scenarios 21 15 5 22 23 17 3 2 --time 1200
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.image as mpimg
import matplotlib.pyplot as plt

ap = argparse.ArgumentParser()
ap.add_argument("root", type=Path)
ap.add_argument("seeds", type=int, nargs="+")
ap.add_argument("--time", type=int, default=1200)
ap.add_argument("--out", type=Path, default=Path(__file__).parent / "images" / "scenario_sheet.png")
a = ap.parse_args()

fig, axes = plt.subplots(len(a.seeds), 2, figsize=(14, 5.4 * len(a.seeds)))
for row, seed in zip(axes, a.seeds):
    sc = a.root / f"scenario_{seed:04d}"
    d = json.loads((sc / "params.json").read_text())
    net = sc / "images" / f"t{a.time:05d}_network.png"
    junc = next((sc / "images").glob(f"t{a.time:05d}_junction_*.png"))
    j = d["network"]["junctions"]
    mix = d["params"]["vehicle_mix"]
    row[0].imshow(mpimg.imread(net))
    row[0].set_title(f"seed {seed} | {d['demand']['regime']} (x = {d['demand']['demand_ratio']:.2f}) | "
                     f"capacity {d['demand']['capacity_veh_h']:.0f}/h | {d['demand']['vehicles']} vehicles/h\n"
                     f"{j['signal']} signals, {j['roundabout']} roundabouts, {j['unsignalised']} unsignalised | "
                     f"two-wheelers {mix['twowheeler']:.0%}, cars {mix['car']:.0%}", fontsize=10)
    row[1].imshow(mpimg.imread(junc))
    row[1].set_title(f"busiest junction {junc.stem.split('_', 2)[2]} at {a.time // 60} min"
                     + (f" | mean wait {d['sim']['mean_waiting_s']:.0f} s" if "sim" in d else ""), fontsize=10)
    for ax in row:
        ax.axis("off")
fig.suptitle("Vehicle colours: car = blue, two-wheeler = orange, auto = green, bus = purple, truck = brown",
             fontsize=12, y=1.0)
fig.tight_layout()
a.out.parent.mkdir(exist_ok=True)
fig.savefig(a.out, dpi=80, bbox_inches="tight")
print(a.out)
