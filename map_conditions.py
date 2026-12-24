#!/usr/bin/env python3
"""Conditions a generated map must meet before it is used for training.

Two kinds:

A. Realism (learned from real training-city maps, benchmark/real_fingerprints.csv):
   A1. every one of the 15 fingerprint measures lies inside the real range (training-city min to max),
       widened by a margin;
   A2. the whole fingerprint lies near at least one real map: within s x that map's neighbourhood size
       (distance to its 5th-nearest real neighbour, standardized units): "this map looks like some real place".
   The margin and s are calibrated leave-one-city-out on the training cities: hold out one city, and set them
   so that 95% of that unseen city's maps pass. A condition must not reject real cities it has not seen.
   Outlier budget: a small share of maps that pass A1 but fail A2 may be kept on purpose (default 5%),
   because a few unusual maps make a trained model more robust.

B. Simulation validity (SUMO must be able to build and run the network):
   B1. the map's roads form one connected network (>= 95% of junctions in the largest piece);
   B2. no road segment between two junctions shorter than 10 m (junction shapes overlap below that);
   B3. no two roads leave a junction at less than 20° (SUMO makes broken junction shapes);
   B4. no junction with more than 6 arms;
   B5. at least 15 junctions and at least 4 roads crossing the map edge (entries/exits for traffic).

    python3 map_conditions.py build     # learn A from real training-city maps -> benchmark/map_conditions.json
    python3 map_conditions.py check benchmark/citygen_v4.csv   # pass rates of a fingerprint CSV (A only)
"""

import json
import math
import sys
from pathlib import Path

import numpy as np
from shapely.geometry import Point

from fingerprint import FEATURES, LOG_FEATURES, arm_bearings

ROOT = Path(__file__).parent / "benchmark"
COND_FILE = ROOT / "map_conditions.json"
K = 5
OUTLIER_BUDGET = 0.05
TARGET_PASS = 0.95

MIN_SEGMENT_M = 10
MIN_ANGLE_DEG = 20
MAX_ARMS = 6
MIN_JUNCTIONS = 15
MIN_ENTRIES = 4
MIN_CONNECTED = 0.95


def _vec(f):
    return np.array([math.log10(f[k]) if k in LOG_FEATURES else f[k] for k in FEATURES], dtype=float)


class Conditions:
    def __init__(self, d):
        self.lo, self.hi = np.array(d["lo"]), np.array(d["hi"])
        self.scale = d["scale"]
        self.mu, self.sd = np.array(d["mean"]), np.array(d["sd"])
        self.Z, self.radius = np.array(d["real_z"]), np.array(d["radius"])

    @classmethod
    def load(cls, path=COND_FILE):
        return cls(json.loads(Path(path).read_text()))

    def realism(self, f):
        """(passes A1, passes A2, list of measures outside the real range)."""
        v = _vec(f)
        if np.isnan(v).any():
            return False, False, ["incomplete fingerprint"]
        out = [k for k, x, lo, hi in zip(FEATURES, v, self.lo, self.hi) if not lo <= x <= hi]
        z = (v - self.mu) / self.sd
        inside = bool(np.any(np.linalg.norm(self.Z - z, axis=1) <= self.scale * self.radius))
        return not out, inside, out

    def accept(self, f, rng, budget=OUTLIER_BUDGET):
        a1, a2, _ = self.realism(f)
        return a1 and (a2 or rng.random() < budget)


def validity(G, region):
    """Simulation checks B1-B5 on a common-form graph (fingerprint.contract applied). Returns failed checks."""
    import networkx as nx
    from fingerprint import _xy
    fails = []
    inside = [n for n in G.nodes if region.contains(Point(_xy(G, n)))]
    sub = G.subgraph(inside)
    junc = [n for n in inside if G.degree(n) >= 3]
    if not junc:
        return ["B5 no junctions"]
    big = max(nx.connected_components(sub), key=len)
    if len([n for n in junc if n in big]) < MIN_CONNECTED * len(junc):
        fails.append("B1 not connected")
    short = [e for e in sub.edges if sub.edges[e]["length"] < MIN_SEGMENT_M and min(G.degree(e[0]), G.degree(e[1])) >= 3]
    if short:
        fails.append(f"B2 {len(short)} segments < {MIN_SEGMENT_M} m")
    sharp = arms = 0
    for n in junc:
        b = arm_bearings(G, n)
        arms += len(b) > MAX_ARMS
        gaps = [math.degrees((b[(i + 1) % len(b)] - b[i]) % (2 * math.pi)) for i in range(len(b))]
        sharp += len(b) > 1 and min(gaps) < MIN_ANGLE_DEG
    if sharp:
        fails.append(f"B3 {sharp} junctions with roads < {MIN_ANGLE_DEG}° apart")
    if arms:
        fails.append(f"B4 {arms} junctions with > {MAX_ARMS} arms")
    entries = sum(1 for u, v in G.edges if (u in sub) != (v in sub))
    if len(junc) < MIN_JUNCTIONS or entries < MIN_ENTRIES:
        fails.append(f"B5 {len(junc)} junctions, {entries} entries")
    return fails


def build():
    from measure_maps import REAL_CSV, read_csv
    ok = lambda r: all(not (isinstance(r[f], float) and math.isnan(r[f])) for f in FEATURES)
    real = [r for r in read_csv(REAL_CSV) if ok(r)]
    tr = [r for r in real if r["split"] == "train"]
    train = np.array([_vec(r) for r in tr])
    city = np.array([r["city"] for r in tr])
    test = [r for r in real if r["split"] == "test"]
    mu, sd = train.mean(axis=0), train.std(axis=0) + 1e-9
    Z = (train - mu) / sd
    from scipy.spatial.distance import cdist
    D = cdist(Z, Z)
    radius = np.sort(D, axis=1)[:, K]
    width = train.max(axis=0) - train.min(axis=0)

    # Leave-one-city-out calibration.
    ratios, a1_ok = [], {m: [] for m in np.arange(0, 0.51, 0.05).round(2)}
    for c in np.unique(city):
        held, rest = city == c, city != c
        Dr = D[np.ix_(held, rest)]
        r_rest = np.sort(D[np.ix_(rest, rest)], axis=1)[:, K]
        ratios += list((Dr / r_rest[None, :]).min(axis=1))
        lo, hi = train[rest].min(axis=0), train[rest].max(axis=0)
        for m in a1_ok:
            inside = ((train[held] >= lo - m * width) & (train[held] <= hi + m * width)).all(axis=1)
            a1_ok[m] += list(inside)
    margin = next((m for m in a1_ok if np.mean(a1_ok[m]) >= TARGET_PASS), max(a1_ok))
    scale = float(np.percentile(ratios, 100 * TARGET_PASS))
    print(f"Calibrated leave-one-city-out: A1 margin {margin:.0%} of each measure's range "
          f"(pass {np.mean(a1_ok[margin]):.0%}), A2 neighbourhood scale s = {scale:.2f}")
    d = dict(features=FEATURES, lo=(train.min(axis=0) - margin * width).tolist(),
             hi=(train.max(axis=0) + margin * width).tolist(), margin=float(margin), scale=scale,
             mean=mu.tolist(), sd=sd.tolist(), real_z=Z.tolist(), radius=radius.tolist(), k=K,
             n_train=len(train))
    COND_FILE.write_text(json.dumps(d))
    c = Conditions(d)
    res = [c.realism(r) for r in test]
    print(f"Conditions from {len(train)} training-city maps -> {COND_FILE}")
    print(f"Held-out real test-city maps passing: A1 {np.mean([r[0] for r in res]):.0%}, "
          f"A2 {np.mean([r[1] for r in res]):.0%}, both {np.mean([r[0] and r[1] for r in res]):.0%}"
          "  (real maps should nearly all pass; this is the false-rejection check)")
    for name in sorted({r["city"] for r in test}):
        rr = [c.realism(r) for r in test if r["city"] == name]
        print(f"   {name:18s} both {np.mean([a and b for a, b, _ in rr]):4.0%}   "
              f"(A1 {np.mean([a for a, _, _ in rr]):4.0%}, A2 {np.mean([b for _, b, _ in rr]):4.0%})")


def check(csv):
    from measure_maps import read_csv
    c = Conditions.load()
    rows = read_csv(Path(csv))
    res = [c.realism(r) for r in rows]
    print(f"{csv}: {len(rows)} maps. Pass A1 (each measure in real range): {np.mean([r[0] for r in res]):.0%}; "
          f"A2 (near a real map): {np.mean([r[1] for r in res]):.0%}; both: {np.mean([r[0] and r[1] for r in res]):.0%}")
    from collections import Counter
    cnt = Counter(k for r in res for k in r[2])
    print("most often outside the real range:", ", ".join(f"{k} ({v / len(rows):.0%})" for k, v in cnt.most_common(5)))


if __name__ == "__main__":
    {"build": lambda: build(), "check": lambda: check(sys.argv[2])}[sys.argv[1]]()
