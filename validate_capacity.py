#!/usr/bin/env python3
"""Checks the capacity definition: below x = 1 the network should level off, above it queues should grow.

    python3 validate_capacity.py scenarios/      # reads every params.json that has a test run
"""
import json
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

root = Path(sys.argv[1])
rows = []
for f in sorted(root.glob("scenario_*/params.json")):
    d = json.loads(f.read_text())
    if "sim" in d:
        rows.append((d["seed"], d["demand"]["demand_ratio"], d["demand"]["regime"], d["demand"]["capacity_veh_h"],
                     d["sim"]["growth_ratio"], d["sim"]["mean_waiting_s"], d["sim"]["teleports"],
                     d["sim"]["n_end"] > 1.2 * d["sim"]["n_mid"] + 5))
rows.sort(key=lambda r: r[1])
print(f"{'seed':>5}{'x':>7}  {'regime':<14}{'capacity/h':>11}{'growth':>8}{'mean wait s':>13}{'teleports':>10}")
for r in rows:
    print(f"{r[0]:>5}{r[1]:>7.2f}  {r[2]:<14}{r[3]:>11.0f}{r[4]:>8.2f}{r[5]:>13.0f}{r[6]:>10}")
x = np.array([r[1] for r in rows]); g = np.array([r[4] for r in rows]); w = np.array([r[5] for r in rows])
grows = np.array([r[7] for r in rows])          # same test as the capacity search
print(f"\nqueues growing (end > 1.2 x middle + 5): x<0.9: {grows[x < 0.9].sum()}/{(x < 0.9).sum()}   "
      f"0.9-1.1: {grows[(x >= 0.9) & (x <= 1.1)].sum()}/{((x >= 0.9) & (x <= 1.1)).sum()}   "
      f"x>1.1: {grows[x > 1.1].sum()}/{(x > 1.1).sum()}")
fig, ax = plt.subplots(1, 2, figsize=(10, 4))
ax[0].scatter(x, w); ax[0].set_xlabel("demand / measured capacity"); ax[0].set_ylabel("mean wait per vehicle (s)")
ax[1].scatter(x, g); ax[1].axhline(1.2, ls="--", c="grey"); ax[1].set_xlabel("demand / measured capacity")
ax[1].set_ylabel("vehicles in network: end / middle")
for a in ax: a.axvline(1.0, ls=":", c="r")
fig.tight_layout(); fig.savefig(root / "capacity_validation.png", dpi=110)
print(f"plot: {root / 'capacity_validation.png'}")
