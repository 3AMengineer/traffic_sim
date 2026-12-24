#!/usr/bin/env python3
"""Screenshots of a scenario while it runs: the whole network and the busiest junction.

Vehicles are coloured by type. Images go to <scenario>/images/.

    python3 snapshot.py scenarios/scenario_0005                  # at 900 s and 1800 s
    python3 snapshot.py scenarios/scenario_0005 --times 600 1200
"""

import argparse
import collections
import xml.etree.ElementTree as ET
from pathlib import Path

import traci

COLOURS = {"car": (40, 110, 230), "twowheeler": (255, 140, 0), "auto": (30, 170, 60),
           "bus": (150, 60, 200), "truck": (140, 90, 40)}


def busiest_junction(scenario):
    """The junction most vehicle routes pass through (ignoring entry stubs and ring nodes)."""
    net = ET.parse(scenario / "net.net.xml").getroot()
    to_node = {e.get("id"): e.get("to") for e in net.findall("edge") if e.get("function") != "internal"}
    count = collections.Counter()
    for v in ET.parse(scenario / "routes.rou.xml").getroot().iter("vehicle"):
        for e in v.find("route").get("edges").split()[:-1]:
            count[to_node.get(e)] += 1
    J = {j.get("id"): (float(j.get("x")), float(j.get("y"))) for j in net.findall("junction")}
    for jid, n in count.most_common():
        if jid and jid.startswith("n") and "_r" not in jid:
            return jid, J[jid], n
    jid, n = count.most_common(1)[0]
    return jid, J[jid], n


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", type=Path)
    ap.add_argument("--times", type=float, nargs="+", default=[900, 1800])
    ap.add_argument("--close", type=float, default=70, help="half-width of the junction close-up (m)")
    a = ap.parse_args()
    sc = a.scenario
    img = sc / "images"
    img.mkdir(exist_ok=True)
    jid, (jx, jy), passes = busiest_junction(sc)
    bounds = [float(v) for v in ET.parse(sc / "net.net.xml").getroot().find("location").get("convBoundary").split(",")]

    # An extra colour scheme for the whole-network view: vehicles drawn at a fixed, visible size.
    (img / "overview_view.xml").write_text(
        '<viewsettings><scheme name="overview"><vehicles vehicleQuality="0" vehicle_minSize="0.00" '
        'vehicle_exaggeration="1.00" vehicle_constantSize="1" showBlinker="0"/></scheme></viewsettings>')
    traci.start(["sumo-gui", "-c", str(sc / "scenario.sumocfg"), "--start", "true", "--delay", "0",
                 "--gui-settings-file", str(img / "overview_view.xml"),
                 "--window-size", "1200,900", "--no-warnings", "true", "--quit-on-end", "true"])
    view = "View #0"

    def step():
        """Advance one step and colour every vehicle that just entered."""
        traci.simulationStep()
        for vid in traci.simulation.getDepartedIDList():
            traci.vehicle.setColor(vid, COLOURS.get(traci.vehicle.getTypeID(vid), (200, 200, 200)) + (255,))

    traci.gui.setSchema(view, "real world")
    shots = []
    pending = sorted(a.times)
    while pending and traci.simulation.getMinExpectedNumber() > 0:
        step()
        t = traci.simulation.getTime()
        if t >= pending[0]:
            tag = int(pending.pop(0))
            m = 40
            traci.gui.setSchema(view, "overview")
            traci.gui.setBoundary(view, bounds[0] - m, bounds[1] - m, bounds[2] + m, bounds[3] + m)
            f1 = img / f"t{tag:05d}_network.png"
            traci.gui.screenshot(view, str(f1))
            step()                      # screenshots are written at the end of the next step
            traci.gui.setSchema(view, "real world")
            traci.gui.setBoundary(view, jx - a.close, jy - a.close * 0.75, jx + a.close, jy + a.close * 0.75)
            f2 = img / f"t{tag:05d}_junction_{jid}.png"
            traci.gui.screenshot(view, str(f2))
            step()
            shots += [f1, f2]
    traci.close()
    print(f"busiest junction {jid} ({passes} vehicle passes)")
    for s in shots:
        print(s)


if __name__ == "__main__":
    main()
