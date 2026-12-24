# RL plan: city-wide traffic signal control

Status: **proposal, nothing built yet** (2026-12-24). Assumes the agent controls traffic signals across a whole
city. (Controlling one vehicle in traffic would be a different problem: different observation, action, reward.)

## The problem

| Part | Choice |
|---|---|
| Agent | One controller per signalised junction, all sharing **one neural network** (not tied to one city) |
| Observation | Per incoming road: stopped vehicles, moving vehicles, mean speed (per road, not per lane: traffic is lane-less); current phase and time in it; summary of neighbouring junctions |
| Action | Every 5 s: keep the green or switch phase. Minimum green and yellow enforced outside the network |
| Reward | Negative pressure (vehicles waiting to enter − vehicles leaving) or negative queue |
| Episode | One map + one demand + one driver mix, 30–60 simulated minutes |

**Any city, any size:** junction count, arm count and phase count vary, so the policy is a **graph neural
network**: junctions are nodes, roads are edges, the same small network runs at every junction and exchanges
messages with its neighbours. Phases are described by the roads they serve, so 3-arm and 5-arm junctions
share the network (related work: MPLight, CoLight, AttendLight).

## Order of work

0. **Prerequisites.** (a) Demand: start with the gravity model, replace by activity-based demand later.
   (b) Junction lock-ups: decide A (impatience) or B (label jams). SUMO removing stuck vehicles looks like
   "traffic disappeared", which an agent will learn to exploit.
1. **Baselines first.** Fixed benchmark set (e.g. 50 citygen maps + 23 training cities, fixed demands and
   seeds). Run fixed-time, actuated (SUMO built-in) and **max-pressure** (strongest non-learning baseline,
   with a stability guarantee). This is the bar RL must beat and a sanity check of the environment.
2. **Environment.** Gymnasium / PettingZoo wrapper around SUMO via `libsumo` (much faster than TraCI); about
   12 parallel simulations on 16 cores. `sumo-rl` is a starting point (adapt for lane-less roads, variable phases).
3. **Sanity check.** PPO on one small map, one demand: must clearly beat fixed-time. If not, fix the
   observation or reward here, where it is cheap.
4. **Domain randomization.** New random scenario each episode: citygen + training cities, demand level,
   vehicle mix, driver behaviour, signal timings. Curriculum: small maps and light traffic first.
5. **Honest test.** The 6 held-out test cities: travel time, delay, throughput, queues, lock-ups,
   worst-case wait (fairness), against the three baselines.
6. **Show the generator matters** (Level 3 / TSTR in `map_benchmark_plan.md`): train identical agents on
   (a) Delaunay maps, (b) citygen, (c) real training cities; compare on the test cities. If (b) ≈ (c) ≫ (a),
   realistic generation is shown to improve real-city performance.

## Compute (estimate, to be measured in step 2)
citygen maps simulate in seconds, so 12 parallel environments give thousands of episodes per hour. Whole
real cities take 1–2 min per 10 simulated minutes: fine for testing, slow for training. Train mostly on
citygen-sized maps, test on whole cities (the shared graph policy does not care about size).

## Risks
- Simulator gap: SUMO's lane-less model approximates Indian driving; a policy can exploit simulator quirks.
  Rogue drivers and randomized behaviour help but do not remove it.
- No real signal data to validate against (TomTom has no signal state).
- Reward hacking, e.g. starving a quiet side road: guarded by the fairness metric and a maximum-red limit.
