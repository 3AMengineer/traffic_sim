#!/usr/bin/env python3
"""City-like road network generator: recursive block splitting.

Replaces the Delaunay network of scenario_gen.build_graph, whose maps matched no real city (benchmark/report).
Design follows the real-map analysis (640 patches, 16 Indian cities):
- most junctions are T-junctions (~78%), a fifth are dead ends, blocks are ~85 m across, segments ~65 m;
- city "types" differ less than districts inside one city, so every map mixes districts of different style.

How a map is made:
1. Start from a square larger than the final map.
2. Split every block across its long side, again and again, until it reaches its target size. Each cut is a
   road that ends on existing roads, so cuts make T-junctions. Early (long) cuts are main roads, later ones local.
3. District style: below `district_area_m2` each block draws an "organicness" o in [0, 1].
   o = 0: straight cuts at right angles, often a crossing pair of cuts (a 4-way junction);
   o = 1: cuts at random angles and offsets, slightly curved.
4. Dead-end lanes reach into some final blocks; a few roads are deleted (merging blocks).
5. Junctions closer than `snap_m` are merged (as in the real-map cleanup).
6. The network is rotated and the map area cut out: roads crossing its edge are the entries and exits,
   exactly as in a real map patch.

    python3 citygen.py --seed 1 --show      # draw one map
"""

import math

import networkx as nx
import numpy as np
from shapely import affinity
from shapely.geometry import LineString, Point, box
from shapely.ops import split, unary_union

CLASS_HIGHWAY = {"arterial": "primary", "collector": "tertiary", "local": "residential"}


# Every map-level setting: (low, high, scale). Wide ranges: the "prior" of what a city could be.
# learn_params.py narrows them to what real maps need (the "posterior"), saved in benchmark/citygen_posterior.json.
PRIOR = {
    "area_m":           (800, 1500, "lin"),
    "rotation_deg":     (0, 180, "lin"),
    "block_area_m2":    (3000, 80000, "log"),   # target final block size (median)
    "block_area_sigma": (0.1, 1.0, "lin"),      # spread of block size inside the map (log)
    "district_area_m2": (1e5, 8e5, "log"),      # blocks this small pick their own style
    "organic_mean":     (0, 1, "lin"),          # average district organicness
    "p_cross_max":      (0, 1, "lin"),          # chance of a crossing cut (4-way) in grid districts
    "p_star":           (0, 0.3, "lin"),        # chance a crossing gets a diagonal (5-way)
    "p_kink_max":       (0, 1, "lin"),          # chance of a kinked cut in organic districts
    "p_stub":           (0, 1, "lin"),          # chance a final block gets a dead-end lane
    "p_delete":         (0, 0.4, "lin"),        # share of local roads deleted
    "void_fraction":    (0, 0.7, "lin"),        # share of the map without streets (parks, campuses, water)
    "n_barriers":       (0, 2.99, "lin"),       # rail lines / rivers / canals (integer part used)
    "barrier_width_m":  (20, 150, "lin"),
    "barrier_crossings": (1, 4.99, "lin"),      # bridges per barrier besides main roads (integer part)
    "wiggle_m":         (0, 6, "lin"),          # small side-to-side wander of every road
    "snap_m":           (6, 18, "lin"),         # junctions closer than this are merged
}
FIXED = {"arterial_area_m2": 4e5, "collector_area_m2": 6e4, "void_area_m2": (3e4, 6e5)}


def to_unit(name, v):
    lo, hi, sc = PRIOR[name]
    return (math.log(v) - math.log(lo)) / (math.log(hi) - math.log(lo)) if sc == "log" else (v - lo) / (hi - lo)


def from_unit(name, u):
    lo, hi, sc = PRIOR[name]
    u = min(max(u, 0.0), 1.0)
    return float(math.exp(math.log(lo) + u * (math.log(hi) - math.log(lo))) if sc == "log" else lo + u * (hi - lo))


_POSTERIOR = None


def load_posterior(path=None):
    """Learned settings (from learn_params.py), or None to sample the wide prior."""
    import json
    from pathlib import Path
    path = Path(path) if path else Path(__file__).parent / "benchmark" / "citygen_posterior.json"
    return json.loads(path.read_text()) if path.exists() else None


def sample_city_params(rng, posterior="default"):
    """Every map-level random choice of the network.

    posterior="default": use benchmark/citygen_posterior.json if it exists, else the prior.
    posterior=None: the wide prior. Otherwise a loaded posterior dict.
    Posterior sampling: pick one accepted setting vector, move each setting by a small random step (kernel).
    """
    global _POSTERIOR
    if posterior == "default":
        if _POSTERIOR is None:
            _POSTERIOR = load_posterior() or {}
        posterior = _POSTERIOR or None
    if posterior:
        row = posterior["accepted"][rng.integers(len(posterior["accepted"]))]
        bw = posterior["bandwidth"]
        p = {k: from_unit(k, row[k] + rng.normal(0, bw[k])) for k in PRIOR}
        p["rotation_deg"] = float(rng.uniform(0, 180))      # orientation carries no information
        p["area_m"] = float(rng.uniform(800, 1500))         # map size stays a free choice
    else:
        p = {k: from_unit(k, rng.uniform()) for k in PRIOR}
    p.update(FIXED)
    return p


# ------------------------------------------------------------------ geometry helpers

def _long_axis(poly):
    """Unit vector along the polygon's long side, and its centroid."""
    c = np.array(poly.minimum_rotated_rectangle.exterior.coords)[:4]
    e1, e2 = c[1] - c[0], c[2] - c[1]
    a = e1 if np.linalg.norm(e1) >= np.linalg.norm(e2) else e2
    return a / np.linalg.norm(a), np.array(poly.centroid.coords[0])


def _chord(poly, p, d, reach):
    """Part of the line through p with direction d that lies inside poly (one piece only), or None."""
    line = LineString([p - reach * d, p + reach * d])
    g = line.intersection(poly)
    if g.geom_type != "LineString" or g.length < 1:
        return None
    return g


def _boundary_angle_ok(poly, chord, min_deg=35):
    """Both ends of the cut meet the block's edge at no less than min_deg."""
    ring = poly.exterior
    cc = np.array(chord.coords)
    for end, nxt in ((cc[0], cc[1]), (cc[-1], cc[-2])):
        s = ring.project(Point(end))
        a = np.array(ring.interpolate(max(s - 2, 0)).coords[0])
        b = np.array(ring.interpolate(min(s + 2, ring.length)).coords[0])
        t, u = b - a, nxt - end
        if np.linalg.norm(t) < 1e-6:
            return False
        ang = math.degrees(math.acos(min(1, abs(t @ u) / (np.linalg.norm(t) * np.linalg.norm(u)))))
        if ang < min_deg:
            return False
    return True


def _near_corner(poly, chord, gap):
    """True if a cut ends within `gap` of an existing corner of the block (would make a tiny segment)."""
    c = np.array(poly.exterior.coords)[:-1]
    prev, nxt = c - np.roll(c, 1, axis=0), np.roll(c, -1, axis=0) - c
    cosang = np.einsum("ij,ij->i", prev, nxt) / (np.linalg.norm(prev, axis=1) * np.linalg.norm(nxt, axis=1) + 1e-9)
    corners = c[cosang < math.cos(math.radians(30))]     # real corners only, not the vertices of a wiggle
    if len(corners) == 0:
        return False
    for end in (chord.coords[0], chord.coords[-1]):
        if np.min(np.linalg.norm(corners - np.array(end), axis=1)) < gap:
            return True
    return False


def _bend(chord, amount, rng):
    """Curve a cut sideways by up to `amount` x its length, keeping its ends fixed."""
    if amount <= 0:
        return chord
    a, b = np.array(chord.coords[0]), np.array(chord.coords[-1])
    L = np.linalg.norm(b - a)
    n = np.array([-(b - a)[1], (b - a)[0]]) / L
    off = rng.uniform(-amount, amount) * L
    pts = [a + t * (b - a) + n * off * math.sin(math.pi * t) for t in np.linspace(0, 1, 9)]
    return LineString(pts)


def _wiggle(line, amp, rng, step=10.0):
    """Small side-to-side wander (amplitude `amp` m, wavelength 80-250 m); the ends stay where they are."""
    if amp <= 0 or line.length < 30:
        return line
    lam, ph = rng.uniform(80, 250), rng.uniform(0, 2 * math.pi)
    n = max(3, int(line.length / step))
    pts = []
    for k in range(n + 1):
        s_ = line.length * k / n
        q = np.array(line.interpolate(s_).coords[0])
        q2 = np.array(line.interpolate(min(s_ + 1, line.length)).coords[0])
        q1 = np.array(line.interpolate(max(s_ - 1, 0)).coords[0])
        t = (q2 - q1) / (np.linalg.norm(q2 - q1) + 1e-9)
        taper = min(1.0, s_ / 20, (line.length - s_) / 20)
        pts.append(q + np.array([-t[1], t[0]]) * amp * taper * math.sin(2 * math.pi * s_ / lam + ph))
    return LineString(pts)


def _kink(chord, rng):
    """A cut with one bend: its middle pushed sideways by 10-30% of its length."""
    a, b = np.array(chord.coords[0]), np.array(chord.coords[-1])
    L = np.linalg.norm(b - a)
    n = np.array([-(b - a)[1], (b - a)[0]]) / L
    m = a + rng.uniform(0.35, 0.65) * (b - a) + n * rng.uniform(0.1, 0.3) * L * rng.choice([-1, 1])
    return LineString([a, m, b])


def _add_voids(rng, G, p, region):
    """Areas without streets (parks, campuses, water, rail yards). Main roads pass through; others end there."""
    covered, goal = None, p["void_fraction"] * region.area
    for _ in range(30):
        have = 0.0 if covered is None else covered.intersection(region).area
        if have >= goal:
            break
        area = min(math.exp(rng.uniform(*np.log(p["void_area_m2"]))), max(goal - have, 3e4) * 1.5)
        aspect = rng.uniform(1, 3)
        rx, ry = math.sqrt(area * aspect / math.pi), math.sqrt(area / (aspect * math.pi))
        cx, cy = (rng.uniform(b0, b1) for b0, b1 in zip(region.bounds[:2], region.bounds[2:]))
        void = affinity.rotate(affinity.scale(Point(cx, cy).buffer(1, 16), rx, ry), rng.uniform(0, 180))
        covered = void if covered is None else covered.union(void)
        G.remove_edges_from([(u, v) for u, v, d in G.edges(data=True)
                             if d["cls"] != "arterial" and void.contains(d["geometry"].interpolate(0.5, True))])
    G.remove_nodes_from([n_ for n_ in list(G.nodes) if G.degree(n_) == 0])


def _add_barriers(rng, G, p, region):
    """Rail lines, rivers, canals: long strips across the map. Roads crossing them are removed except main
    roads and a few bridges, so trips must detour to a crossing (the main cause of long real detours)."""
    R = math.sqrt(2) * math.sqrt(region.area) / 2 + 200
    for _ in range(int(p["n_barriers"])):
        ang = rng.uniform(0, math.pi)
        d = np.array([math.cos(ang), math.sin(ang)])
        n = np.array([-d[1], d[0]])
        c = n * rng.uniform(-0.35, 0.35) * math.sqrt(region.area)
        axis = _wiggle(LineString([c - R * d, c + R * d]), rng.uniform(0, 30), rng, step=25)
        strip = axis.buffer(p["barrier_width_m"] / 2)
        crossing = [(u, v) for u, v, dd in G.edges(data=True) if dd["geometry"].intersects(strip)]
        keep = {e for e in crossing if G.edges[e]["cls"] == "arterial"}
        others = [e for e in crossing if e not in keep]
        for i in rng.permutation(len(others))[:int(p["barrier_crossings"])]:
            keep.add(others[i])
        G.remove_edges_from([e for e in crossing if e not in keep])
    G.remove_nodes_from([n_ for n_ in list(G.nodes) if G.degree(n_) == 0])


def _extend(line, d=1.0):
    """Lengthen a line slightly at both ends, so splitting and noding never miss by a rounding error."""
    c = np.array(line.coords)
    u0 = (c[0] - c[1]) / np.linalg.norm(c[0] - c[1])
    u1 = (c[-1] - c[-2]) / np.linalg.norm(c[-1] - c[-2])
    return LineString([c[0] + d * u0, *c[1:-1], c[-1] + d * u1])


def _pieces(poly, line):
    return [g for g in split(poly, _extend(line, 2.0)).geoms if g.geom_type == "Polygon"]


def _ok_piece(g, min_area):
    return g.area >= min_area and 2 * g.area / g.length >= 18      # width ≈ 2·area/perimeter


# ------------------------------------------------------------------ the generator

def _road_class(area, p):
    if area > p["arterial_area_m2"]:
        return "arterial"
    if area > p["collector_area_m2"]:
        return "collector"
    return "local"


def _district_style(rng, p):
    k = 6.0
    o = float(rng.beta(p["organic_mean"] * k + 0.5, (1 - p["organic_mean"]) * k + 0.5))
    return {
        "o": o,
        "jitter_deg": 2 + 28 * o,
        "offset": 0.05 + 0.2 * o,          # cut position along the long side: 0.5 ± offset
        "p_cross": p["p_cross_max"] * (1 - o),
        "curve": 0.02 + 0.08 * o,
        "p_kink": p["p_kink_max"] * o,
        "min_angle": 35 - 15 * o,
        "target": p["block_area_m2"] * float(rng.lognormal(0, p["block_area_sigma"])),
    }


def _split_block(rng, poly, style, p, roads, leaves, depth=0):
    if style is None and poly.area <= p["district_area_m2"]:
        style = _district_style(rng, p)
    target = style["target"] if style else p["block_area_m2"]
    if poly.area <= target * float(rng.lognormal(0, 0.25)) or depth > 40:
        leaves.append((poly, style))
        return
    st = style or {"jitter_deg": 2, "offset": 0.1, "p_cross": 0.5, "curve": 0.0, "p_kink": 0.0, "min_angle": 35}
    cls = _road_class(poly.area, p)
    a, c = _long_axis(poly)
    reach = 2 * math.sqrt(poly.area) + poly.length
    min_piece = 0.3 * target
    for _ in range(8):
        t = rng.uniform(-st["offset"], st["offset"])
        span = np.ptp(np.array(poly.exterior.coords) @ a)
        p0 = c + t * span * a
        ang = math.radians(90 + rng.normal(0, st["jitter_deg"]))
        d = np.array([a[0] * math.cos(ang) - a[1] * math.sin(ang), a[0] * math.sin(ang) + a[1] * math.cos(ang)])
        ch = _chord(poly, p0, d, reach)
        if ch is None or _near_corner(poly, ch, 15) or not _boundary_angle_ok(poly, ch, st["min_angle"]):
            continue
        cross = cls != "arterial" and rng.random() < st["p_cross"]
        if cross:                         # a second cut along the long side, through the same point: a 4-way
            ch2 = _chord(poly, p0, np.array([-d[1], d[0]]), reach)
            if ch2 is None or _near_corner(poly, ch2, 15) or not _boundary_angle_ok(poly, ch2, st["min_angle"]):
                cross = False
        if cls != "local":
            cut = _wiggle(ch, p["wiggle_m"] * 0.5, rng)
        elif not cross and rng.random() < st["p_kink"]:
            cut = _wiggle(_kink(ch, rng), p["wiggle_m"], rng)
        else:
            cut = _wiggle(_bend(ch, rng.uniform(0, st["curve"]), rng), p["wiggle_m"], rng)
        parts = _pieces(poly, cut)
        if len(parts) != 2 or not all(_ok_piece(g, min_piece) for g in parts):
            continue
        new = [(cut, cls)]
        if cross:
            parts2 = [q for g in parts for q in _pieces(g, ch2)]
            if len(parts2) == 4 and all(_ok_piece(g, min_piece) for g in parts2):
                parts, new = parts2, new + [(ch2, cls)]
        if cross and rng.random() < p["p_star"]:      # a diagonal from the 4-way: a 5-way junction
            diag = (d + a * rng.choice([-1, 1])) / math.sqrt(2)
            ray = LineString([p0, p0 + reach * diag]).intersection(poly)
            if ray.geom_type == "LineString" and ray.length > 30:
                new.append((ray, cls))
        roads += new
        for g in parts:
            _split_block(rng, g, style, p, roads, leaves, depth + 1)
        return
    leaves.append((poly, style))          # no acceptable cut: keep as a final block


def _add_stubs(rng, leaves, p, roads):
    """Dead-end lanes: from the middle part of a block edge, straight in, 35-70% of the way across."""
    for poly, _ in leaves:
        n = sum(int(rng.random() < p["p_stub"] * w) for w in (1.0, 0.6, 0.3))
        ring = np.array(poly.exterior.coords)
        edges = [(ring[i], ring[i + 1]) for i in range(len(ring) - 1) if np.linalg.norm(ring[i + 1] - ring[i]) >= 50]
        for _ in range(n):
            if not edges:
                break
            a, b = edges[rng.integers(len(edges))]
            q = a + rng.uniform(0.3, 0.7) * (b - a)
            nrm = np.array([-(b - a)[1], (b - a)[0]]) / np.linalg.norm(b - a)
            if not poly.contains(Point(q + 2 * nrm)):
                nrm = -nrm
            ch = _chord(poly, q + 0.5 * nrm, nrm, 2 * math.sqrt(poly.area) + poly.length)
            if ch is None:
                continue
            far = max(ch.coords, key=lambda c_: np.linalg.norm(np.array(c_) - q))
            L = np.linalg.norm(np.array(far) - q) * rng.uniform(0.35, 0.7)
            if L >= 20:
                roads.append((LineString([q, q + L * nrm]), "local"))


def _graph_from_roads(roads, snap_m):
    """Node all roads at their crossings and build the junction graph, then merge close junctions."""
    merged = unary_union([_extend(r, 0.5) for r, _ in roads])
    lines = list(merged.geoms) if hasattr(merged, "geoms") else [merged]
    rank = {"arterial": 2, "collector": 1, "local": 0}
    from shapely.strtree import STRtree
    tree = STRtree([r for r, _ in roads])
    G = nx.Graph()
    key = lambda xy: (round(xy[0], 2), round(xy[1], 2))
    for ln in lines:
        if ln.length < 1.5:             # the overshoot of the 0.5 m extension
            continue
        a, b = key(ln.coords[0]), key(ln.coords[-1])
        if a == b:
            continue
        mid = ln.interpolate(0.5, normalized=True)
        cand = [i for i in tree.query(mid.buffer(0.1), predicate="intersects")]   # the line itself, not its box
        cls = max((roads[i][1] for i in cand), key=lambda c_: rank[c_], default="local")
        for n in (a, b):
            G.add_node(n, x=n[0], y=n[1])
        if not G.has_edge(a, b) or G.edges[a, b]["length"] > ln.length:
            G.add_edge(a, b, geometry=ln, length=ln.length, cls=cls, highway=CLASS_HIGHWAY[cls])
    # Overshoot leftovers: dead ends shorter than 1.5 m from a junction.
    G.remove_edges_from([(u, v) for u, v in list(G.edges)
                         if G.edges[u, v]["length"] < 1.5 and min(G.degree(u), G.degree(v)) == 1])
    G.remove_nodes_from([n for n in list(G.nodes) if G.degree(n) == 0])
    return _snap(G, snap_m)


def _snap(G, snap_m):
    """Merge junctions closer than snap_m into one (at their mean position)."""
    from scipy.spatial import cKDTree
    nodes = list(G.nodes)
    xy = np.array([(G.nodes[n]["x"], G.nodes[n]["y"]) for n in nodes])
    uf = list(range(len(nodes)))

    def find(i):
        while uf[i] != i:
            uf[i] = uf[uf[i]]
            i = uf[i]
        return i
    for i, j in cKDTree(xy).query_pairs(snap_m):
        uf[find(i)] = find(j)
    groups = {}
    for i in range(len(nodes)):
        groups.setdefault(find(i), []).append(i)
    target = {}
    for g in groups.values():
        c = xy[g].mean(axis=0)
        for i in g:
            target[nodes[i]] = (round(c[0], 2), round(c[1], 2))
    H = nx.Graph()
    for n, t in target.items():
        H.add_node(t, x=t[0], y=t[1])
    for u, v, d in G.edges(data=True):
        a, b = target[u], target[v]
        if a == b:
            continue
        c = list(d["geometry"].coords)
        if math.dist(c[0], (G.nodes[u]["x"], G.nodes[u]["y"])) > math.dist(c[-1], (G.nodes[u]["x"], G.nodes[u]["y"])):
            c.reverse()
        c[0], c[-1] = a, b
        ln = LineString(c)
        if not H.has_edge(a, b) or H.edges[a, b]["length"] > ln.length:
            H.add_edge(a, b, **{**d, "geometry": ln, "length": ln.length})
    return H


def _delete_roads(rng, G, p):
    """Remove a share of local roads whose ends both keep 3+ roads, keeping the network connected."""
    for u, v in list(G.edges):
        if (G.has_edge(u, v) and G.edges[u, v]["cls"] == "local" and rng.random() < p["p_delete"]
                and G.degree(u) >= 3 and G.degree(v) >= 3):
            d = G.edges[u, v]
            G.remove_edge(u, v)
            if not nx.has_path(G, u, v):
                G.add_edge(u, v, **d)


def build_city(rng, p):
    """Full network (larger than the map) and the map region. Nodes have x/y, edges geometry/length/cls."""
    A = p["area_m"]
    D = 1.5 * A + 300                     # big enough that the rotated network still covers the map square
    roads, leaves = [], []
    _split_block(rng, box(-D / 2, -D / 2, D / 2, D / 2), None, p, roads, leaves)
    _add_stubs(rng, leaves, p, roads)
    roads = [(affinity.rotate(r, p["rotation_deg"], origin=(0, 0)), c) for r, c in roads]
    region = box(-A / 2, -A / 2, A / 2, A / 2)
    G = _graph_from_roads(roads, p["snap_m"])
    _add_voids(rng, G, p, region)
    _add_barriers(rng, G, p, region)
    G = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    _delete_roads(rng, G, p)
    return G, region


def show(seed):
    import matplotlib
    import matplotlib.pyplot as plt
    rng = np.random.default_rng(seed)
    p = sample_city_params(rng)
    G, region = build_city(rng, p)
    fig, ax = plt.subplots(figsize=(8, 8))
    lw = {"arterial": 3, "collector": 2, "local": 1}
    for u, v, d in G.edges(data=True):
        x, y = d["geometry"].xy
        ax.plot(x, y, color="#f47230", lw=lw[d["cls"]])
    x, y = region.exterior.xy
    ax.plot(x, y, "--", color="#666666")
    ax.set_aspect("equal")
    ax.set_title(f"citygen seed {seed}: block {p['block_area_m2']:.0f} m², organic {p['organic_mean']:.2f}")
    out = f"citygen_seed{seed}.png"
    fig.savefig(out, dpi=80)
    print(out)


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--show", action="store_true")
    a = ap.parse_args()
    if a.show:
        show(a.seed)
