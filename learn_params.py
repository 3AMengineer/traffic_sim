#!/usr/bin/env python3
"""Learn citygen's settings from real maps (Approximate Bayesian Computation, rejection step).

    python3 measure_maps.py synth --gen citygen --prior --n 3000 --csv benchmark/citygen_prior.csv
    python3 learn_params.py benchmark/citygen_prior.csv

1. The prior run drew every setting from a wide range (citygen.PRIOR) and fingerprinted each map.
2. For each real map from a TRAINING city, the k generated maps with the closest fingerprints are accepted.
   Test-city maps are never used, so scoring on them stays fair.
3. The accepted settings (with repeats: a setting that fits many real maps counts many times) are the
   learned distribution. citygen.sample_city_params draws one of them and moves each setting by a small
   random step (bandwidth), so new maps are similar but not copies.

Output: benchmark/citygen_posterior.json
"""

import json
import sys
from pathlib import Path

import numpy as np
from scipy.spatial.distance import cdist

import citygen as cg
from fingerprint import FEATURES
from measure_maps import REAL_CSV, matrix, read_csv

K = 3
OUT = Path(__file__).parent / "benchmark" / "citygen_posterior.json"


def main():
    prior_csv = Path(sys.argv[1])
    ok = lambda r: all(not (isinstance(r[f], float) and np.isnan(r[f])) for f in FEATURES)
    real = [r for r in read_csv(REAL_CSV) if ok(r) and r["split"] == "train"]
    gen = [r for r in read_csv(prior_csv) if ok(r)]
    R, Gn = matrix(real, FEATURES), matrix(gen, FEATURES)
    mu, sd = R.mean(axis=0), R.std(axis=0) + 1e-9
    D = cdist((R - mu) / sd, (Gn - mu) / sd)
    nearest = np.argsort(D, axis=1)[:, :K]
    acc = nearest.ravel()
    names = list(cg.PRIOR)
    U = np.array([[cg.to_unit(k, gen[i][k]) for k in names] for i in acc])
    bw = {k: float(max(0.02, 0.5 * U[:, j].std())) for j, k in enumerate(names)}
    OUT.write_text(json.dumps({
        "method": f"ABC rejection: {K} nearest prior maps per training-city map",
        "prior_csv": str(prior_csv), "n_prior": len(gen), "n_real_train": len(real),
        "accepted": [dict(zip(names, map(float, u))) for u in U],
        "bandwidth": bw,
    }, indent=0))
    print(f"{len(gen)} prior maps, {len(real)} training-city maps -> {len(acc)} accepted "
          f"({len(set(acc.tolist()))} distinct) -> {OUT}")
    print(f"median distance real -> nearest prior map: {np.median(D.min(axis=1)):.2f} (standardized units)")
    print(f"\n{'setting':20s} {'prior range':>22s}   {'learned p10 / median / p90':>32s}")
    for j, k in enumerate(names):
        lo, hi, _ = cg.PRIOR[k]
        v = np.array([gen[i][k] for i in acc])
        q = np.percentile(v, [10, 50, 90])
        print(f"{k:20s} {lo:>10.3g} – {hi:<10.3g}   {q[0]:>10.3g} / {q[1]:>8.3g} / {q[2]:<10.3g}")


if __name__ == "__main__":
    main()
