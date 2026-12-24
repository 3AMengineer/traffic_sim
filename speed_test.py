#!/usr/bin/env python3
"""How fast can SUMO simulate a whole city with lane-less traffic on this laptop?

    python3 speed_test.py chandigarh --rates 3000 6000 12000 --sim 1800

Builds the city with sumo_build, sends random internal trips (origins and destinations on any road, weighted
by road length) at each rate, and times the run with and without the sublane (lane-less) model.
Reports simulated seconds per wall-clock second and the average number of vehicles on the road.
"""

import argparse
import subprocess
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import osmnx as ox

import sumo_build
from fingerprint import canonical_osm

ROOT = Path(__file__).parent / "benchmark"


def trips(net_path, rate, sim_s, rng, path):
    net = ET.parse(net_path).getroot()
    edges = [(e.get("id"), float(e.find("lane").get("length"))) for e in net.findall("edge")
             if e.get("function") is None and "passenger" not in (e.find("lane").get("disallow") or "")]
    ids = [e for e, _ in edges]
    w = np.array([L for _, L in edges]); w /= w.sum()
    root = ET.Element("routes")
    ET.SubElement(root, "vType", id="mix", vClass="passenger", length="3.5", width="1.4", minGap="1.0",
                  latAlignment="arbitrary", minGapLat="0.3", sigma="0.5")
    n = rng.poisson(rate * sim_s / 3600)
    for i, t in enumerate(np.sort(rng.uniform(0, sim_s, n))):
        o, d = rng.choice(len(ids), 2, p=w)
        ET.SubElement(root, "trip", id=f"v{i}", depart=f"{t:.1f}", type="mix", attrib={"from": ids[o], "to": ids[d]},
                      departLane="best", departPosLat="random")
    ET.ElementTree(root).write(path)
    return n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("city")
    ap.add_argument("--rates", type=float, nargs="+", default=[3000, 6000, 12000])
    ap.add_argument("--sim", type=int, default=1800)
    a = ap.parse_args()
    out = ROOT / "speed" / a.city
    G = canonical_osm(ox.load_graphml(ROOT / "osm" / f"{a.city}.graphml"))
    t0 = time.time()
    bp, ids, control = sumo_build.build(G, out, np.random.default_rng(1))
    net = ET.parse(out / "net.net.xml").getroot()
    n_junc = sum(1 for j in net.findall("junction") if j.get("type") not in ("internal", "dead_end"))
    print(f"{a.city}: {G.number_of_nodes()} graph nodes -> SUMO {n_junc} junctions, "
          f"{sum(1 for e in net.findall('edge') if e.get('function') is None)} edges, "
          f"{control['signal']} signals; build {time.time() - t0:.0f} s")
    print(f"{'rate veh/h':>10} {'model':>9} {'trips':>6} {'avg on road':>11} {'max on road':>11} "
          f"{'wall s':>7} {'sim s / wall s':>14} {'teleports':>9}")
    rng = np.random.default_rng(2)
    for rate in a.rates:
        n = trips(out / "net.net.xml", rate, a.sim, rng, out / "trips.xml")
        r = subprocess.run(["duarouter", "-n", "net.net.xml", "-r", "trips.xml", "-o", "routes.rou.xml",
                            "--ignore-errors", "true", "--no-step-log", "true", "--no-warnings", "true"],
                           cwd=out, capture_output=True, text=True)
        for model, extra in (("lane-less", ["--lateral-resolution", "0.8"]), ("lanes", [])):
            t0 = time.time()
            subprocess.run(["sumo", "-n", "net.net.xml", "-r", "routes.rou.xml", "--step-length", "0.5",
                            "--end", str(a.sim), "--time-to-teleport", "300", "--no-step-log", "true",
                            "--no-warnings", "true", "--summary-output", "summary.xml",
                            "--statistic-output", "stats.xml", *extra], cwd=out, check=True, capture_output=True)
            wall = time.time() - t0
            steps = ET.parse(out / "summary.xml").getroot().findall("step")
            running = np.array([float(s.get("running")) for s in steps])
            tele = ET.parse(out / "stats.xml").getroot().find("teleports").get("total")
            print(f"{rate:>10.0f} {model:>9} {n:>6} {running.mean():>11.0f} {running.max():>11.0f} "
                  f"{wall:>7.0f} {a.sim / wall:>14.1f} {tele:>9}", flush=True)


if __name__ == "__main__":
    main()
