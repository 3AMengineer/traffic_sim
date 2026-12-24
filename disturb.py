#!/usr/bin/env python3
"""Takes control of chosen cars in a SUMO scenario and makes them behave unpredictably.

Each chosen ("rogue") car gets random events, arriving as a Poisson process:
  brake   - suddenly slows to 10-50 % of its current speed, holds it 2-6 s, then drives normally again
  speed   - suddenly speeds up to 120-160 % of its current speed (may exceed the limit), holds 2-6 s
  swerve  - moves sideways 1-3 m to the left or right (lane-less road, no lanes to change)
Every event is written to events.csv, so it can be used as a label.

    python3 disturb.py scenarios/scenario_0005 --gui                 # first car after 300 s, watch it
    python3 disturb.py scenarios/scenario_0005 --vehicle v120 --gui  # one specific car
    python3 disturb.py scenarios/scenario_0005 --count 20            # first 20 cars after 300 s
    python3 disturb.py scenarios/scenario_0005 --fraction 0.05       # 5 % of all cars, picked at random
    python3 disturb.py scenarios/scenario_0005 --unsafe              # rogue cars ignore safe gaps (crashes possible)
"""

import argparse
import csv
import json
from pathlib import Path

import numpy as np
import traci

EVENT_TYPES = ["brake", "speed", "swerve"]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", type=Path, help="scenario folder (contains scenario.sumocfg)")
    ap.add_argument("--vehicle", help="control this vehicle id")
    ap.add_argument("--count", type=int, default=1, help="control the first N vehicles departing after --after (0 = none, a baseline)")
    ap.add_argument("--fraction", type=float, default=0.0, help="instead: control this share of all vehicles")
    ap.add_argument("--after", type=float, default=300, help="start choosing vehicles after this time (s)")
    ap.add_argument("--rate", type=float, default=2.0, help="events per minute per controlled vehicle")
    ap.add_argument("--mix", default="0.4,0.3,0.3", help="probabilities of brake,speed,swerve")
    ap.add_argument("--unsafe", action="store_true", help="controlled vehicles ignore safe-gap rules")
    ap.add_argument("--gui", action="store_true", help="open sumo-gui and follow the first controlled vehicle")
    ap.add_argument("--seed", type=int, default=0, help="seed for the disturbance events only")
    ap.add_argument("--end", type=float, default=None, help="stop at this time (default: scenario end)")
    a = ap.parse_args()

    rng = np.random.default_rng(a.seed)
    mix = np.array([float(x) for x in a.mix.split(",")])
    mix /= mix.sum()
    out = a.scenario
    cmd = ["sumo-gui" if a.gui else "sumo", "-c", str(out / "scenario.sumocfg"),
           "--collision-output", str(out / "collisions_disturbed.xml"),
           "--statistic-output", str(out / "stats_disturbed.xml"),
           "--tripinfo-output", str(out / "tripinfo_disturbed.xml"),
           "--summary-output", str(out / "summary_disturbed.xml")]   # SUMO keeps the scenario's own seed
    if a.gui:
        cmd += ["--start", "true", "--delay", "60"]
    traci.start(cmd)

    rogue = {}            # vehicle id -> {"next": time of next event, "release": time to give control back}
    chosen = 0
    first_tracked = False
    events = []

    def take(vid, t):
        nonlocal first_tracked
        rogue[vid] = {"next": t + rng.exponential(60 / a.rate), "release": None}
        traci.vehicle.setColor(vid, (230, 30, 30, 255))
        if a.unsafe:
            traci.vehicle.setSpeedMode(vid, 0b011110)    # drop bit 0: no longer keeps a safe gap
        if a.gui and not first_tracked:
            traci.gui.trackVehicle("View #0", vid)
            traci.gui.setZoom("View #0", 2500)
            first_tracked = True

    end = a.end
    while traci.simulation.getMinExpectedNumber() > 0 and (end is None or traci.simulation.getTime() < end):
        traci.simulationStep()
        t = traci.simulation.getTime()

        for vid in traci.simulation.getDepartedIDList():
            if a.vehicle:
                if vid == a.vehicle:
                    take(vid, t)
            elif a.fraction > 0:
                if t >= a.after and rng.random() < a.fraction:
                    take(vid, t)
            elif t >= a.after and chosen < a.count:
                take(vid, t)
                chosen += 1
        for vid in traci.simulation.getArrivedIDList():
            rogue.pop(vid, None)

        for vid, st in list(rogue.items()):
            if vid not in traci.vehicle.getIDList():       # teleported or removed
                continue
            if st["release"] is not None and t >= st["release"]:
                traci.vehicle.setSpeed(vid, -1)            # back to normal driving
                st["release"] = None
            if t < st["next"]:
                continue
            st["next"] = t + rng.exponential(60 / a.rate)
            v = traci.vehicle.getSpeed(vid)
            kind = EVENT_TYPES[rng.choice(3, p=mix)]
            if kind == "brake" and v < 2:                  # too slow to brake meaningfully
                kind = "speed"
            row = {"time": t, "vehicle": vid, "type": traci.vehicle.getTypeID(vid), "event": kind,
                   "speed_before": round(v, 2), "target_speed": "", "hold_s": "", "lateral_m": "",
                   "edge": traci.vehicle.getRoadID(vid),
                   "x": round(traci.vehicle.getPosition(vid)[0], 1), "y": round(traci.vehicle.getPosition(vid)[1], 1)}
            if kind in ("brake", "speed"):
                factor = rng.uniform(0.1, 0.5) if kind == "brake" else rng.uniform(1.2, 1.6)
                target = max(v * factor, 1.0 if kind == "speed" else 0.0)
                if kind == "speed":
                    target = max(target, v + 2.0)
                hold = rng.uniform(2, 6)
                traci.vehicle.setSpeed(vid, target)
                st["release"] = t + hold
                row.update(target_speed=round(target, 2), hold_s=round(hold, 1))
            else:
                lat = rng.uniform(1, 3) * rng.choice([-1, 1])
                traci.vehicle.changeSublane(vid, lat)
                row.update(lateral_m=round(lat, 2))
            events.append(row)

    traci.close()

    with open(out / "events.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(events[0]) if events else ["time"])
        w.writeheader()
        w.writerows(events)
    settings = {k: (str(v) if isinstance(v, Path) else v) for k, v in vars(a).items()}
    (out / "disturb_settings.json").write_text(json.dumps(settings, indent=2))
    counts = {k: sum(1 for e in events if e["event"] == k) for k in EVENT_TYPES}
    import xml.etree.ElementTree as ET
    s = ET.parse(out / "stats_disturbed.xml").getroot()
    print(f"controlled vehicles: {len({e['vehicle'] for e in events})}, events: {counts}")
    print(f"collisions: {s.find('safety').get('collisions')}, teleports: {s.find('teleports').get('total')}, "
          f"mean wait {float(s.find('vehicleTripStatistics').get('waitingTime')):.1f} s")
    print(f"log: {out / 'events.csv'}")


if __name__ == "__main__":
    main()
