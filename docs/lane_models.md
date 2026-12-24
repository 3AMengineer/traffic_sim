# Lane models

## Current model in scenario_gen.py: SUMO sublane (SL2015), lane-less

- Each road = two one-way edges, one per direction. Each direction is ONE lane, 10 m wide
  (`numLanes="1" width="10"`). Roundabout rings: one 8 m lane. Left-hand traffic.
- `lateral-resolution = 0.8 m` cuts each lane into ~12-13 strips ("sublanes"). A vehicle
  covers as many strips as its width needs: two-wheeler 1, auto ~2, car ~3, bus/truck ~3-4.
- Following: a vehicle reacts to the nearest vehicle ahead that overlaps ANY of its strips.
- Sideways movement: vehicles move into side gaps to pass slower vehicles (SL2015 does this
  automatically in sublane mode). Lateral speed is limited, so they drift rather than jump.
- Per-vehicle settings: `latAlignment="arbitrary"` (no preferred position),
  `departPosLat="random"`, `minGapLat` 0.2-0.6 m sampled per scenario.
- Junctions: vehicles cross on internal lanes, still with sublanes. Side-by-side entry is
  where the junction lock-ups happen.
- Not modelled: overtaking into oncoming traffic, using shoulders, drifting without a
  reason (only the rogue-driver swerve), different lateral styles per vehicle type.

## Other lane models

### Inside SUMO

| Model | How it works | Fits |
|---|---|---|
| LC2013, instant (default) | Marked lanes, lane change in one time step | Disciplined, lane-based traffic |
| LC2013, gradual (`--lanechange.duration`) | Marked lanes, change takes a few seconds (straddles two lanes) | Realistic lane changes, still lane-based |
| SL2015 sublane (current) | Lanes cut into thin strips, vehicles anywhere across the width | Mixed, lane-less traffic |
| SL2015 + several marked lanes | Mostly use lanes but straddle lines and squeeze between | Painted but ignored lines (Indian roads) |

SL2015 behaviour settings worth randomizing per vehicle type:
`lcPushy` (push into side gaps), `lcAssertive` (accept smaller gaps),
`lcImpatience` (bolder the longer they wait), `minGapLat` (smallest sideways gap).

### Outside SUMO

| Model | Idea | Notes |
|---|---|---|
| Gipps (1986) | Rules for when a lane change is safe and needed | Classic lane-based |
| MOBIL (Treiber, Kesting, Helbing, 2007) | Change lanes if own gain beats braking forced on others, weighted by politeness | Lane-based, pairs with IDM; politeness near 0 = aggressive |
| Social force (Helbing & Molnar, 1995) | Imaginary forces: pull to goal, push from others and road edges | Pedestrians, adapted to lane-free mixed traffic |
| Fine-grid cellular automata | Road as small cells, vehicles occupy blocks of cells | Used in Indian studies for two-wheelers and autos |
| Porous flow (Nair, Mahmassani, Miller-Hooks, 2011) | Small vehicles flow through gaps between large ones | Macroscopic |
| Creeping (Fan & Work, 2015) | Two-wheelers keep moving through stopped traffic | Macroscopic, multi-class |
| Lane-free TrafficFluid (Papageorgiou et al., 2021) | Lane-free driving for automated vehicles | Research concept |
| VISSIM lateral behaviour | Commercial, settings for non-lane traffic | Used in Indian studies, paid |

## Plan (not yet implemented)

1. Stay in SUMO.
2. Randomize the lane model per road or scenario: strict lanes (LC2013), loose lanes
   (SL2015 + several lanes), lane-less (SL2015 + one wide lane).
3. Randomize SL2015 behaviour settings per vehicle type (e.g. pushier two-wheelers).
