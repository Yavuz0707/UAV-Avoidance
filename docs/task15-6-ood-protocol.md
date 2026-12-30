# Task 15.6 out-of-distribution, descriptive, not part of the sealed test

The five fixed maps are in [the OOD catalog](../scenarios/ood_catalog_v1.json). Each map has 20 deterministic variations from independently seeded, bounded XY jitter on the same nominal start and goal. Geometry and motion remain fixed within each map. The disjoint seed blocks start at 400000, 400100, 400200, 400300 and 400400. The runner does not generate TUNING, CONFIRMATION or sealed-test layouts.

| Map | Threats represented | Gap fields |
|---|---|---|
| Slalom | Three different-size staggered solids | Zero |
| L wall | Two solids forming a concave corner | Zero |
| Two passages | Three solids. One lower wall serves both gates in place of two independent lower walls. | Widths 1.64 m and 1.32 m |
| Mover and zone | One longitudinal mover and one virtual box zone. The mover travels along the approach axis, and the map has no static solid. | Zero |
| Mixed heights | One 1.50 m box and solids of 0.25 m and 0.38 m | Zero |

For the two gates, the inner edge of each wall is its center Y plus or minus the half extent, as in S2. The width is the difference between inner edges and the center is their mean. The shorter outer wall defines the gate's X plane. Observation v2 reports the first gate until the X3 center has passed the gate's trailing face, then the second. All three solid records remain present throughout. After both gates the gap fields are zero.

The same arena bounds, 4 ms physics, v3 warmup, 0.55 m nominal start and goal, 42‐value observation, detector definitions, action scaling and slew apply. All 100 SDFs are generated from local assets, rendered twice for byte equality and checked with `gz sdf -k` before any simulation. Saved SDFs have a fixed placeholder ledger path. The session creates a private runtime ledger.

The waypoint oracle uses the 13.7 altitude-hold logic through the v3 session as in 13.19, with fixed witness waypoints and jittered endpoints. It has route access and is a separate solvability check. A map with fewer than 20 strict oracle successes is marked weak or incomplete and is included, with that label, in the descriptive evaluation. Maps remain fixed after the catalog commit.

Each condition receives exactly the same 100 layout identities. Conditions are frozen PPO S5 endpoint seeds 0–4 with the corresponding frozen VecNormalize statistics, APF B01, and APF C04. B01 retains C04's coefficients with 1.10 s closing lookahead and a 0.55 m closing cap. PPO uses deterministic inference and frozen normalization. The evaluation uses the base command path. Report all seven conditions separately by map, with strict success, collision, zone, boundary and timeout counts over the scored denominator, nominal 95% Wilson intervals, and minimum signed physical obstacle clearance. Also record the number of available clearances and the mean of episode minima. The intervals summarize variations within a fixed map and cannot characterize unseen map geometries.

The scheduler uses eight workers, the 13.13 episode fault budget, and one same-layout startup retry before the first action. An infrastructure-faulted case has one additional same-layout attempt. A durable scored row is terminal for that case. The attempt log links each recovery to the layout identity and records interruptions without scoring them. Unresolved cases remain visible through the planned and scored denominators. The scheduler verifies the catalog, runs the oracle cohort, then runs the seven policy conditions. No policy is selected from these results.

From the repository root use `scripts/run_task15_6_ood.sh` to launch or resume and `scripts/status_task15_6_ood.sh` to inspect progress. Use `scripts/run_task15_6_ood.sh --stop` to finish in-flight evaluations and stop the isolated container. All data and the final report go under ignored `results/task15-6-ood/`. The immutable snapshot and input hashes are recorded in `launch.json`. Docker runs offline from the frozen image and a read-only snapshot containing only the required frozen model and normalizer files.
