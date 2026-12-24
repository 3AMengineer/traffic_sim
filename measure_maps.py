#!/usr/bin/env python3
"""Level 1 benchmark: how realistic are generated road maps?

    python3 measure_maps.py real            # cut patches from the downloaded cities, fingerprint them
    python3 measure_maps.py synth --n 500   # generate maps with scenario_gen.build_graph, fingerprint them
    python3 measure_maps.py score           # compare, write benchmark/report/

Patches are squares of side U(800, 1500) m: the same size range as the generator's maps (area_m), so the two
are compared at the same scale. Patch centres are kept 300 m inside the downloaded square, so every road
crossing a patch edge is still in the graph and its junction arm counts are complete.

Scores (in fingerprint space, each measure standardized by the real maps' mean and spread):
- coverage (recall): share of real maps with a generated map nearby. Most important: a real map type that is
  never generated is never trained on.
- realism (precision): share of generated maps near some real map; 1 - realism = outlier rate.
  "Nearby" = inside the k-nearest-neighbour ball of the other set's points (k = 5; Kynkäänniemi et al. 2019).
  Both sets are subsampled to the same size (80% of the smaller set), 20 times, because ball sizes depend on
  sample size; the ± is the spread over those 20 repeats.
- outlier rate (Mahalanobis): share of generated maps further from the real distribution than 97.5% of real maps.
- per-measure gap: Kolmogorov-Smirnov statistic (0 = same distribution, 1 = no overlap).
"""

import argparse
import json
import math
from multiprocessing import Pool
from pathlib import Path

import numpy as np

ROOT = Path(__file__).parent / "benchmark"
REAL_CSV = ROOT / "real_fingerprints.csv"
SYNTH_CSV = ROOT / "synth_fingerprints.csv"
REPORT = ROOT / "report"
PATCHES_PER_CITY = 40
PATCH_SIDE_M = (800, 1500)
EDGE_MARGIN_M = 300
REAL_COLOUR, GEN_COLOUR = "#257de0", "#f47230"

LABELS = {
    "junction_density_km2": "Junctions per km²",
    "deadend_share": "Dead-end share",
    "share_3way": "3-way junction share",
    "share_4way": "4-way junction share",
    "share_5plus": "5+-way junction share",
    "seg_len_median_m": "Median segment length (m)",
    "seg_len_spread": "Segment length spread (std of log)",
    "seg_straightness": "Segment straightness",
    "angle_near90": "Angles within 90 ± 15°",
    "angle_sharp": "Angles below 45°",
    "block_area_median_m2": "Median block area (m²)",
    "block_triangle_share": "Triangular block share",
    "block_quad_share": "Four-cornered block share",
    "meshedness": "Meshedness (loops)",
    "detour_median": "Median detour ratio",
}


def write_csv(path, rows):
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path, "w") as fh:
        fh.write(",".join(keys) + "\n")
        for r in rows:
            fh.write(",".join(str(r.get(k, "")) for k in keys) + "\n")


def read_csv(path):
    lines = path.read_text().splitlines()
    keys = lines[0].split(",")
    out = []
    for ln in lines[1:]:
        r = {}
        for k, v in zip(keys, ln.split(",")):
            try:
                r[k] = float(v) if v != "" else float("nan")
            except ValueError:
                r[k] = v
        out.append(r)
    return out


# ------------------------------------------------------------------ real patches

def real_city(job):
    import osmnx as ox
    from shapely.geometry import Point, box
    from fingerprint import canonical_osm, fingerprint
    i, c = job
    Gm = ox.load_graphml(ROOT / c["file"])
    centre = ox.projection.project_geometry(Point(c["lon"], c["lat"]), crs="EPSG:4326",
                                            to_crs=Gm.graph["crs"])[0]
    G = canonical_osm(Gm)
    rng = np.random.default_rng([i, 11])
    rows, tries = [], 0
    while len(rows) < PATCHES_PER_CITY and tries < 20 * PATCHES_PER_CITY:
        tries += 1
        side = rng.uniform(*PATCH_SIDE_M)
        room = c["half_km"] * 1000 - side / 2 - EDGE_MARGIN_M
        if room <= 0:
            break
        cx, cy = centre.x + rng.uniform(-room, room), centre.y + rng.uniform(-room, room)
        f = fingerprint(G, box(cx - side / 2, cy - side / 2, cx + side / 2, cy + side / 2), rng)
        if f is None:
            continue
        rows.append(dict(source="real", city=c["name"], type=c["type"], split=c["split"],
                         cx=round(cx, 1), cy=round(cy, 1), side_m=round(side, 1), **f))
    return c["name"], rows, tries


def cmd_real(_):
    cities = json.loads((ROOT / "cities.json").read_text())
    cities = [c for c in cities if (ROOT / c["file"]).exists()]
    with Pool(6) as pool:
        results = pool.map(real_city, list(enumerate(cities)))
    rows = []
    for name, r, tries in results:
        print(f"{name:18s} {len(r):3d} patches ({tries} tried)")
        rows += r
    write_csv(REAL_CSV, rows)
    print(f"{len(rows)} real patches -> {REAL_CSV}")


# ------------------------------------------------------------------ generated maps

def synth_one(seed):
    import scenario_gen as sg
    from fingerprint import canonical_synthetic, fingerprint
    rng = np.random.default_rng(seed)            # same draws as scenario_gen.generate(seed)
    p = sg.sample_params(rng)
    G, pos = sg.build_graph(rng, p)
    H, region = canonical_synthetic(G, pos)
    f = fingerprint(H, region, np.random.default_rng([seed, 99]))
    return None if f is None else dict(source="generated", seed=seed, area_m=round(p["area_m"], 1),
                                       min_spacing_m=round(p["min_spacing_m"], 1),
                                       p_remove_edge=round(p["p_remove_edge"], 3), **f)


def citygen_one(seed, prior=False):
    import citygen as cg
    from fingerprint import contract, fingerprint
    rng = np.random.default_rng(seed)
    p = cg.sample_city_params(rng, posterior=None if prior else "default")
    G, region = cg.build_city(rng, p)
    f = fingerprint(contract(G), region, np.random.default_rng([seed, 99]))
    return None if f is None else dict(source="citygen", seed=seed,
                                       **{k: round(v, 4) for k, v in p.items() if isinstance(v, float)}, **f)


def cmd_synth(a):
    from functools import partial
    one = {"delaunay": synth_one, "citygen": partial(citygen_one, prior=a.prior)}[a.gen]
    with Pool(a.procs) as pool:
        rows = [r for r in pool.map(one, range(a.start, a.start + a.n), chunksize=4) if r]
    write_csv(a.csv, rows)
    print(f"{len(rows)} generated maps (of {a.n}) -> {a.csv}")


def cmd_growth(a):
    """Does generating more maps raise coverage? Coverage at growing sample sizes N.

    Coverage here = share of real maps whose own 5-nearest-real-neighbour ball contains at least one generated
    map (Naeem et al. 2020). Unlike recall it does not depend on the generated sample's size through ball radii,
    so it can only rise with N: if the generator can make a real layout, enough samples will find it.
    """
    from scipy.spatial.distance import cdist
    from fingerprint import FEATURES
    ok = lambda r: all(not (isinstance(r[f], float) and math.isnan(r[f])) for f in FEATURES)
    real = [r for r in read_csv(REAL_CSV) if ok(r)]
    gen = [r for r in read_csv(a.csv) if ok(r)]
    R, Gn = matrix(real, FEATURES), matrix(gen, FEATURES)
    mu, sd = R.mean(axis=0), R.std(axis=0) + 1e-9
    Rz, Gz = (R - mu) / sd, (Gn - mu) / sd
    radius = knn_radius(Rz, 5)
    D = cdist(Rz, Gz)
    lines = ["| Generated maps N | Coverage | Real maps' distance to nearest generated map (median, in units of "
             "their own neighbourhood size) |", "|---|---|---|"]
    for n in [x for x in (50, 100, 250, 500, 1000, 2000, 5000, 10000, 20000) if x <= len(Gz)] + [len(Gz)]:
        d = D[:, :n].min(axis=1)
        lines.append(f"| {n:,} | {np.mean(d <= radius):.1%} | {np.median(d / radius):.2f} |")
    lines = list(dict.fromkeys(lines))
    print("\n".join(lines))
    (REPORT / "growth.md").write_text("\n".join(lines) + "\n")


# ------------------------------------------------------------------ scoring

def matrix(rows, feats):
    from fingerprint import LOG_FEATURES
    X = np.array([[r[f] for f in feats] for r in rows], dtype=float)
    for j, f in enumerate(feats):
        if f in LOG_FEATURES:
            X[:, j] = np.log10(X[:, j])
    return X


def knn_radius(X, k):
    from scipy.spatial.distance import cdist
    D = cdist(X, X)
    return np.sort(D, axis=1)[:, k]              # column 0 is the point itself


def precision_recall(R, Gn, k=5, reps=20, seed=0):
    """Mean (precision, recall) over `reps` equal-size subsamples."""
    from scipy.spatial.distance import cdist
    rng = np.random.default_rng(seed)
    m = int(0.8 * min(len(R), len(Gn)))       # 80% subsamples, so repeats differ and give a spread
    out = []
    for _ in range(reps):
        r = R[rng.choice(len(R), m, replace=False)]
        g = Gn[rng.choice(len(Gn), m, replace=False)]
        D = cdist(g, r)
        prec = np.mean((D <= knn_radius(r, k)[None, :]).any(axis=1))
        rec = np.mean((D.T <= knn_radius(g, k)[None, :]).any(axis=1))
        out.append((prec, rec))
    return np.mean(out, axis=0), np.std(out, axis=0), m


def mahalanobis_outliers(R, Gn, q=97.5):
    mu = R.mean(axis=0)
    C = np.cov(R, rowvar=False) + 1e-3 * np.eye(R.shape[1])
    Ci = np.linalg.inv(C)
    d = lambda X: np.sqrt(np.einsum("ij,jk,ik->i", X - mu, Ci, X - mu))
    thr = np.percentile(d(R), q)
    return float(np.mean(d(Gn) > thr))


def cmd_score(a):
    from scipy.stats import ks_2samp
    from fingerprint import FEATURES, LOG_FEATURES
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    out = a.out
    out.mkdir(parents=True, exist_ok=True)
    ok = lambda r: all(not (isinstance(r[f], float) and math.isnan(r[f])) for f in FEATURES)
    real = [r for r in read_csv(REAL_CSV) if ok(r)]
    gen = [r for r in read_csv(a.csv) if ok(r)]
    R, Gn = matrix(real, FEATURES), matrix(gen, FEATURES)
    mu, sd = R.mean(axis=0), R.std(axis=0) + 1e-9
    Rz, Gz = (R - mu) / sd, (Gn - mu) / sd
    train = np.array([r["split"] == "train" for r in real])

    comparisons = [
        (f"{a.name} vs all real cities", Gz, Rz),
        (f"{a.name} vs held-out test cities", Gz, Rz[~train]),
        ("Training-city patches vs held-out test cities (approach A preview)", Rz[train], Rz[~train]),
    ]
    score_rows = []
    for name, g, r in comparisons:
        (p, rc), (sp, sr), m = precision_recall(r, g)
        score_rows.append((name, rc, sr, p, sp, mahalanobis_outliers(r, g), m))

    gaps = []
    for j, f in enumerate(FEATURES):
        ks = ks_2samp(R[:, j], Gn[:, j]).statistic
        rv, gv = np.array([x[f] for x in real]), np.array([x[f] for x in gen])
        gaps.append((f, ks, np.percentile(rv, [10, 50, 90]), np.percentile(gv, [10, 50, 90])))
    ranked = sorted(gaps, key=lambda t: -t[1])

    # ---- plot 1: every measure, real vs generated
    fig, axes = plt.subplots(5, 3, figsize=(13, 16))
    for ax, (j, f) in zip(axes.flat, enumerate(FEATURES)):
        lo, hi = np.percentile(np.r_[R[:, j], Gn[:, j]], [0.5, 99.5])
        bins = np.linspace(lo, hi, 31)
        for X, col, lab in ((R, REAL_COLOUR, f"Real ({len(R)} patches)"), (Gn, GEN_COLOUR, f"Generated ({len(Gn)} maps)")):
            ax.hist(np.clip(X[:, j], lo, hi), bins=bins, density=True, histtype="step", lw=2, color=col, label=lab)
        ks = next(g[1] for g in gaps if g[0] == f)
        ax.set_title(f"{LABELS[f]}{' (log10)' if f in LOG_FEATURES else ''}\ngap (KS) = {ks:.2f}", fontsize=10)
        ax.set_yticks([])
        for s in ("top", "right", "left"):
            ax.spines[s].set_visible(False)
    axes.flat[0].legend(fontsize=9, frameon=False, loc="upper right")
    fig.suptitle(f"Map fingerprints: real city patches vs {a.name}", fontsize=14, y=0.995)
    fig.tight_layout()
    fig.savefig(out / "measures.png", dpi=90)
    plt.close(fig)

    # ---- plot 2: the whole fingerprint in 2D (principal components of the real maps)
    U, S, Vt = np.linalg.svd(Rz - Rz.mean(axis=0), full_matrices=False)
    pr, pg = Rz @ Vt[:2].T, Gz @ Vt[:2].T
    var = S[:2] ** 2 / np.sum(S ** 2)
    fig, ax = plt.subplots(figsize=(8, 7))
    ax.scatter(pr[:, 0], pr[:, 1], s=14, color=REAL_COLOUR, alpha=0.6, label="Real city patches", linewidths=0)
    ax.scatter(pg[:, 0], pg[:, 1], s=14, color=GEN_COLOUR, alpha=0.6, label="Generated maps", linewidths=0)
    ax.set_xlabel(f"Component 1 ({var[0]:.0%} of real variation)")
    ax.set_ylabel(f"Component 2 ({var[1]:.0%} of real variation)")
    ax.set_title("Each dot is one map; overlap = realistic, orange alone = outlier,\nblue alone = real layout the generator never makes")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(out / "map_space.png", dpi=90)
    plt.close(fig)

    # ---- report
    L = [f"# Level 1 benchmark: map realism of {a.name}", "",
         f"Real: {len(real)} patches from {len({r['city'] for r in real})} cities "
         f"({int(train.sum())} train-city, {int((~train).sum())} test-city). "
         f"Generated: {len(gen)} maps ({a.name}), seeds 1–{int(max(r['seed'] for r in gen))}.", "",
         "## Scores", "",
         "| Comparison | Coverage (recall) | Realism (precision) | Outlier rate (Mahalanobis) | Sample size |",
         "|---|---|---|---|---|"]
    for name, rc, sr, p, sp, mo, m in score_rows:
        L.append(f"| {name} | {rc:.0%} ± {sr:.0%} | {p:.0%} ± {sp:.0%} | {mo:.0%} | {m} |")
    L += ["", "Coverage = share of real maps with a generated map nearby. Realism = share of generated maps near "
          "some real map (1 − realism = outlier rate). The last row is a reference: what real maps from other "
          "cities score, i.e. roughly the best a generator can hope for.", "",
          "## Measures, ranked by gap", "",
          "| Measure | Real p10 / median / p90 | Generated p10 / median / p90 | Gap (KS) |", "|---|---|---|---|"]
    fmt = lambda v: f"{v:,.0f}" if abs(v) >= 100 else f"{v:.2f}"
    for f, ks, rq, gq in ranked:
        L.append(f"| {LABELS[f]} | {' / '.join(map(fmt, rq))} | {' / '.join(map(fmt, gq))} | {ks:.2f} |")
    L += ["", "Gap = Kolmogorov–Smirnov statistic: 0 = same distribution, 1 = no overlap at all.", "",
          "![measures](measures.png)", "", "![map space](map_space.png)", ""]
    (out / "report.md").write_text("\n".join(L))
    json.dump(dict(scores=[dict(comparison=n, recall=rc, precision=p, mahalanobis_outlier_rate=mo, n=m)
                           for n, rc, sr, p, sp, mo, m in score_rows],
                   gaps={f: ks for f, ks, _, _ in ranked}),
              open(out / "scores.json", "w"), indent=1)
    print("\n".join(L[:-4]))


def cmd_examples(_):
    """Draw real patches (one per city type) beside generated maps, all at the same scale."""
    import osmnx as ox
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import scenario_gen as sg
    from fingerprint import canonical_osm, canonical_synthetic
    REPORT.mkdir(parents=True, exist_ok=True)
    real = read_csv(REAL_CSV)
    cities = {c["name"]: c for c in json.loads((ROOT / "cities.json").read_text())}
    picks, seen = [], set()
    rng = np.random.default_rng(3)
    for r in [real[i] for i in rng.permutation(len(real))]:
        if r["type"] not in seen and r["type"] in ("planned_grid", "organic_core", "mixed_metro", "town"):
            seen.add(r["type"])
            picks.append(r)
    fig, axes = plt.subplots(2, 4, figsize=(18, 9.4))
    half = 800
    for ax, r in zip(axes[0], picks):
        G = canonical_osm(ox.load_graphml(ROOT / cities[r["city"]]["file"]))
        for u, v, d in G.edges(data=True):
            x, y = d["geometry"].xy
            ax.plot(np.array(x) - r["cx"], np.array(y) - r["cy"], color=REAL_COLOUR, lw=1.2)
        h = r["side_m"] / 2
        ax.plot([-h, h, h, -h, -h], [-h, -h, h, h, -h], color="#666666", lw=1, ls="--")
        ax.set_title(f"Real: {r['city']} ({r['type'].replace('_', ' ')})", fontsize=11)
    for ax, seed in zip(axes[1], (1, 2, 3, 4)):
        g = np.random.default_rng(seed)
        G, pos = sg.build_graph(g, sg.sample_params(g))
        H, region = canonical_synthetic(G, pos)
        c = np.array(region.centroid.coords[0])
        for u, v, d in H.edges(data=True):
            x, y = d["geometry"].xy
            ax.plot(np.array(x) - c[0], np.array(y) - c[1], color=GEN_COLOUR, lw=1.2)
        ax.set_title(f"Generated: seed {seed}", fontsize=11)
    for ax in axes.flat:
        ax.set_xlim(-half, half)
        ax.set_ylim(-half, half)
        ax.set_aspect("equal")
        ax.set_xticks([])
        ax.set_yticks([])
        for s_ in ax.spines.values():
            s_.set_visible(False)
    axes[0, 0].plot([-half + 50, -half + 550], [-half + 40] * 2, color="#191919", lw=2)
    axes[0, 0].text(-half + 300, -half + 70, "500 m", ha="center", fontsize=9)
    fig.suptitle("Same scale: real patches (dashed square = measured area) vs current generator", fontsize=14)
    fig.tight_layout()
    fig.savefig(REPORT / "examples.png", dpi=80)
    print(REPORT / "examples.png")


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("real")
    s = sub.add_parser("synth")
    s.add_argument("--n", type=int, default=500)
    s.add_argument("--start", type=int, default=1)
    s.add_argument("--procs", type=int, default=6)
    s.add_argument("--csv", type=Path, default=SYNTH_CSV)
    s.add_argument("--gen", choices=["delaunay", "citygen"], default="delaunay")
    s.add_argument("--prior", action="store_true", help="citygen: sample the wide prior, not the learned settings")
    g = sub.add_parser("growth")
    g.add_argument("--csv", type=Path, default=SYNTH_CSV)
    sc = sub.add_parser("score")
    sc.add_argument("--csv", type=Path, default=SYNTH_CSV)
    sc.add_argument("--out", type=Path, default=REPORT)
    sc.add_argument("--name", default="current generator")
    sub.add_parser("examples")
    a = ap.parse_args()
    {"real": cmd_real, "synth": cmd_synth, "score": cmd_score, "examples": cmd_examples, "growth": cmd_growth}[a.cmd](a)


if __name__ == "__main__":
    main()
