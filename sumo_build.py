#!/usr/bin/env python3
"""Shared SUMO network builder: any road graph (real OSM city or citygen map) -> SUMO network.

Input: a graph in fingerprint's common form (nodes x/y in metres; edges `geometry`, `length`, and a road
class: `cls` for citygen, `highway` for OpenStreetMap). Both sources go through this one function, so any
difference between them in simulation comes from the map, not from how it was built.

Per road class (ranges are sampled once per scenario):
- lane-less carriageway width per direction (one wide SUMO lane, vehicles drive side by side via sublanes);
- speed limit;
- vehicle access: buses and trucks only on main roads and collectors.
Junction control from the classes of the roads that meet (signal / priority), probabilities per scenario.

Known gap: real divided roads are two parallel one-way lines in OSM; here every road is two-way.
"""

import math
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np

MAIN = {"motorway", "trunk", "primary", "motorway_link", "trunk_link", "primary_link"}
COLLECTOR = {"secondary", "tertiary", "secondary_link", "tertiary_link"}
RANK = {"main": 2, "collector": 1, "local": 0}


def road_class(d):
    if "cls" in d and d["cls"]:
        return {"arterial": "main", "collector": "collector", "local": "local"}[d["cls"]]
    hw = d.get("highway")
    return "main" if hw in MAIN else "collector" if hw in COLLECTOR else "local"


def sample_build_params(rng):
    return {
        "width_m": {"main": float(rng.uniform(9, 12)), "collector": float(rng.uniform(6, 8)),
                    "local": float(rng.uniform(2.5, 4))},                       # per direction, lane-less
        "speed_kmh": {"main": float(rng.choice([50, 60])), "collector": 40.0, "local": float(rng.choice([20, 30]))},
        # chance of a signal, by the two highest road classes meeting at the junction
        "p_signal": {("main", "main"): float(rng.uniform(0.6, 0.9)),
                     ("main", "collector"): float(rng.uniform(0.4, 0.8)),
                     ("collector", "collector"): float(rng.uniform(0.1, 0.4))},
    }


def build(G, out, rng, bp=None, extra_netconvert=()):
    """Write plain XML and run netconvert. Returns (build params, node id map, junction control counts)."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    bp = bp or sample_build_params(rng)
    ids = {n: f"n{i}" for i, n in enumerate(G.nodes)}
    nodes, edges = ET.Element("nodes"), ET.Element("edges")
    control = {"signal": 0, "priority": 0, "dead_end_or_bend": 0}
    for n in G.nodes:
        classes = sorted((road_class(G.edges[n, v]) for v in G.neighbors(n)), key=lambda c: -RANK[c])
        t = "priority"
        if len(classes) >= 3:
            pair = tuple(classes[:2])
            if rng.random() < bp["p_signal"].get(pair, 0.0):
                t = "traffic_light"
            control["signal" if t == "traffic_light" else "priority"] += 1
        else:
            control["dead_end_or_bend"] += 1
        ET.SubElement(nodes, "node", id=ids[n], x=f"{G.nodes[n]['x']:.2f}", y=f"{G.nodes[n]['y']:.2f}", type=t)
    for k, (u, v, d) in enumerate(G.edges(data=True)):
        c = road_class(d)
        coords = list(d["geometry"].coords)
        if math.dist(coords[0], (G.nodes[u]["x"], G.nodes[u]["y"])) > math.dist(coords[-1], (G.nodes[u]["x"], G.nodes[u]["y"])):
            coords.reverse()
        attrs = dict(numLanes="1", width=f"{bp['width_m'][c]:.2f}", speed=f"{bp['speed_kmh'][c] / 3.6:.2f}", type=c)
        if c == "local":
            attrs["disallow"] = "bus truck"
        for eid, a, b, cc in ((f"e{k}f", u, v, coords), (f"e{k}b", v, u, coords[::-1])):
            shape = " ".join(f"{x:.2f},{y:.2f}" for x, y in cc)
            ET.SubElement(edges, "edge", id=eid, attrib={"from": ids[a], "to": ids[b], "shape": shape, **attrs})
    for el, name in ((nodes, "net.nod.xml"), (edges, "net.edg.xml")):
        ET.indent(el)
        ET.ElementTree(el).write(out / name, encoding="utf-8", xml_declaration=True)
    r = subprocess.run([
        "netconvert", "--node-files", "net.nod.xml", "--edge-files", "net.edg.xml",
        "--lefthand", "true", "--tls.default-type", "static", "--junctions.corner-detail", "5",
        "--no-turnarounds.except-deadend", "true",
        "--junctions.join", "true", "--junctions.join-dist", "8", "--no-warnings", "true",
        *extra_netconvert, "-o", "net.net.xml",
    ], cwd=out, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr[-3000:])
    return bp, ids, control
