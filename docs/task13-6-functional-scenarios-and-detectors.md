# Task 13.6 functional scenarios and detectors

The functional worlds are disposable copies for offline Gazebo Sim 8.15.0 and DART. They use a 4 ms physics step, the stock X3 motor and velocity-controller settings, and the existing exact-boundary adapter. The original scene catalog and visualization worlds remain intact. The [functional catalog](../scenarios/functional_catalog.json) describes a separate set of procedural layouts. All driven runs below are scripted validation probes or simulator load tests. No test-split layout was simulated.

## Provisional thesis families

The checkout contained the Task 12 scenes, catalog, README, and verification notes. It did not contain the requirements report, midterm/vize report, or 13.x status report referenced by the task. The source links below describe the available visual analogues. **All five family definitions need advisor confirmation.** Change the single family table in the functional catalog to reconcile the definitions.

| Family ID | Name | Functional composition | Available source |
| --- | --- | --- | --- |
| `static` | Static obstacles | Solid box, wall, and cylinder | The [static-obstacle](../scenarios/civilian_static_obstacles.sdf) and [narrow passage](../scenarios/civilian_narrow_passage.sdf) visual scenes are grouped here. |
| `moving` | Independent moving object | Solid box following a lateral trajectory | The [crossing](../scenarios/civilian_moving_crossing.sdf) and [parallel](../scenarios/civilian_moving_parallel.sdf) visual variants inform this family. |
| `oncoming` | Encountering or oncoming object | Solid box moving in the opposite direction along the nominal route | Task 13.6 steps 1 and 3 request this case. No corresponding Task 12 world was found. |
| `restricted` | Restricted zones | One red box volume and one red cylinder volume, both visual only | [Restricted-zone scene](../scenarios/civilian_restricted_zones.sdf). |
| `mixed` | Mixed obstacles and zones | Solid box, wall, cylinder, moving box, and two virtual zones | [Mixed visualization scene](../scenarios/civilian_multiple_obstacles.sdf). |

## Contact evidence and paused-boundary contract

The builder copies the X3 SDF and adds five Contact sensors, one for the body collision box and one per rotor cylinder. DART is configured to include entity names. The stock Contact system advertises the five topics `/functional_x3/contact/0` through `/functional_x3/contact/4`. The native [journal system](../src/uav_avoidance/gazebo/functional_ledger.cc) also reads the same physics ContactSensorData components in PostUpdate. It flushes a row for each advancing 4 ms tick, including clear ticks. A row has an epoch, iteration, simulation timestamp, both poses where applicable, the number of contact data providers, and named collision pairs. This avoids inferring absence from silence on an asynchronous topic. [Gazebo Harmonic contact sensors](https://gazebosim.org/docs/harmonic/sensors/#contact-sensor)

After WorldControl, the client still verifies exact increment, paused state, and an exact boundary pose. It also requires each intervening journal row to be present consecutively, with the expected epoch, iteration and 4 ms timestamp, five providers and resolvable pair names. The closing journal pose equals the adapter's boundary pose. A missing, partial, skipped, or inconsistent row fails the batch. A contact DART reports on an advancing tick is therefore retained or causes validation failure. This does not prove that DART detects every continuous overlap between physics ticks.

In the transient live probe, rotor 2 hit the moving box at simulation time **6.624 s**, inside the batch **6.600–6.700 s**. The closing tick had **no contact pairs**. The journal still classified the episode as a physical collision. In the separate box probe, the stock Transport topic and the journal both reported the first contact at **9.124 s**. Topic-only delivery guarantees are **not verified**.

Pre-episode ground standing and takeoff are excluded by starting the tracker at the verified airborne hover. Every later X3 external contact counts, including ground. A ground-only validation copy lowered its flight boundary to isolate ground contact and observed the base collision at **7.924 s**. A named pair identifies both a link collision such as `x3::X3/rotor_2::X3/rotor_2_collision` and the obstacle collision such as `moving_box::body::collision`.

The first reset probe failed because native contact providers were absent after rewind. The journal now registers missing ContactSensorData components before the physics step if the Contact system has not yet recreated them. Five motion resets then passed, and a separate two-epoch box probe reproduced the named physical contact and its 9.124 s timestamp exactly. The initial failed run is preserved in the evidence. Some runs logged a SceneBroadcaster warning about an SDF pointer component with no serialization operator. The paused statistics, pose, and journal comparisons still passed. No guarantee is inferred for reinitialized asynchronous Contact topics.

## Independent contact comparison

The analytic check uses the original base box and four rotor disks at their local offsets, oriented in yaw with upright vertical intervals. This is independent of DART contact messages. It approximates small roll, pitch, and solver effects. Times below are world simulation time. Latency is the first physics contact tick minus the first sampled analytic overlap tick. It is a comparison between detectors and does not measure network delay.

| Probe | Analytic first overlap | Native first contact | Difference | Identified pair |
| --- | ---: | ---: | ---: | --- |
| Box | 9.120 s | 9.124 s | +1 step | X3 base / box |
| Cylinder | 9.120 s | 9.124 s | +1 step | X3 base / cylinder |
| Wall | 9.620 s | 9.624 s | +1 step | X3 base / wall |
| Crossing box | 9.228 s | 9.232 s | +1 step | X3 base / moving box |
| Glancing contact | 9.184 s | 9.188 s | +1 step | X3 rotor 2 / box |
| Oncoming box | 9.744 s | 9.744 s | 0 steps | X3 base / moving box |
| Transient moving box | 6.624 s | 6.624 s | 0 steps | X3 rotor 2 / moving box |

All seven comparisons agreed on the obstacle. Five first-overlap times differed by one 4 ms tick. The 20 near-miss and 20 free-flight trials each produced zero post-hover contacts. The lowest tested nominal clearance was 50 mm. The smallest upright primitive clearance measured at a physics tick in those near misses was approximately **40.0 mm**. The conservative sphere used for episode clearance can report negative margin near a box corner even when the smaller compound collision model clears it.

The box produced slight recoil and maintained contact through the enclosing boundary. The glancing collision deflected the X3 and increased yaw within that batch. In the transient case the contact cleared before the boundary. No flip was observed in these recorded contact windows. Subsequent sticking, bouncing or recovery over a longer interval is **not verified**. The episode ends at the first contact timestamp and issues no further action. Physics may already have advanced the remaining substeps of the current batch.

## Motion, zones, and episode accounting

The existing visual crate defines animation without collision geometry. The [Task 13.3 inventory](task13-3-control-module.md) measured pose-set services between paused batches. That technique does not continuously advance an obstacle inside a 25-step decision. The alternative stock VelocityControl system moved a dynamic gravity-free box to X = 0.500 m at 1 s and 1.000 m at 2 s, and repeated those samples after reset. Its response to a collision was not tested in that option comparison.

The selected collision-bearing box follows a bounded linear pose law in native PreUpdate at every physics tick, independent of the X3 and wall time. Its static body supplies collision geometry, while the system prescribes position and clamps the duration. The final test recorded one reference run and five reset replays, with 21 decision-boundary samples per run. It measured **0 m maximum deviation** for the box and the X3, **0 m maximum error** against the prescribed obstacle position, and exactly matching obstacle quaternions and timestamps. The box position and timestamp did not change during a 150 ms wall pause. The simplified obstacle behaves as a prescribed rigid obstacle and has no validated real-world impact model. [Gazebo Physics model pose-command implementation](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/src/systems/physics/Physics.cc)

The zone checker expands boxes and vertical cylinders by a **0.37 m** X3 sphere proxy. This conservatively encloses the body and rotor reach near the model origin. The allowed rectangular flight volume is contracted by the same radius. At every 4 ms physics tick the [tracker](../src/uav_avoidance/functional_detectors.py) sweeps the segment from the preceding pose against the expanded zone and contracted flight volume. It records entry time, identifier, and deepest proxy penetration in the first intersecting segment. The fast synthetic crossing entered and exited the zone between two safe endpoints in one physics tick. Entry was detected **1.060 ms** into the interval with about **0.470 m** proxy penetration. The live zone and flight-boundary tests also detected the expected violations. Unobserved curved motion inside a 4 ms tick is outside the piecewise-linear guarantee.

Outcomes are goal, physical collision, restricted-zone violation, flight-boundary violation, or timeout. Goal uses a configurable 3D center radius (0.30 m by default), with no arrival-speed criterion. Timeout defaults to 30 simulated seconds. The earliest event wins. Hazards take precedence over an apparent goal in the same physics tick. Timestamp ties prioritize contact, zone, boundary, goal, then timeout. The outcome includes the type, safe-success flag, first event time, pair or volume identifier, depth where applicable, time to terminal event, integrated sampled path length, signed obstacle clearance, separate ground clearance, zone-boundary distance, decision count, and per-decision simulation-time, iteration and wall-time fields. Clearances use decision boundaries plus a terminal tick if earlier. They are proxy measurements, with no exact instantaneous signed mesh-distance guarantee.

## Layout pools and validation

Seeds are **100000–100499** for train, **200000–200099** for validation, and **300000–300099** for test, independently within each family. The generator checks a fixed-altitude static path with the sphere proxy plus a 0.15 m extra horizontal margin. The generated start and destination are at a nominal altitude of 0.45 m above the ground markers. The X3 copy starts at 0.075 m to use the verified hover initialization. A straight segment is checked first. A 0.25 m four-neighbor lattice can certify a detour using the same swept-segment check. Moving boxes are checked for bounded swept extents. The generator does not certify timed passage around moving objects.

Each family produced **500 train, 100 validation, and 100 test specs**. There were zero candidate rejections in each family and split for these ranges. The ranges made static clearance easy to certify and did not exercise every difficulty regime. The solid footprints occupy 1.793% of the arena in the static and mixed families. Red zone footprints occupy 2.127% in restricted and mixed. The smallest sampled start clearance to the solid primitives was 1.055 m for static train, 1.204 m for static validation, 1.085 m for mixed train, and 1.207 m for mixed validation. The [pool report](../results/task13-6-Q15hma7r/pool.json) records these descriptors. The test manifest retains digests and seed ranges. Byte-identical SDF rendering was checked twice per family on validation seed 200000, and the five rendered SDFs passed offline `gz sdf -k`.

Default APIs reject test specs and rendering without explicit `allow_test=True`. The pool runner validates and hashes the canonical test specs without persisting the test layouts or running them. The [sealed manifest](../results/task13-6-Q15hma7r/sealed-test-manifest.json) freezes the test seeds, catalog digest, and per-family spec hashes. Its SHA-256 is `0237dee125254ae3c9a3cead6af8b4ad62efc894fe44cda41cec75af57bd645f`. This is an integrity and access-by-default procedure. Anyone with the repository can explicitly regenerate the sealed specs, so test independence still requires the research protocol.

All 52 targeted fixture trials and all 15 straight-line validation cases matched their specified outcomes. The shared validation seed inputs are listed in order below. Time is elapsed from hover-ready.

| Family | Expected | 200000 | 200001 | 200002 |
| --- | --- | ---: | ---: | ---: |
| Static | Goal | 17.612 s | 16.771 s | 17.694 s |
| Moving | Goal | 17.377 s | 17.097 s | 17.216 s |
| Oncoming | Physical collision | 6.236 s | 6.080 s | 6.680 s |
| Restricted | Goal | 16.977 s | 18.028 s | 16.623 s |
| Mixed | Goal | 18.163 s | 17.533 s | 18.593 s |

Every fixture group matched its declared outcome. The recorded times below are elapsed from hover-ready. This validates detector wiring and provides no learning or avoidance baseline.

| Targeted fixture | Expected and observed | Elapsed |
| --- | --- | ---: |
| Box, cylinder, wall | Physical collision | 2.524 s, 2.524 s, 3.024 s |
| Crossing box, glancing box, oncoming box | Physical collision | 2.632 s, 2.588 s, 3.144 s |
| Transient moving box | Physical collision | 0.024 s |
| Ground | Physical collision | 1.324 s |
| Goal | Safe success | 2.485 s |
| Restricted cylinder | Zone entry, 1.796 mm proxy penetration | 1.676 s |
| Flight boundary | X-minimum exit, 0.824 mm proxy penetration | 0.766 s |
| Explicit timeout | Timeout | 0.500 s |
| Near miss, 20 trials | Timeout, no contact | 5.000–5.400 s |
| Free flight, 20 trials | Timeout, no contact | 3.000–3.950 s |

## Throughput and profiling

Ten uncapped, isolated workers used mixed validation layouts, the 25-substep exact-boundary contract, the contact system, prescribed moving boxes, and both zone shapes. The existing light state-service verification ran a full audit every hundred batches. A shared untrained CPU network provided the same workload type as Task 13.5. No updates were applied to model weights.

| Run | Elapsed wall time | Decisions | Decisions/s | Relative to stock | Resets |
| --- | ---: | ---: | ---: | ---: | ---: |
| Task 13.5 stock reference | See original report | See original report | 175.25 | Reference | See original report |
| Functional initial | 180.085 s | 30,724 | 170.61 | −2.65% | 100 |
| Functional before read optimization | 180.065 s | 29,059 | 161.38 | −7.91% | 90 |
| Functional after read optimization | 180.086 s | 29,121 | 161.71 | −7.73% | 90 |

All optimized-run terminal outcomes were timeouts, and all ten simulators exited with status 0. The mean stage times per decision were **2.298 ms** for inference round trip, **53.231 ms** for adapter control and completion, **0.453 ms** for journal ingestion and exact-boundary comparison, and **0.609 ms** for tracker and observation preparation.

The native system caches entity IDs per reset epoch and reads each contact provider once per tick. The reader rewinds only an incomplete row and skips pair sorting on clear ticks. Per-tick flushing and all gap, provider, time, iteration, and pose checks remain enabled. Journal ingestion was about **24% faster** than the immediately preceding run (0.595 ms). The end-to-end rate changed by about **0.2%** between those two runs. The difference between repeated functional runs and the stock rate cannot be assigned to an individual subsystem by these measurements. The control and completion stage includes time spent inside Gazebo. [Task 13.5 reference](task13-5-throughput-v2.md) · [Optimized profile](../results/task13-6-Q15hma7r/throughput-optimized.json)

## Final verification

The final offline suite passed **212 Python tests** (139 core and 73 benchmark tests). This is the prior 196 passing tests plus 16 new tests. Four CartPole fixtures were skipped because they invoke training. The two existing read-only Gazebo integrations passed. All 15 passive Gazebo regression checks passed in 24.83 s, and the combined Task 5 runner finished in 30 wall seconds.

The optimized plugin also passed the full fixture and validation rerun. All 67 terminal records matched the preceding run exactly. The five generated family SDFs passed validation, and the standalone materialization command returned `Valid.` for a mixed validation layout.

SHA-256 checks confirmed the original scene catalog and all 230 pre-existing result files were preserved. The previously stated 191 pre-existing files predated the addition of Task 13.5 evidence. The final journal binary was compiled in the disposable CPU container and had SHA-256 `a5085030a8970998ebceb72639c2dd170f45f0dfcb1cd31cd511d6a9e0c9e0f4`. The source and build helper are included.

## Reproduction

Run from the repository root in Ubuntu WSL. These commands create a fresh evidence folder and use the existing Docker images. The build helper downloads and extracts an Ubuntu compiler and linker into a temporary directory. It builds only the journal shared object against the installed Gazebo SDK. No image rebuild or host package install is needed. Ubuntu's package archive must be reachable for this build step. The Gazebo probes themselves run with Docker networking disabled.

```bash
evidence=$(mktemp -d "$PWD/results/task13-6-replay-XXXXXXXX")
sdk=$(mktemp -d)
bash tests/build-functional-ledger.sh "$sdk/libfunctional-ledger.so"

common=(--rm --pull=never --network none --user "$(id -u):$(id -g)"
  -v "$PWD:/workspace:ro" -v "$evidence:/evidence" -w /workspace
  -e PYTHONPATH=/workspace/src)
gazebo=( -v "$sdk/libfunctional-ledger.so:/plugin.so:ro"
  -e GZ_IP=127.0.0.1 -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones )

for phase in pool fixture validation repeat reset_contact velocity_alternative; do
  docker run "${common[@]}" "${gazebo[@]}" uav-avoidance-dev:task1 \
    timeout --kill-after=8s 170s /usr/bin/python3 -Bu tests/functional-scenario-verification.py \
    "$phase" --output "/evidence/$phase.json" || exit 1
done

docker run "${common[@]}" "${gazebo[@]}" uav-avoidance-dev:task1 bash -ec '
  /usr/bin/python3 -B -m uav_avoidance.functional_scenarios mixed validation 200000 \
    --plugin /plugin.so --output-dir /evidence/mixed-200000
  gz sdf -k /evidence/mixed-200000/functional.sdf
'
```

To reproduce throughput, bind a private directory into both containers. Run the two lines headed `docker run` from the same WSL shell. The policy container serves an untrained fixed network for workload parity with Task 13.5.

```bash
ipc=$(mktemp -d)
policy="task13-6-policy-$$"
docker run -d --name "$policy" "${common[@]}" -v "$ipc:/ipc" \
  uav-avoidance-rl-cpu:task6.2 python -Bu tests/x3-policy-load.py serve \
  --clients 10 --output /evidence/mlp-throughput.json

for attempt in {1..100}; do
  [[ -S "$ipc/policy.sock" ]] && break
  sleep 0.1
done
test -S "$ipc/policy.sock" && docker run "${common[@]}" "${gazebo[@]}" -v "$ipc:/ipc" \
  uav-avoidance-dev:task1 timeout --kill-after=8s 290s /usr/bin/python3 -Bu \
  tests/functional-scenario-verification.py throughput --seconds 180 \
  --output /evidence/throughput.json
```

The policy process exits after its ten clients close. It writes the inference report when it exits. If a failed launch leaves the named policy service running, stop it with `docker stop "$policy"`. Remove the empty scratch directories after all runs with `rmdir "$ipc"` and `rm -- "$sdk/libfunctional-ledger.so" && rmdir "$sdk"`.

Run the core Python and passive Gazebo suite with the existing Task 5 runner. The benchmark discovery below intentionally skips the four fixtures that would train a CartPole model.

```bash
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

The evidence for this task is recorded in [results/task13-6-Q15hma7r](../results/task13-6-Q15hma7r/). That folder also holds the checksum manifest captured before the task. Verify the new files with `(cd results/task13-6-Q15hma7r && sha256sum -c SHA256SUMS)` and the prior files with `sha256sum -c results/task13-6-Q15hma7r/prior-artifacts.sha256`.

## Remaining research limitations

- The thesis source definitions are **not verified**. The functional catalog groups visual analogues provisionally, and the oncoming definition comes from the task request.
- Exact continuous contact and curved trajectories within one 4 ms step are **not verified**. Geometry tests use linear sweeps between sampled poses and conservative expanded primitives. Analytic contact clearance approximates the existing X3 as upright. The tested contact outcome does not establish real-world fidelity.
- Static feasibility is certified for the generated geometry. Moving-obstacle solvability, response to varied arrival timings, useful difficulty separation, and test-split rollouts are **not verified**.
- A future environment can consume exact paused pose, time, iteration, moving-object pose, and the outcome fields above. It still needs a declared policy observation contract and independently verified features for velocity, obstacle sensing, and partial observability. Goal progress, proxy clearance, timeout and unsafe-event labels are available to define research metrics. Reward definitions, action spaces, and learning performance are **not verified**.
- A future wrapper must distinguish episode outcomes from missing measurements. It also needs to preserve the logical first-event timestamp when physics has already completed the enclosing batch. The wrapper's termination/truncation mapping is **not verified**.
