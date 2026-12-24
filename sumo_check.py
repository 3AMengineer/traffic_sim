#!/usr/bin/env python3
"""Can every map be simulated in SUMO? Build each one and run a short traffic test.

    python3 sumo_check.py citygen --n 400      # citygen maps (learned settings), seeds 1..n
    python3 sumo_check.py real                 # every downloaded real city map

Per map: build with sumo_build (netconvert), simulation checks B1-B5 (map_conditions.validity), random trips at
3 vehicles/h per junction for 600 s (lane-less, 0.5 s step), and record:
build ok, junctions, signals, share of trips that could not be routed, teleports (vehicles stuck 5 min),
collisions, run time. citygen maps are clipped to their map square first; roads crossing its edge end there.
Results: benchmark/sumo_check_<kind>.csv
"""

import argparse
import json
import math
import shutil
import subprocess
import time
import xml.etree.ElementTree as ET
from multiprocessing import Pool
from pathlib import Path

import networkx as nx
import numpy as np
from shapely.geometry import LineString, Point

ROOT = Path(__file__).parent / "benchmark"
WORK = Path("/tmp/claude-1000/s/719341902725/scratchpad/sumo_check")
SIM_S = 600
VEH_PER_JUNCTION_H = 3


def clip(G, region):
    """Keep the map square: nodes inside, roads crossing the edge cut at the edge (new end node there)."""
    H = nx.Graph()
    inside = {n for n in G.nodes if region.contains(Point(G.nodes[n]["x"], G.nodes[n]["y"]))}
    for n in inside:
        H.add_node(n, **G.nodes[n])
    for u, v, d in G.edges(data=True):
        if u in inside and v in inside:
            H.add_edge(u, v, **d)
        elif (u in inside) != (v in inside):
            a = u if u in inside else v
            g = d["geometry"].intersection(region)
            if g.geom_type != "LineString" or g.length < 5:
                continue
            c = list(g.coords)
            if math.dist(c[0], (G.nodes[a]["x"], G.nodes[a]["y"])) > 1:
                c.reverse()
            b = ("edge", round(c[-1][0], 1), round(c[-1][1], 1))
            H.add_node(b, x=c[-1][0], y=c[-1][1], gate=True)
            ln = LineString(c)
            H.add_edge(a, b, **{**d, "geometry": ln, "length": ln.length})
    return H.subgraph(max(nx.connected_components(H), key=len)).copy()


def simulate(G, out, seed):
    import sumo_build
    from speed_test import trips
    rec = {}
    t0 = time.time()
    try:
        bp, ids, control = sumo_build.build(G, out, np.random.default_rng(seed))
    except Exception as e:
        return {"build_ok": False, "error": str(e)[-200:]}
    net = ET.parse(out / "net.net.xml").getroot()
    junc = sum(1 for j in net.findall("junction") if j.get("type") not in ("internal", "dead_end"))
    rec.update(build_ok=True, junctions=junc, signals=control["signal"])
    rate = VEH_PER_JUNCTION_H * junc
    n = trips(out / "net.net.xml", rate, SIM_S, np.random.default_rng(seed), out / "trips.xml")
    r = subprocess.run(["duarouter", "-n", "net.net.xml", "-r", "trips.xml", "-o", "routes.rou.xml",
                        "--ignore-errors", "true", "--no-step-log", "true"], cwd=out, capture_output=True, text=True)
    unroutable = sum(1 for line in r.stderr.splitlines() if "No connection" in line)
    s = subprocess.run(["sumo", "-n", "net.net.xml", "-r", "routes.rou.xml", "--step-length", "0.5",
                        "--lateral-resolution", "0.8", "--end", str(SIM_S + 300), "--time-to-teleport", "300",
                        "--no-step-log", "true", "--no-warnings", "true", "--statistic-output", "stats.xml",
                        "--collision.action", "warn"], cwd=out, capture_output=True, text=True)
    if s.returncode != 0:
        rec.update(sim_ok=False, error=s.stderr[-200:])
        return rec
    st = ET.parse(out / "stats.xml").getroot()
    rec.update(sim_ok=True, trips=n, unroutable_share=round(unroutable / max(n, 1), 4),
               teleports=int(st.find("teleports").get("total")),
               collisions=int(st.find("safety").get("collisions")),
               inserted=int(st.find("vehicles").get("inserted")), seconds=round(time.time() - t0, 1))
    return rec


def citygen_one(seed):
    import citygen as cg
    from fingerprint import contract, fingerprint
    from map_conditions import Conditions, validity
    rng = np.random.default_rng(seed)
    p = cg.sample_city_params(rng)
    G, region = cg.build_city(rng, p)
    f = fingerprint(contract(G), region, np.random.default_rng([seed, 99]))
    cond = Conditions.load()
    a1, a2, _ = cond.realism(f) if f else (False, False, [])
    fails = validity(contract(G), region)
    out = WORK / f"citygen_{seed}"
    rec = {"map": f"citygen seed {seed}", "realism_pass": bool(a1 and a2), "validity_fails": "; ".join(f.replace(",", "") for f in fails)}
    rec.update(simulate(contract(clip(G, region)), out, seed))
    shutil.rmtree(out, ignore_errors=True)
    return rec


def real_one(c):
    import osmnx as ox
    from fingerprint import canonical_osm
    out = WORK / f"real_{c['name'].replace(' ', '_')}"
    G = canonical_osm(ox.load_graphml(ROOT / c["file"]))
    G = G.subgraph(max(nx.connected_components(G), key=len)).copy()
    rec = {"map": c["name"], "split": c["split"]}
    rec.update(simulate(G, out, 1))
    shutil.rmtree(out, ignore_errors=True)
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("kind", choices=["citygen", "real"])
    ap.add_argument("--n", type=int, default=400)
    ap.add_argument("--procs", type=int, default=12)
    a = ap.parse_args()
    WORK.mkdir(parents=True, exist_ok=True)
    if a.kind == "citygen":
        jobs, fn = list(range(1, a.n + 1)), citygen_one
    else:
        jobs, fn = json.loads((ROOT / "cities.json").read_text()), real_one
    with Pool(a.procs) as pool:
        rows = pool.map(fn, jobs, chunksize=1)
    from measure_maps import write_csv
    path = ROOT / f"sumo_check_{a.kind}.csv"
    write_csv(path, rows)
    ok = [r for r in rows if r.get("sim_ok")]
    print(f"{len(rows)} maps: built {sum(bool(r.get('build_ok')) for r in rows)}, simulated {len(ok)}")
    if ok:
        tp = np.array([r["teleports"] / max(r["inserted"], 1) for r in ok])
        ur = np.array([r["unroutable_share"] for r in ok])
        print(f"junctions median {np.median([r['junctions'] for r in ok]):.0f} "
              f"(range {min(r['junctions'] for r in ok)}-{max(r['junctions'] for r in ok)})")
        print(f"unroutable trips: median {np.median(ur):.1%}, maps with any {np.mean(ur > 0):.0%}")
        print(f"stuck vehicles (teleports per vehicle): median {np.median(tp):.2%}, "
              f"maps under 1%: {np.mean(tp < 0.01):.0%}, maps over 5%: {np.mean(tp > 0.05):.0%}")
        print(f"collisions: maps with any {np.mean([r['collisions'] > 0 for r in ok]):.0%}")
    if a.kind == "citygen":
        print(f"pass realism A1+A2: {np.mean([r['realism_pass'] for r in rows]):.0%}; "
              f"pass validity B1-B5: {np.mean([not r['validity_fails'] for r in rows]):.0%}")
        from collections import Counter
        cnt = Counter(f.split(" ")[0] for r in rows for f in r["validity_fails"].split("; ") if f)
        print("validity failures:", dict(cnt))
    bad = [r for r in rows if not r.get("sim_ok")]
    for r in bad[:5]:
        print("FAILED:", r["map"], r.get("error", "")[:150])
    print(path)


if __name__ == "__main__":
    main()
