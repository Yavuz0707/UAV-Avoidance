# Task 13.7 scenario difficulty and calibration

## Metrics declared before live collection

- **Straight-line failure.** Reuse the Task 13.6 bounded fixed velocity command, directed along the start-to-goal bearing in the copied world. Physical contact, a zone event, a flight-boundary event, and timeout fail the strict metric. Use the same episode denominator for both success flags. Preserve missing simulator observations separately. A first zone event censors the continuation needed to infer a zone-ignored outcome. Report the observed thesis failure rate and the interval obtained by treating every censored episode as a possible success.
- **Static difficulty.** Report the fraction whose nominal start–goal segment intersects any solid or zone enlarged by the 0.37 m proxy plus a 0.15 m margin. Report occupied solid and zone footprints separately. Measure bottleneck diameter as twice the minimum signed clearance to original static volumes or the arena edge on the shortest certified path, sampled at intervals at most 0.10 m. Report the physical wall-to-wall gap separately for S2.
- **Dynamic difficulty.** On the unmodified straight route, intersect the nominal trajectory with the moving primitive in relative coordinates, including the proxy and margin. Record first predicted conflict time and horizontal speed along the closing line at predicted entry. For routes with no predicted conflict leave those fields unavailable.
- **Feasibility.** Certify static clearance on candidate routes. Use an approximate fixed-speed schedule with a conservative turn allowance and temporal inflation around the prescribed moving box for moving scenes. Analyze the minimum lateral displacement away from a prospective conflict and bound the reachable displacement using the measured delay, rise time, and steady speed. Count candidate rejections by cause. Label a layout unavoidable at start only when the declared start test establishes insufficient space to react within the modeled envelope. Treat estimated rejections as model-based, with real feasibility verified only by validation rollouts.
- **Validation-only oracle.** A scripted simulator witness uses the accepted geometric route. A successful witness meets the strict definition within 30 simulated seconds. Report all failures and label their cause from evidence. Oracle traces are detector-validation evidence and are excluded from algorithm comparisons.
- **Targets.** Report failure or success counts and total attempts. Calibrate with at least 30 validation seeds per family. Straight-line targets are 40–70% except S3 at 60–90%. Strict oracle success target is at least 90%. Test seeds are unavailable to the runnable probes.

## Thesis sources and project decisions

The requirements report defines static obstacles, moving objects, and restricted zones as simulation hazards (printed pp. 1–2, PDF pp. 3–4). The midterm report names the five main families (p. 7) and lists the variables and intended behavior (p. 11). Its protocol puts tuning on validation, reserves disjoint seed lists and unseen test layouts, separates hard robustness cases, and calls for separate labeling of starts that cannot avoid a collision (pp. 6–7). It defines safe mission success by reaching the goal in time, with neither collision nor flight-envelope violation (p. 7). Collision and timeout rates are explicit there. Flight-boundary outcomes are tracked separately in the validation and prototype discussion (pp. 6, 9).

The midterm prototype reported zones as unmodeled (p. 9). It used up to three threat records (pp. 5, 8). The prototype table says the number of threats varies in S5 (p. 11). **D1, advisor-unconfirmed**, fixes that count to three, with one solid, one collidable moving object, and one restricted zone. It adds a supplementary X1 experiment outside the five-family comparison. A corridor is now its own S2 family. The former oncoming, moving and mixed families map to S3, S4 and S5. Restricted-only moved from a main family to X1.

**D2, advisor-unconfirmed**, records both strict and thesis success and ends the episode on the first zone violation. When a zone ends the episode both recorded success flags are false because no qualified arrival was observed. The counterfactual thesis outcome is unavailable. A censoring flag preserves this distinction.

**D3, advisor-unconfirmed**, counts zones toward the limit of three. The common geometry record can carry position, extent, type and encoded velocity. The zone velocity field uses the specified zero convention. Physical records express velocity relative to a supplied observer velocity in world axes. The prototype's 36-number input is specified as 9 own-state/goal features and three 9-number records containing relative position, relative velocity, CPA time and distance, and a mask (midterm p. 8). Size and geometry type are additional scene metadata and cannot also enter those 36 slots directly. True relative velocity of a stationary zone would subtract the vehicle velocity. An eventual observation adapter must resolve that convention before any comparison. The current task implements neither the 36-value observation nor the normalized three-axis action. The existing 25 steps at 4 ms correspond to the stated 10 Hz decision period.

## Family structure and declared ranges

All layouts start horizontally at X = −3.45 to −3.15 m and Y = −0.25 to 0.25 m, with destinations at X = 3.15 to 3.55 m. The nominal scene altitude is 0.45 m. The X3 initializes to the same airborne condition used in Task 13.6 from its local copied model at Z = 0.075 m. Bearing is realized by start and destination geometry. The renderer leaves the stock orientation, motor, and stabilization settings in place. The timeout is 30 simulated seconds.

| ID | Main comparison | Composition and implemented variation |
| --- | --- | --- |
| `s1_static` | Yes | One solid box or cylinder. X −0.65 to 0.40 m, horizontal half-size 0.34–0.58 m. Offset from the goal bearing within ±0.16 m in the intersecting stratum or 1.20–1.55 m in the clear stratum. |
| `s2_narrow_passage` | Yes | Two walls, physical gap 1.58–1.92 m, each 0.32–0.48 m thick along X. Gap center is offset 1.18–1.58 m in the intersecting stratum and within 0.10 m in the clear stratum. Start-to-goal Y difference varies by 0.38–0.72 m in either direction. |
| `s3_encounter` | Yes | One collidable box. Initial X 2.10–2.85 m, opposing X speed 0.30–0.46 m/s, lateral-to-longitudinal speed ratio within ±0.055. Clear and conflict offsets have disjoint lateral ranges. |
| `s4_side_crossing` | Yes | One collidable box. Crossing X −0.50 to 0.50 m, crossing speed 0.48–0.67 m/s. Centerline arrival within ±0.20 s of the modeled straight pass or 3.10–4.10 s later. Crossing from either side. |
| `s5_multiple_threat` | Yes, D1 | One solid at X −1.35 to −0.85 m, one moving box crossing at X 0.10–0.70 m and 0.48–0.64 m/s, one zone at X 1.16–1.55 m. The intersecting stratum can challenge the line with any of the three. Clear offsets 1.24–1.58 m for the other static volumes. |
| `x1_restricted_zone` | Supplementary, D1 | Primary zone with radius 0.38–0.57 m, optional second zone and optional solid. The primary zone is centered on the direct bearing or offset 1.24–1.62 m. |

Destination Y normally differs from start Y by up to 0.60 m. The seed index within each ten-seed block assigns a proposed conflict stratum to six layouts (seven for S3). All positions, sizes, directions, and speeds within a stratum use the independently seeded generator. Stratum design is a sampling decision. Measured failure rates come from live validation counts.

## Modeled feasibility

The generator considers the direct segment and a finite set of lateral waypoint routes. S2 also places candidate waypoint pairs on the opening centerline. It sweeps every static segment against the 0.52 m buffered proxy. The stated bottleneck is measured on the shortest statically clear route in this candidate set.

For moving scenes, let `T` be nominal elapsed time until predicted first conflict and `u = max(0, T − 0.22)` seconds. The modeled available displacement is `0.46 × [u − 0.40 × (1 − exp(−u/0.40))]` metres. The required displacement is the remaining lateral overlap of the route with the moving box expanded by 0.52 m. Candidates with insufficient displacement are rejected. Candidate waypoints are independently screened by a piecewise relative-motion sweep at 0.43 m/s, holding 0.70 s at corners in the estimate and inflating the moving box on its motion axes by 1.15 s of travel. The certificate reserves 2 s of the timeout. A stationary start already inside the proxy-adjusted geometry, or reached during the modeled reaction delay, is labeled unavoidable and counted separately from other rejection causes. Starts with arbitrary initial velocities and exact continuous flight outside the sampled evidence have not been verified.

The offline witness follows candidate waypoints via the existing exact-boundary adapter. It is limited to validation inputs and the simulator. It does not serve as a baseline or participate in a method comparison.

## Calibration iterations and first-event accounting

The Task 13.6 reference had zero straight failures in three seeds each for static, moving, restricted and mixed, and three collisions in three oncoming cases. Its layouts and manifest remain with their original checksums. The v2 change moved selected solids and zones onto the route, gave the narrow-passage family its own gap geometry, and separated calibrated encounter and side-crossing timing. The previous pure restricted family became X1.

The first v2 pilot deliberately used the first three seeds, all in conflict strata. Straight flight failed 3/3 per family. The waypoint witness solved 3/3 in S1–S4 and X1, and 2/3 in S5. The S5 miss terminated at the lower boundary with approximately 0.496 m obstacle clearance. The pilot was a startup check, not an estimate of family-wide difficulty.

Round 1 used 30 validation seeds per family, 200000–200029. All six straight-line failure rates met the declared bands with the original v2 ranges. The first waypoint witness solved 30/30 in S1–S3 and X1, 27/30 in S4, and 24/30 in S5. Each of the nine failures was a lower-boundary exit with positive measured obstacle clearance, classified as a limitation of the witness's altitude tracking. They were S4 seeds 200008, 200018, 200019 and S5 seeds 200000, 200010, 200011, 200016, 200021, 200025. There were no incomplete calibration cases or modeled unavoidable starts in Round 1. The full round took 370.862 seconds.

The witness retry adds a bounded vertical velocity reference around the nominal altitude without changing the world, the generator ranges, or the stock stabilization controller. It was run as a new validation round with the same seeds. The original failures are retained. A first-event zone violation leaves the continuation censored under D2. For straight validation S5, 10 collisions and eight zone exits give an observed thesis failure count of 18 and a zone-ignored failure count bounded by 10–18. For X1, 18 zone exits and no other failures bound that count to 0–18.

## Exact-boundary detector checks

The first two v2 stationary timeout attempts failed closed at simulated world time 7.400 s because the adapter pose and native journal pose disagreed. The cause of this zero-setpoint mismatch was not verified. The successful timeout fixture used a small 0.04 m/s horizontal reference in its clear launch corridor and terminated exactly 30.000 simulated seconds after hover. The V2 boundary fixture terminated at `x_min` after 5.021304089 simulated seconds. The 13.3 exact paused-boundary and native pose checks remained enabled in all attempts. A future environment must handle an unavailable exact observation separately from a measured timeout or terminal event.

The repeatability check used one S3 validation layout, a reference run, and five `reset.all` replays. All six runs matched position, orientation, and timestamps at 21 paused boundaries each. The maximum position deviations for both X3 and the moving object were 0 m.

## Measured validation and final seal

The altitude-corrected witness solved all 180 validation layouts in a 251.867 s offline run. No final oracle failure or labeled unavoidable start was observed. The slowest successful witness finished in 22.130 simulated seconds (S4). The witness cases overlap Round 1 by design and provide evidence on those validation layouts only.

| Family | Straight strict failures | Straight thesis failures observed | Thesis failures possible with zone continuation | Final strict witness successes | Unavoidable starts |
| --- | ---: | ---: | ---: | ---: | ---: |
| S1 | 18/30 | 18/30 | 18/30 | 30/30 | 0 |
| S2 | 18/30 | 18/30 | 18/30 | 30/30 | 0 |
| S3 | 21/30 | 21/30 | 21/30 | 30/30 | 0 |
| S4 | 18/30 | 18/30 | 18/30 | 30/30 | 0 |
| S5 | 18/30 | 18/30 | 10–18/30 | 30/30 | 0 |
| X1 | 18/30 | 18/30 | 0–18/30 | 30/30 | 0 |

The strict failure rates are 60% for S1, S2, S4, S5 and X1, and 70% for S3. The configured mix of conflict and clear strata helps explain those rates. [Calibration summary and failure classifications](../results/task13-7-TMLEHIrD/calibration-summary.json)

### Full-pool difficulty descriptors

The entries below show train / validation. Density is mean footprint area divided by arena area. A zero in the static column for a moving-only family describes static objects and zones. Dynamic conflict is measured separately.

| Family | Buffered direct static intersections | Minimum static path bottleneck | Static solid density | Moving solid density | Zone density |
| --- | ---: | ---: | ---: | ---: | ---: |
| S1 | 60% / 60% | 1.042 / 1.043 m | 0.880% / 0.858% | 0 / 0 | 0 / 0 |
| S2 | 60% / 60% | 1.368 / 1.411 m | 2.669% / 2.736% | 0 / 0 | 0 / 0 |
| S3 | 0% / 0% | 4.401 / 4.403 m | 0 / 0 | 0.301% / 0.301% | 0 / 0 |
| S4 | 0% / 0% | 4.403 / 4.400 m | 0 / 0 | 0.325% / 0.325% | 0 / 0 |
| S5 | 37.6% / 44.0% | 1.044 / 1.045 m | 0.636% / 0.649% | 0.325% / 0.325% | 0.409% / 0.423% |
| X1 | 60% / 60% | 1.041 / 1.041 m | 0.161% / 0.129% | 0 / 0 | 1.084% / 1.110% |

The physical S2 gaps were 1.583–1.919 m in train and 1.582–1.918 m in validation. The candidate path bottleneck includes the closest obstacle or arena edge along the full path. It can therefore be smaller than the physical opening.

| Family | Predicted conflict counts, train / validation | Mean time to conflict, train / validation | Mean closing speed, train / validation |
| --- | ---: | ---: | ---: |
| S3 | 350/500 / 70/100 | 6.464 / 6.486 s | 0.818 / 0.820 m/s |
| S4 | 308/500 / 62/100 | 6.446 / 6.689 s | 0.717 / 0.720 m/s |
| S5 | 123/500 / 19/100 | 7.522 / 7.568 s | 0.674 / 0.608 m/s |

Collision predictions use inflated geometry and a motion model. The live failure table reports the measured event outcomes. No candidate was rejected in any family or split, including the timed rule. The full pool ran the checks on 4,200 specifications in 7.674 wall seconds. A synthetic test exercised the already-blocked start rule. [Pool results and rejection counts](../results/task13-7-TMLEHIrD/pool.json)

### Layout seal

The seed ranges are unchanged. Each family has 500 train seeds (100000–100499), 100 validation seeds (200000–200099), and 100 test seeds (300000–300099). The pool checked seed disjointness and geometry uniqueness across those splits within each family. All 18 sampled worlds (one per family per split) rendered byte-identically on repetition and returned success from offline `gz sdf -k`.

- New seal SHA-256 `c3b8759b905193f2aeb98b4c5f362bf4f28974d68d205cf5e47748a9cfc0c514`. [V2 sealed manifest](../results/task13-7-TMLEHIrD/sealed-test-manifest.json)
- Superseded seal SHA-256 `0237dee125254ae3c9a3cead6af8b4ad62efc894fe44cda41cec75af57bd645f`. V1 is retained because it records the pre-thesis-alignment protocol. [V1 sealed manifest](../results/task13-6-Q15hma7r/sealed-test-manifest.json)

Generation and materialization require explicit test opt-in. The live verifier and oracle separately reject both train and test layouts, even after explicit generation. Difficulty descriptors reject test layouts. Test specs were used transiently to certify geometry, check sampled SDF syntax and determinism, and hash canonical specifications. Test episodes were never simulated. The repository retains the seed lists and hashes so an authorized researcher can reproduce the seal.

### Regression checks

The no-training verification passed 225 Python tests, including the previous 212 and 13 new tests. Four CartPole checkpoint fixtures were deliberately skipped because they invoke training. Both existing read-only integrations passed. The 15 offline passive Gazebo regressions passed in 27.24 s. The Task 5 runner finished in 34 wall seconds. The 52 original detector fixtures and 15 original validation episodes all matched their expected outcomes.

The SHA-256 audit covered both original catalogs and all 270 pre-existing result files. The thesis PDFs stay local and are excluded by `.gitignore`. The verification reused the existing images and X3 settings, and the compiled journal reproduced the Task 13.6 binary digest. [Core test log](../results/task13-7-TMLEHIrD/core-tests.txt) · [Benchmark test log](../results/task13-7-TMLEHIrD/benchmark-tests.txt)

### Ten-worker throughput

The isolated workload used S5 validation layouts, 25 substeps of 4 ms, light verification with a full audit every 100 decisions, and resets between episodes. Ten workers completed 30,597 decisions in 180.065 s, or **169.92 decisions/s**, compared with **161.71 decisions/s** in Task 13.6 (+5.08%). The run recorded 100 timeouts and 100 resets, and all ten simulators exited with status 0. These are single-run figures on different scene sets.

Mean per-decision stage times were 2.208 ms for inference round trip, 50.603 ms for adapter control, 0.435 ms for journal verification, and 0.442 ms for the tracker and observation preparation. A fixed untrained CPU network supplied the workload. [Throughput profile](../results/task13-7-TMLEHIrD/throughput.json)

### Remaining limitations

The certificates cover a finite route set and an approximate timing model. The validation witness has full scenario knowledge. Its results verify physical feasibility on the sampled seeds and do not provide a policy benchmark or a test estimate. Continuous intra-tick contact, real-world fidelity, and behavior outside the declared geometry or start-velocity model are not verified. The midterm confirms a point-mass prototype (p. 9). The roughly 80 m dimension was not independently verified in the supplied reports and does not enter the design.

The current boundary detector checks geometric position and altitude. Additional speed and attitude envelope limits are not verified. The observation contract must resolve the external size/type metadata, CPA fields, and zone velocity convention within the specified 36 numeric values. The normalized three-axis action, observation noise and mask behavior, and episode truncation mapping are not verified. D1–D3 still require advisor confirmation.

## Reproduction

Run from the repository root in Ubuntu WSL using the existing images. The build helper extracts a temporary toolchain for the native journal and compiles only that shared object. It needs access to the Ubuntu package archive. All simulation containers below use `--network none`.

```bash
evidence=$(mktemp -d "$PWD/results/task13-7-replay-XXXXXXXX")
sdk=$(mktemp -d)
bash tests/build-functional-ledger.sh "$sdk/libfunctional-ledger.so"

common=(--rm --pull=never --network none --user "$(id -u):$(id -g)"
  -v "$PWD:/workspace:ro" -v "$evidence:/evidence" -w /workspace
  -e PYTHONPATH=/workspace/src)
physics=(-v "$sdk/libfunctional-ledger.so:/plugin.so:ro"
  -e GZ_IP=127.0.0.1 -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones)

run() {
  docker run "${common[@]}" "${physics[@]}" uav-avoidance-dev:task1 \
    /usr/bin/python3 -Bu tests/task13-7-verification.py "$@"
}
run calibrate --count 3 --output /evidence/calibration-pilot.json
run calibrate --count 30 --output /evidence/calibration-round1.json
run calibrate --count 30 --variant oracle --oracle-altitude-hold \
  --output /evidence/calibration-altitude-witness.json
run summary --round /evidence/calibration-pilot.json --round /evidence/calibration-round1.json \
  --round /evidence/calibration-altitude-witness.json --output /evidence/calibration-summary.json
run pool --output /evidence/pool.json
run repeat --output /evidence/v2-repeat.json
run detector --output /evidence/v2-detector.json

for phase in fixture validation; do
  docker run "${common[@]}" "${physics[@]}" uav-avoidance-dev:task1 \
    /usr/bin/python3 -Bu tests/functional-scenario-verification.py "$phase" \
    --output "/evidence/v1-$phase.json"
done
docker run "${common[@]}" uav-avoidance-dev:task1 bash tests/task5-checks.sh
docker run "${common[@]}" -i uav-avoidance-rl-cpu:task6.2 python -B - <<'PY'
import sys
import unittest
sys.path.insert(0, "tests/benchmarks")
import test_ppo
test_ppo.PPOCheckpointTests.__unittest_skip__ = True
test_ppo.PPOCheckpointTests.__unittest_skip_why__ = "fixture invokes CartPole PPO training"
suite = unittest.defaultTestLoader.discover("tests/benchmarks")
raise SystemExit(not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful())
PY
```

Run throughput separately after the live validation jobs finish. The IPC container evaluates a fixed, untrained network. Start the service first and wait for its socket.

```bash
ipc=$(mktemp -d)
policy="task13-7-policy-$$"
docker run -d "${common[@]}" --name "$policy" -v "$ipc:/ipc" \
  uav-avoidance-rl-cpu:task6.2 python -Bu tests/x3-policy-load.py serve \
  --clients 10 --output /evidence/mlp-throughput.json
for attempt in {1..100}; do
  [[ -S "$ipc/policy.sock" ]] && break
  sleep 0.1
done
test -S "$ipc/policy.sock" && docker run "${common[@]}" "${physics[@]}" -v "$ipc:/ipc" \
  uav-avoidance-dev:task1 timeout --kill-after=8s 290s /usr/bin/python3 -Bu \
  tests/task13-7-verification.py throughput --seconds 180 --output /evidence/throughput.json
```

The policy service stops after the ten clients close. If a failed launch leaves that named service running, stop it with `docker stop "$policy"`. Remove the temporary socket and journal build directories after the runs.
