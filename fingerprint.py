#!/usr/bin/env python3
"""Map fingerprint: about 15 numbers that describe the layout of a road network.

The same code measures generated maps and real OpenStreetMap pieces, so the two can be compared.

Every map is first put in one common form (`canonical`):
- an undirected simple graph, nodes with x/y in metres, edges with a shapely `geometry` and `length`;
- bend points removed (`contract`), so every segment runs junction to junction (or to a dead end).

A fingerprint is measured inside a `region` polygon. Junction arm counts come from the whole graph, so a road
that leaves the region is still counted as an arm, and cutting a patch out of a city creates no fake dead ends.
"""

import math

import networkx as nx
import numpy as np
from shapely.geometry import LineString, MultiPoint, Point
from shapely.ops import polygonize, unary_union

# Compared features, in report order. LOG_FEATURES are compared on a log10 scale (they are positive and skewed).
FEATURES = [
    "junction_density_km2",  # junctions (3+ arms) per km²
    "deadend_share",         # dead ends / (dead ends + junctions)
    "share_3way",            # among junctions
    "share_4way",
    "share_5plus",
    "seg_len_median_m",      # junction-to-junction segment length
    "seg_len_spread",        # std of log(segment length)
    "seg_straightness",      # median straight-line distance / road length per segment (1 = straight)
    "angle_near90",          # share of angles between neighbouring arms within 90 ± 15°
    "angle_sharp",           # share of those angles below 45°
    "block_area_median_m2",  # blocks = areas enclosed by roads
    "block_triangle_share",  # blocks with 3 corners
    "block_quad_share",      # blocks with 4 corners
    "meshedness",            # (E − V + 1) / (2V − 5): 0 = tree, 1 = fully triangulated
    "detour_median",         # route length / straight-line distance, node pairs 300 m+ apart
]
LOG_FEATURES = {"junction_density_km2", "seg_len_median_m", "block_area_median_m2"}

MIN_JUNCTIONS = 8          # patches with fewer junctions (fields, water) are skipped
MIN_BLOCKS = 3
MIN_BLOCK_AREA_M2 = 1000   # smaller "blocks" are artefacts
MIN_BLOCK_WIDTH_M = 20     # thinner ones (width ≈ 2·area/perimeter) are the strip between two carriageways
SAME_ARM_DEG = 20          # arms leaving a junction this close in direction are one road (two carriageways)
CORNER_TURN_DEG = 30       # a polygon vertex that turns more than this counts as a corner
ARM_PROBE_M = 15           # an arm's direction is read this far along the road
MAIN_ROADS = {"motorway", "trunk", "primary", "motorway_link", "trunk_link", "primary_link"}
SECONDARY_ROADS = {"secondary", "tertiary", "secondary_link", "tertiary_link"}


# ------------------------------------------------------------------ common form

def _xy(G, n):
    return G.nodes[n]["x"], G.nodes[n]["y"]


def oriented(G, u, v):
    """Edge u-v's geometry, running from u to v."""
    g = G.edges[u, v]["geometry"]
    c = list(g.coords)
    if math.dist(c[0], _xy(G, u)) > math.dist(c[-1], _xy(G, u)):
        c.reverse()
    return LineString(c)


def contract(G):
    """Remove bend points: every node with exactly 2 roads is merged into one longer segment."""
    G = G.copy()
    for n in list(G.nodes):
        if n not in G or G.degree(n) != 2:
            continue
        a, b = list(G.neighbors(n))
        if G.has_edge(a, b):        # merging would create a double road; keep the node
            continue
        g1, g2 = oriented(G, a, n), oriented(G, n, b)
        line = LineString(list(g1.coords) + list(g2.coords)[1:])
        hw = max((G.edges[a, n], G.edges[n, b]), key=lambda d: d["length"]).get("highway")
        G.remove_node(n)
        G.add_edge(a, b, geometry=line, length=line.length, highway=hw)
    return G


def canonical_synthetic(G, pos):
    """scenario_gen.build_graph output -> (common graph, region). Region = hull of the non-stub nodes."""
    H = nx.Graph()
    for n in G.nodes:
        H.add_node(n, x=float(pos[n][0]), y=float(pos[n][1]))
    for u, v in G.edges:
        line = LineString([tuple(pos[u]), tuple(pos[v])])
        H.add_edge(u, v, geometry=line, length=line.length, highway=None)
    inner = [tuple(pos[n]) for n in G.nodes if not G.nodes[n].get("stub")]
    return contract(H), MultiPoint(inner).convex_hull.buffer(1.0)


def canonical_osm(Gm):
    """Projected, consolidated, undirected osmnx graph -> common graph (whole city; cut regions later)."""
    H = nx.Graph()
    for n, d in Gm.nodes(data=True):
        H.add_node(n, x=float(d["x"]), y=float(d["y"]))
    for u, v, d in Gm.edges(data=True):
        if u == v:
            continue
        g = d.get("geometry")
        if g is None:
            g = LineString([_xy(H, u), _xy(H, v)])
        if H.has_edge(u, v) and H.edges[u, v]["length"] <= g.length:
            continue                # parallel roads between the same two junctions: keep the shorter
        hw = d.get("highway")
        if isinstance(hw, list):
            hw = hw[0]
        H.add_edge(u, v, geometry=g, length=g.length, highway=hw)
    H.remove_nodes_from([n for n in list(H.nodes) if H.degree(n) == 0])
    return contract(H)


# ------------------------------------------------------------------ measures

def _bearing_out(G, n, v):
    line = oriented(G, n, v)
    p = line.interpolate(min(ARM_PROBE_M, line.length))
    x, y = _xy(G, n)
    return math.atan2(p.y - y, p.x - x)


def arm_bearings(G, n):
    """Directions of a node's roads, with near-parallel arms (two carriageways of one road) merged."""
    b = sorted(_bearing_out(G, n, v) for v in G.neighbors(n))
    if len(b) < 2:
        return b
    tol = math.radians(SAME_ARM_DEG)
    # Start a group after the widest gap, so groups never wrap around ±180°.
    gaps = [(b[(i + 1) % len(b)] - b[i]) % (2 * math.pi) for i in range(len(b))]
    start = (int(np.argmax(gaps)) + 1) % len(b)
    b = b[start:] + [x + 2 * math.pi for x in b[:start]]
    groups = [[b[0]]]
    for x in b[1:]:
        if x - groups[-1][-1] <= tol:
            groups[-1].append(x)
        else:
            groups.append([x])
    return [float(np.mean(g)) for g in groups]


def _corners(poly):
    c = np.array(poly.exterior.coords)[:-1]
    if len(c) < 3:
        return len(c)
    k = 0
    for i in range(len(c)):
        a, b = c[i] - c[i - 1], c[(i + 1) % len(c)] - c[i]
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if na < 1e-6 or nb < 1e-6:
            continue
        turn = math.degrees(math.acos(np.clip(a @ b / (na * nb), -1, 1)))
        k += turn > CORNER_TURN_DEG
    return k


def fingerprint(G, region, rng, n_pairs=150):
    """Measures of the common-form graph G inside `region`. None if the region holds too little road."""
    inside = {n for n in G.nodes if region.contains(Point(_xy(G, n)))}
    arms = {n: arm_bearings(G, n) for n in inside}
    deg = {n: len(a) for n, a in arms.items()}
    junctions = [n for n in inside if deg[n] >= 3]
    deadends = [n for n in inside if deg[n] == 1]
    if len(junctions) < MIN_JUNCTIONS:
        return None
    sub = G.subgraph(inside)
    edges = list(sub.edges)
    f = {}
    f["junction_density_km2"] = len(junctions) / (region.area / 1e6)
    f["deadend_share"] = len(deadends) / (len(deadends) + len(junctions))
    k = np.array([deg[n] for n in junctions])
    f["share_3way"] = float(np.mean(k == 3))
    f["share_4way"] = float(np.mean(k == 4))
    f["share_5plus"] = float(np.mean(k >= 5))

    lengths = np.array([sub.edges[e]["length"] for e in edges])
    chords = np.array([math.dist(_xy(G, u), _xy(G, v)) for u, v in edges])
    f["seg_len_median_m"] = float(np.median(lengths))
    f["seg_len_spread"] = float(np.std(np.log(lengths)))
    f["seg_straightness"] = float(np.median(np.minimum(chords / lengths, 1.0)))

    gaps = []
    for n in junctions:
        b = arms[n]
        gaps += [math.degrees((b[(i + 1) % len(b)] - b[i]) % (2 * math.pi)) for i in range(len(b))]
    gaps = np.array(gaps)
    f["angle_near90"] = float(np.mean(np.abs(gaps - 90) <= 15))
    f["angle_sharp"] = float(np.mean(gaps < 45))

    blocks = [p for p in polygonize(unary_union([sub.edges[e]["geometry"] for e in edges]))
              if p.area >= MIN_BLOCK_AREA_M2 and 2 * p.area / p.length >= MIN_BLOCK_WIDTH_M]
    if len(blocks) < MIN_BLOCKS:
        return None
    corners = np.array([_corners(p.simplify(5.0)) for p in blocks])
    f["block_area_median_m2"] = float(np.median([p.area for p in blocks]))
    f["block_triangle_share"] = float(np.mean(corners == 3))
    f["block_quad_share"] = float(np.mean(corners == 4))

    V, E = sub.number_of_nodes(), sub.number_of_edges()
    f["meshedness"] = (E - V + 1) / (2 * V - 5) if V > 3 else float("nan")

    comp = sub.subgraph(max(nx.connected_components(sub), key=len))
    nodes = list(comp.nodes)
    xy = np.array([_xy(G, n) for n in nodes])
    ratios = []
    for _ in range(n_pairs * 5):
        i, j = rng.integers(len(nodes), size=2)
        d = float(np.linalg.norm(xy[i] - xy[j]))
        if d < 300:
            continue
        ratios.append(nx.shortest_path_length(comp, nodes[i], nodes[j], weight="length") / d)
        if len(ratios) >= n_pairs:
            break
    f["detour_median"] = float(np.median(ratios)) if ratios else float("nan")

    # Real maps only: road class shares by length (not compared; generated maps have no classes yet).
    hw = [sub.edges[e].get("highway") for e in edges]
    if any(hw):
        tot = lengths.sum()
        f["main_road_share"] = float(sum(L for L, h in zip(lengths, hw) if h in MAIN_ROADS) / tot)
        f["secondary_road_share"] = float(sum(L for L, h in zip(lengths, hw) if h in SECONDARY_ROADS) / tot)
    f["n_junctions"] = len(junctions)
    f["n_blocks"] = len(blocks)
    return f
