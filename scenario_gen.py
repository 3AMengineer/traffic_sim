#!/usr/bin/env python3
"""Random traffic scenario generator for SUMO.

Each scenario is a random but valid road network with lane-less roads,
left-hand traffic, signals, roundabouts and unsignalised junctions,
plus Poisson-arriving vehicles whose trips follow a randomized gravity model.

    python3 scenario_gen.py --seed 1                  # one scenario
    python3 scenario_gen.py --seed 1 --count 5 --run  # five, each test-run in SUMO

Every random choice comes from one seed, and all sampled values are saved in
params.json, so any scenario can be rebuilt exactly.
"""

import argparse
import json
import math
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import networkx as nx
import numpy as np
from scipy.spatial import ConvexHull, Delaunay

ROAD_WIDTH_PER_DIRECTION = 10.0   # m: 20 m road = 10 m each way, lane-less
RING_WIDTH = 8.0                  # m: roundabout carriageway
LATERAL_RESOLUTION = 0.8          # m: SUMO sublane width (enables lane-less driving)
STEP_LENGTH = 0.5                 # s: the sublane model needs < 1 s; following gaps are kept >= this

# Base vehicle types. Sizes are typical values; behaviour is randomized per scenario.
VEHICLE_TYPES = {
    "car":        dict(vClass="passenger",  length=4.4,  width=1.8, minGap=1.5, accel=2.6, decel=4.5, maxSpeed=16.7, tau=1.2),
    "twowheeler": dict(vClass="motorcycle", length=2.0,  width=0.7, minGap=0.8, accel=3.0, decel=5.0, maxSpeed=16.7, tau=1.0),
    "auto":       dict(vClass="passenger",  length=2.8,  width=1.4, minGap=1.0, accel=1.5, decel=4.0, maxSpeed=13.9, tau=1.1),
    "bus":        dict(vClass="bus",        length=11.0, width=2.5, minGap=2.0, accel=1.2, decel=4.0, maxSpeed=13.9, tau=1.4),
    "truck":      dict(vClass="truck",      length=8.0,  width=2.4, minGap=2.0, accel=1.0, decel=4.0, maxSpeed=13.9, tau=1.4),
}
# Average mix used as the Dirichlet centre. An assumption until replaced by counts.
BASE_MIX = {"car": 0.30, "twowheeler": 0.45, "auto": 0.10, "bus": 0.05, "truck": 0.10}


# ------------------------------------------------------------------ parameters

def sample_params(rng):
    """Every scenario-level random choice, drawn once and saved."""
    p = {
        "area_m": float(rng.uniform(800, 1500)),
        "min_spacing_m": float(rng.uniform(120, 200)),
        "p_remove_edge": float(rng.uniform(0.10, 0.35)),
        "p_signal": float(rng.uniform(0.2, 0.5)),
        "p_roundabout": float(rng.uniform(0.05, 0.2)),
        "roundabout_radius_m": float(rng.uniform(20, 35)),   # 20 m roads need a large ring
        "roundabout_min_arm_gap_deg": 60,                   # arms closer than this merge into one blob
        "stub_length_m": 120.0,
        "speed_limits_kmh": [40, 50, 60],
        "weight_sigma": float(rng.uniform(0.5, 1.2)),        # spread of node attractiveness
        "boundary_weight_factor": float(rng.uniform(1.0, 3.0)),
        "gravity_beta_per_km": float(rng.uniform(0.5, 2.0)),
        "mix_concentration": float(rng.uniform(10, 40)),     # Dirichlet: higher = closer to BASE_MIX
        "route_random_factor": float(rng.uniform(1.2, 2.0)),
        "cycle_s_range": [60, 180],
        "min_green_s": 6,
        "min_gap_lat_m": float(rng.uniform(0.2, 0.6)),
        "driver_sigma": float(rng.uniform(0.3, 0.7)),
    }
    alpha = p["mix_concentration"] * np.array(list(BASE_MIX.values()))
    p["vehicle_mix"] = dict(zip(BASE_MIX, map(float, rng.dirichlet(alpha))))
    # Following time gap per type: lognormal around the base value.
    # Kept >= the time step: the default car-following model is only collision-free when tau >= step.
    p["tau_s"] = {k: float(max(STEP_LENGTH, v["tau"] * rng.lognormal(0, 0.2))) for k, v in VEHICLE_TYPES.items()}
    return p


# --------------------------------------------------------------------- network

def poisson_disk(rng, size, r, tries=30000):
    """Random points no closer than r to each other (dart throwing)."""
    pts = []
    for _ in range(tries):
        q = rng.uniform(0, size, 2)
        if all((q[0] - a) ** 2 + (q[1] - b) ** 2 >= r * r for a, b in pts):
            pts.append(q)
    return np.array(pts)


def angle_ok(G, pos, u, v, min_deg=25):
    """True if road u-v doesn't make too sharp an angle with u's other roads."""
    a = math.atan2(*(pos[v] - pos[u])[::-1])
    for w in G.neighbors(u):
        if w == v:
            continue
        b = math.atan2(*(pos[w] - pos[u])[::-1])
        d = abs((a - b + math.pi) % (2 * math.pi) - math.pi)
        if math.degrees(d) < min_deg:
            return False
    return True


def build_graph(rng, p):
    pts = poisson_disk(rng, p["area_m"], p["min_spacing_m"])
    pos = {i: pts[i] for i in range(len(pts))}
    tri = Delaunay(pts)
    G = nx.Graph()
    G.add_nodes_from(pos)
    max_len = 2.2 * p["min_spacing_m"]
    for s in tri.simplices:
        for i in range(3):
            u, v = int(s[i]), int(s[(i + 1) % 3])
            L = float(np.linalg.norm(pos[u] - pos[v]))
            if L <= max_len:
                G.add_edge(u, v, length=L)

    def removable(u, v):
        G.remove_edge(u, v)
        ok = nx.is_connected(G)
        if not ok:
            G.add_edge(u, v, length=float(np.linalg.norm(pos[u] - pos[v])))
        return ok

    # Sharp angles: drop the longer road of each too-narrow pair.
    for u, v in sorted(G.edges, key=lambda e: -G.edges[e]["length"]):
        if G.has_edge(u, v) and not (angle_ok(G, pos, u, v) and angle_ok(G, pos, v, u)):
            removable(u, v)
    # At most 4 arms per junction: drop the longest extra roads.
    for n in list(G.nodes):
        for v in sorted(G.neighbors(n), key=lambda w: -G.edges[n, w]["length"]):
            if G.degree(n) <= 4:
                break
            removable(n, v)
    # Random thinning, keeping the network connected and avoiding new dead ends.
    for u, v in list(G.edges):
        if rng.random() < p["p_remove_edge"] and G.degree(u) > 2 and G.degree(v) > 2:
            removable(u, v)

    G = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    # Entry/exit stubs on the outer boundary.
    nodes = list(G.nodes)
    hull = ConvexHull(np.array([pos[n] for n in nodes]))
    centre = np.mean([pos[n] for n in nodes], axis=0)
    for k, idx in enumerate(hull.vertices):
        n = nodes[idx]
        d = pos[n] - centre
        sid = f"s{k}"
        pos[sid] = pos[n] + p["stub_length_m"] * d / np.linalg.norm(d)
        G.add_node(sid, stub=True)
        G.add_edge(n, sid, length=p["stub_length_m"])
    return G, pos


def assign_junctions(rng, G, pos, p):
    """signal / roundabout / unsignalised for each junction with 3+ arms."""
    kind = {}
    R = p["roundabout_radius_m"]
    for n in G.nodes:
        if G.degree(n) < 3 or G.nodes[n].get("stub"):
            kind[n] = "plain"
            continue
        r = rng.random()
        room = all(G.edges[n, v]["length"] > R + 50 for v in G.neighbors(n))
        angs = sorted(math.atan2(*(pos[v] - pos[n])[::-1]) for v in G.neighbors(n))
        gaps = np.diff(angs + [angs[0] + 2 * math.pi])
        spread = math.degrees(gaps.min()) >= p["roundabout_min_arm_gap_deg"]
        no_rb_neighbour = all(kind.get(v) != "roundabout" for v in G.neighbors(n))
        if r < p["p_roundabout"] and room and spread and no_rb_neighbour:
            kind[n] = "roundabout"
        elif r < p["p_roundabout"] + p["p_signal"]:
            kind[n] = "signal"
        else:
            kind[n] = "unsignalised"
    return kind


def write_plain_xml(G, pos, kind, rng, p, out):
    """Nodes and edges in SUMO's plain XML, roundabouts expanded into rings."""
    R = p["roundabout_radius_m"]
    nodes = ET.Element("nodes")
    edges = ET.Element("edges")
    ring_node = {}   # (centre, neighbour) -> ring node id

    def nid(n):
        return str(n) if isinstance(n, str) else f"n{n}"

    for n in G.nodes:
        x, y = pos[n]
        if kind[n] == "roundabout":
            arms = sorted(G.neighbors(n), key=lambda v: math.atan2(*(pos[v] - pos[n])[::-1]))
            angs = [math.atan2(*(pos[v] - pos[n])[::-1]) for v in arms]
            for k, (v, a) in enumerate(zip(arms, angs)):
                rid = f"{nid(n)}_r{k}"
                ring_node[(n, v)] = rid
                ET.SubElement(nodes, "node", id=rid, x=f"{x + R * math.cos(a):.2f}",
                              y=f"{y + R * math.sin(a):.2f}", type="priority")
            # Clockwise ring (left-hand traffic): from each arm to the previous angle.
            for k in range(len(arms)):
                a0, a1 = angs[k], angs[k - 1]
                if a1 >= a0:
                    a1 -= 2 * math.pi
                steps = max(2, int(math.degrees(a0 - a1) / 10))
                shape = " ".join(f"{x + R * math.cos(a0 + (a1 - a0) * t / steps):.2f},"
                                 f"{y + R * math.sin(a0 + (a1 - a0) * t / steps):.2f}"
                                 for t in range(steps + 1))
                ET.SubElement(edges, "edge", id=f"{nid(n)}_ring{k}",
                              attrib={"from": ring_node[(n, arms[k])], "to": ring_node[(n, arms[k - 1])]},
                              numLanes="1", width=f"{RING_WIDTH}", speed=f"{25 / 3.6:.2f}", shape=shape)
        else:
            t = {"signal": "traffic_light", "unsignalised": "priority", "plain": "priority"}[kind[n]]
            ET.SubElement(nodes, "node", id=nid(n), x=f"{x:.2f}", y=f"{y:.2f}", type=t)

    def end(n, toward):
        return ring_node[(n, toward)] if kind[n] == "roundabout" else nid(n)

    for u, v in G.edges:
        speed = float(rng.choice(p["speed_limits_kmh"])) / 3.6
        for a, b in ((u, v), (v, u)):
            ET.SubElement(edges, "edge", id=f"{nid(a)}_to_{nid(b)}",
                          attrib={"from": end(a, b), "to": end(b, a)},
                          numLanes="1", width=f"{ROAD_WIDTH_PER_DIRECTION}", speed=f"{speed:.2f}")
    ET.indent(nodes)
    ET.indent(edges)
    ET.ElementTree(nodes).write(out / "net.nod.xml", encoding="utf-8", xml_declaration=True)
    ET.ElementTree(edges).write(out / "net.edg.xml", encoding="utf-8", xml_declaration=True)


def build_net(out):
    subprocess.run([
        "netconvert", "--node-files", "net.nod.xml", "--edge-files", "net.edg.xml",
        "--lefthand", "true", "--roundabouts.guess", "true", "--tls.default-type", "static",
        "--junctions.corner-detail", "5", "--no-turnarounds", "true",
        "--no-turnarounds.except-deadend", "true", "-o", "net.net.xml",
    ], cwd=out, check=True, capture_output=True, text=True)


def randomize_signals(rng, p, out):
    """Give every signal its own random cycle length and green split."""
    path = out / "net.net.xml"
    tree = ET.parse(path)
    plans = {}
    for tl in tree.getroot().iter("tlLogic"):
        phases = tl.findall("phase")
        green = [ph for ph in phases if "y" not in ph.get("state") and any(c in "Gg" for c in ph.get("state"))]
        fixed = sum(float(ph.get("duration")) for ph in phases if ph not in green)
        cycle = float(rng.uniform(*p["cycle_s_range"]))
        g_total = max(cycle - fixed, p["min_green_s"] * len(green))
        split = rng.dirichlet(4 * np.ones(len(green)))
        durs = p["min_green_s"] + (g_total - p["min_green_s"] * len(green)) * split
        for ph, d in zip(green, durs):
            ph.set("duration", str(int(round(d))))
        plans[tl.get("id")] = {"cycle_s": round(fixed + float(np.round(durs).sum()), 1),
                               "greens_s": [int(round(d)) for d in durs]}
    tree.write(path, encoding="utf-8", xml_declaration=True)
    return plans


# ---------------------------------------------------------------------- demand

def nid(n):
    return str(n) if isinstance(n, str) else f"n{n}"


def prepare_od(rng, G, kind, p):
    """Randomized gravity model: origin and destination probabilities, fixed per scenario."""
    od = [n for n in G.nodes if kind[n] != "roundabout"]     # roundabout centres became rings
    weight = rng.lognormal(0, p["weight_sigma"], len(od))
    weight *= np.array([p["boundary_weight_factor"] if G.nodes[n].get("stub") else 1.0 for n in od])
    dist = dict(nx.all_pairs_dijkstra_path_length(G, weight="length"))
    D = np.array([[dist[a][b] / 1000 for b in od] for a in od])
    gravity = weight[None, :] * np.exp(-p["gravity_beta_per_km"] * D)
    np.fill_diagonal(gravity, 0)
    return {"ids": [nid(n) for n in od], "o_prob": weight / weight.sum(),
            "d_prob": gravity / gravity.sum(axis=1, keepdims=True), "weight": weight}


def write_trips(od, p, rate_veh_h, duration, rng, path):
    """Poisson arrivals: N ~ Poisson(rate * T), departure times uniform and sorted."""
    root = ET.Element("routes")
    for name, base in VEHICLE_TYPES.items():
        attrs = {k: str(v) for k, v in base.items() if k != "tau"}
        attrs.update(id=name, tau=f"{p['tau_s'][name]:.2f}", sigma=f"{p['driver_sigma']:.2f}",
                     speedFactor="normc(1,0.1,0.5,1.5)", latAlignment="arbitrary",
                     minGapLat=f"{p['min_gap_lat_m']:.2f}")
        ET.SubElement(root, "vType", attrs)
    n = rng.poisson(rate_veh_h * duration / 3600)
    departs = np.sort(rng.uniform(0, duration, n))
    types = list(p["vehicle_mix"])
    t_prob = np.array(list(p["vehicle_mix"].values()))
    t_prob /= t_prob.sum()
    for i, t in enumerate(departs):
        o = rng.choice(len(od["ids"]), p=od["o_prob"])
        d = rng.choice(len(od["ids"]), p=od["d_prob"][o])
        ET.SubElement(root, "trip", id=f"v{i}", depart=f"{t:.2f}", type=types[rng.choice(len(types), p=t_prob)],
                      fromJunction=od["ids"][o], toJunction=od["ids"][d],
                      departLane="best", departPosLat="random", departSpeed="max")
    ET.indent(root)
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
    return int(n)


def route(cwd, net, trips, routes, seed, random_factor):
    r = subprocess.run([
        "duarouter", "--net-file", net, "--route-files", trips,
        "--junction-taz", "true", "--weights.random-factor", f"{random_factor:.2f}",
        "--ignore-errors", "true", "--seed", str(seed), "--no-step-log", "true",
        "--no-warnings", "true", "-o", routes,
    ], cwd=cwd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-2000:])
    return sum(1 for line in r.stderr.splitlines() if "Error" in line)


def write_config(path, net, routes, end, seed, outputs):
    cfg = ET.Element("configuration")
    inp = ET.SubElement(cfg, "input")
    ET.SubElement(inp, "net-file", value=net)
    ET.SubElement(inp, "route-files", value=routes)
    tm = ET.SubElement(cfg, "time")
    ET.SubElement(tm, "begin", value="0")
    ET.SubElement(tm, "end", value=str(end))
    ET.SubElement(tm, "step-length", value=str(STEP_LENGTH))
    proc = ET.SubElement(cfg, "processing")
    ET.SubElement(proc, "lateral-resolution", value=str(LATERAL_RESOLUTION))
    ET.SubElement(proc, "time-to-teleport", value="300")
    ET.SubElement(cfg, "random_number").append(ET.Element("seed", value=str(seed)))
    out_el = ET.SubElement(cfg, "output")
    for k, v in outputs.items():
        ET.SubElement(out_el, k, value=v)
    rep = ET.SubElement(cfg, "report")
    ET.SubElement(rep, "no-step-log", value="true")
    ET.SubElement(rep, "no-warnings", value="true")
    ET.indent(cfg)
    ET.ElementTree(cfg).write(path, encoding="utf-8", xml_declaration=True)


# -------------------------------------------------------------------- capacity
#
# Capacity = the largest steady demand the network carries without its vehicle
# count growing without bound (queueing stability). Measured, not computed:
# junction types interact too much for a reliable formula.

CALIB_ARRIVAL_S = 1200


def stability_test(out, od, p, rate, seed):
    """Run CALIB_ARRIVAL_S of arrivals at `rate`; report whether the vehicle count levels off."""
    calib = out / "calib"
    calib.mkdir(exist_ok=True)
    rng = np.random.default_rng([seed, 7])          # same random draws at every rate
    loaded = write_trips(od, p, rate, CALIB_ARRIVAL_S, rng, calib / "trips.xml")
    route(calib, "../net.net.xml", "trips.xml", "routes.rou.xml", seed, p["route_random_factor"])
    write_config(calib / "calib.sumocfg", "../net.net.xml", "routes.rou.xml", CALIB_ARRIVAL_S, seed,
                 {"summary-output": "summary.xml", "summary-output.period": "10", "statistic-output": "stats.xml"})
    subprocess.run(["sumo", "-c", "calib.sumocfg"], cwd=calib, check=True, capture_output=True, text=True)
    steps = ET.parse(calib / "summary.xml").getroot().findall("step")
    t = np.array([float(s.get("time")) for s in steps])
    n = np.array([float(s.get("running")) + float(s.get("waiting")) for s in steps])   # in network + queued to enter
    T = CALIB_ARRIVAL_S
    n_mid = n[(t >= 0.45 * T) & (t <= 0.55 * T)].mean()
    n_end = n[t >= 0.9 * T].mean()
    waiting_end = float(steps[-1].get("waiting"))
    teleports = int(ET.parse(calib / "stats.xml").getroot().find("teleports").get("total"))
    stable = (n_end <= 1.2 * n_mid + 5) and (waiting_end <= 0.02 * max(loaded, 1)) and (teleports <= 0.01 * max(loaded, 1))
    return {"rate_veh_h": round(rate, 1), "stable": bool(stable), "n_mid": round(float(n_mid), 1),
            "n_end": round(float(n_end), 1), "waiting_end": waiting_end, "teleports": teleports}


def measure_capacity(out, od, p, seed, start=1000.0, steps=5):
    """Find a stable rate and an unstable one (doubling or halving), then bisect in log space.
    Returns (capacity veh/h = largest stable rate found, log of every test run)."""
    log = []

    def stable(rate):
        log.append(stability_test(out, od, p, rate, seed))
        return log[-1]["stable"]

    rate = start
    if stable(rate):
        lo = rate
        while True:
            rate *= 2
            if rate > 64000:
                raise RuntimeError("no unstable rate below 64000 veh/h")
            if stable(rate):
                lo = rate
            else:
                hi = rate
                break
    else:
        hi = rate
        while True:
            rate /= 2
            if rate < 50:
                raise RuntimeError("unstable even at 50 veh/h")
            if stable(rate):
                lo = rate
                break
            hi = rate
    for _ in range(steps):                     # each step halves the bracket in log space
        mid = math.sqrt(lo * hi)
        lo, hi = (mid, hi) if stable(mid) else (lo, mid)
    return lo, log


def sample_demand_ratio(rng):
    """Demand / capacity: half the scenarios near capacity, where control matters most."""
    regime = rng.choice(["light", "near_capacity", "overloaded"], p=[0.25, 0.5, 0.25])
    lo, hi = {"light": (0.1, 0.6), "near_capacity": (0.6, 1.05), "overloaded": (1.05, 1.5)}[regime]
    return float(rng.uniform(lo, hi)), str(regime)


def run_sumo(out, duration):
    subprocess.run(["sumo", "-c", "scenario.sumocfg"], cwd=out, check=True, capture_output=True, text=True)
    s = ET.parse(out / "stats.xml").getroot()
    veh = s.find("vehicles").attrib
    trip = s.find("vehicleTripStatistics").attrib
    tele = s.find("teleports").attrib
    safety = s.find("safety").attrib
    return {
        "loaded": int(veh["loaded"]), "inserted": int(veh["inserted"]), "still_waiting_to_enter": int(veh["waiting"]),
        "still_running": int(veh["running"]),
        "teleports": int(tele["total"]), "collisions": int(safety["collisions"]), "mean_trip_s": float(trip["duration"]),
        "mean_waiting_s": float(trip["waitingTime"]), "mean_speed_kmh": round(float(trip["speed"]) * 3.6, 1),
        **growth(out / "summary.xml", duration),
    }


def growth(summary_path, T):
    """Vehicles in the network (incl. queued to enter) at the end of arrivals vs the middle."""
    steps = ET.parse(summary_path).getroot().findall("step")
    t = np.array([float(s.get("time")) for s in steps])
    n = np.array([float(s.get("running")) + float(s.get("waiting")) for s in steps])
    n_mid = float(n[(t >= 0.45 * T) & (t <= 0.55 * T)].mean())
    n_end = float(n[(t >= 0.9 * T) & (t <= T)].mean())
    return {"n_mid": round(n_mid, 1), "n_end": round(n_end, 1), "growth_ratio": round(n_end / max(n_mid, 1), 2)}


def preview(G, pos, kind, out, title):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(7, 7))
    for u, v in G.edges:
        ax.plot(*zip(pos[u], pos[v]), color="#888", lw=2.5, zorder=1)
    style = {"signal": ("#d62728", "o", "signal"), "roundabout": ("#2ca02c", "o", "roundabout"),
             "unsignalised": ("#1f77b4", "o", "unsignalised"), "plain": ("#999", ".", "bend / dead end")}
    for k, (c, m, lab) in style.items():
        pts = [pos[n] for n in G.nodes if kind[n] == k and not G.nodes[n].get("stub")]
        if pts:
            ax.scatter(*zip(*pts), c=c, marker=m, s=60, label=lab, zorder=2)
    stubs = [pos[n] for n in G.nodes if G.nodes[n].get("stub")]
    ax.scatter(*zip(*stubs), c="k", marker=">", s=40, label="entry/exit", zorder=2)
    ax.set_aspect("equal")
    ax.legend(loc="upper right", fontsize=8)
    ax.set_title(title, fontsize=10)
    fig.savefig(out / "preview.png", dpi=110, bbox_inches="tight")
    plt.close(fig)


# ------------------------------------------------------------------------ main

def generate(seed, root, duration, run):
    rng = np.random.default_rng(seed)
    out = root / f"scenario_{seed:04d}"
    out.mkdir(parents=True, exist_ok=True)
    p = sample_params(rng)
    G, pos = build_graph(rng, p)
    kind = assign_junctions(rng, G, pos, p)
    write_plain_xml(G, pos, kind, rng, p, out)
    build_net(out)
    signals = randomize_signals(rng, p, out)
    od = prepare_od(rng, G, kind, p)

    capacity, calib_log = measure_capacity(out, od, p, seed)
    ratio, regime = sample_demand_ratio(rng)
    rate = ratio * capacity
    n_veh = write_trips(od, p, rate, duration, rng, out / "trips.xml")
    route_errors = route(out, "net.net.xml", "trips.xml", "routes.rou.xml", seed, p["route_random_factor"])
    write_config(out / "scenario.sumocfg", "net.net.xml", "routes.rou.xml", duration + 1800, seed,
                 {"statistic-output": "stats.xml", "tripinfo-output": "tripinfo.xml",
                  "collision-output": "collisions.xml", "summary-output": "summary.xml",
                  "summary-output.period": "10"})

    counts = {k: sum(1 for n in G.nodes if kind[n] == k and not G.nodes[n].get("stub"))
              for k in ("signal", "roundabout", "unsignalised")}
    summary = {
        "seed": seed, "duration_s": duration, "params": p,
        "network": {"junctions": counts, "entries": sum(1 for n in G.nodes if G.nodes[n].get("stub")),
                    "road_km": round(sum(d["length"] for *_, d in G.edges(data=True)) / 1000, 2)},
        "signals": signals,
        "demand": {"capacity_veh_h": round(capacity, 1), "demand_ratio": round(ratio, 3), "regime": regime,
                   "rate_veh_h": round(rate, 1), "vehicles": n_veh,
                   "od_weights": {i: round(float(w), 3) for i, w in zip(od["ids"], od["weight"])}},
        "capacity_runs": calib_log, "unroutable_trips": route_errors,
    }
    if run:
        summary["sim"] = run_sumo(out, duration)
    preview(G, pos, kind, out, f"seed {seed}: {counts}, x={ratio:.2f} ({regime}), {n_veh} veh/{duration // 60} min")
    (out / "params.json").write_text(json.dumps(summary, indent=2))
    return summary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--seed", type=int, default=1, help="first seed")
    ap.add_argument("--count", type=int, default=1, help="number of scenarios (seeds seed..seed+count-1)")
    ap.add_argument("--duration", type=int, default=3600, help="seconds of vehicle arrivals")
    ap.add_argument("--out", type=Path, default=Path(__file__).parent / "scenarios")
    ap.add_argument("--run", action="store_true", help="test-run each scenario in SUMO and record statistics")
    a = ap.parse_args()
    for s in range(a.seed, a.seed + a.count):
        r = generate(s, a.out, a.duration, a.run)
        n = r["network"]
        line = (f"seed {s}: {n['junctions']}, {n['entries']} entries, {n['road_km']} km road, "
                f"capacity {r['demand']['capacity_veh_h']:.0f}/h, x={r['demand']['demand_ratio']:.2f} "
                f"({r['demand']['regime']}), {r['demand']['vehicles']} vehicles, "
                f"{r['unroutable_trips']} unroutable")
        if "sim" in r:
            m = r["sim"]
            line += (f"\n    sim: inserted {m['inserted']}/{m['loaded']}, waiting to enter {m['still_waiting_to_enter']}, "
                     f"teleports {m['teleports']}, collisions {m['collisions']}, mean trip {m['mean_trip_s']:.0f}s, "
                     f"mean wait {m['mean_waiting_s']:.0f}s, mean speed {m['mean_speed_kmh']} km/h, "
                     f"unfinished {m['still_running'] + m['still_waiting_to_enter']}")
        print(line)


if __name__ == "__main__":
    main()
