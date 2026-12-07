# Task 13.8 isolated Gazebo environment

## Zero-command fault

Six reproductions on validation layout `s1_static/200009` showed the same disagreement at 7.400 s, iteration 1850. The long run collected 300 zero-command decisions. The pose-topic subscriber had received 90–92 messages by that boundary across the six reproductions. Every trace included a 7.400 s message carrying the X3 model. The state service reported iteration 1850, time 7.400 s, and paused state. Its serialized position rounded to Z = 0.454759 m.

An instrumented copy recorded both execution phases at the same timestamp and iteration. The advancing PostUpdate recorded Z = 0.45475783614995541 m, matching the preceding 7.396 s tick. The first paused PostUpdate recorded Z = 0.45475863221838519 m, matching the pose-topic message. The difference was 0.796068 µm. Gazebo Physics can refresh pose components while paused because its component update pass still runs when integration is stopped. The publisher sends the model pose component with the current world timestamp. This explains the exact comparison failure without a missed boundary or an absent stationary publication. [Gazebo Sim 8.15.0 Physics](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/src/systems/physics/Physics.cc) · [SceneBroadcaster](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/src/systems/scene_broadcaster/SceneBroadcaster.cc)

The native plugin writes the active contact rows as before. Functional environment copies additionally request one native pose row on the first paused PostUpdate of the new boundary. The reader requires the same epoch, exact iteration and exact nanosecond stamp as the verified `WorldControl` endpoint. There is no pose tolerance, retry replay, or weakening of the exact clock/iteration contract. The detector receives the original advancing 4 ms rows, while observations use the native paused pose. Gravity, motor coefficients, stock controller settings, and the old SDF files stay intact.

## Environment contract

| Component | Contract |
| --- | --- |
| Observation | Float32 vector with 36 finite values in raw SI units. The first nine are relative goal position, measured world velocity, altitude, roll and pitch. The remaining 27 form three nine-value threat slots. |
| Threat slots | World-aligned vector to nearest surface, threat velocity minus measured X3 velocity, clipped CPA time, CPA clearance, and a validity mask. Sort by ascending geometric distance to the surface. Ties use identifiers. Missing records are all zeros. |
| CPA | Use the midterm p. 5 expression with configurable horizon and epsilon. The delivered CPA clearance subtracts the 0.37 m X3 radius and configurable margin. Nearest-surface projection approximates observation geometry. Native contacts and swept zone/boundary checks determine outcomes. |
| Action | Three float32 world-aligned values in [−1, 1]. Scale by 0.5 m/s per axis, apply the measured yaw rotation into body axes, and publish at every decision with yaw rate zero. |
| Slew and action hook | The identity action-filter hook is applied before a componentwise slew bound. The default is 0.5 normalized units per 100 ms. Proposed, applied, and body-frame commands are recorded. There is no active safety filter. |
| Reward | Sum progress, goal, collision, zone, boundary, proximity, applied-action change, and time components. The proximity indicator uses instantaneous clearance at the verified paused boundary. The action change uses the L2 norm. Separate values are returned in `info`. |
| Episode end | Goal, collision, zone, and flight-boundary violation terminate the episode. The 30 s simulation deadline truncates it. The episode report contains both prior safe-success flags and the first event at its original physics time. |
| Simulator fault | A failed step truncates and returns the last verified observation, zero reward, and an explicit fault reason. It yields no algorithm outcome. Initial failure raises an explicit reset error because no valid observation exists. The vector attempts a fresh worker and counts infrastructure faults separately. |
| Layout selection | Seeded RNG samples configured family weights and a seed from the chosen split. Explicit reset options can pin a family and seed. The environment guards test generation and loading with `allow_sealed_test`. The verification code uses validation only. |
| Timing and logging | Observation-building and reset timings are available in `last_metrics` or `metrics_last` on the vector. Semantic action and reward fields are deterministic at each boundary. Episode outcomes retain the existing per-decision latency fields. |

The placeholder weights are 1.0 for progress, 5.0 for goal, 5.0 for collision, 4.0 for zone entry, 4.0 for boundary exit, 0.15 for proximity, 0.05 for applied-action change, and 0.01 for each decision. The proximity margin is 0.15 m by default. The episode keeps the timed first-event record even when the simulator has already finished the enclosing batch.

The 36-value schema and 10 Hz cadence follow the midterm p. 8. The nearest-surface convention, surface sorting and tie rule, CPA clearance, precise zone-relative velocity convention, 0.5 m/s scale, 0.5 slew default, action-filter and fault-budget behavior, and all numerical reward weights are **advisor-unconfirmed**. The CPA default horizon is 10 s and epsilon is 1e−12. Thresholds and weights are placeholders. The public `threat_type_extension` metadata marker is disabled. No type values occupy the 36-value tuple. Additions would require a versioned observation-space extension. The default fault threshold is 0.5% of completed attempts. The vector stops accepting further actions if the threshold is exceeded.

Yaw rotation uses the measured orientation at the preceding exact paused boundary. Exact world and body axis limits are different under a rotation. Near world-box corners an individual body component can therefore exceed the separately characterized single-axis magnitude. Simultaneous-axis dynamics and a broader attitude/speed flight envelope are not verified.

## Working with layouts and workers

A fresh materialized v2 SDF starts each episode with a new Gazebo partition, journal, contacts and zone tracker. The start uses the existing hover initialization. Task 13.7 instead used one fixed layout per worker and `reset.all` between episodes. The persistent-world probe exercises the documented UserCommands create and remove services on a separate copy. Applying those services can change scene inventory, while the reset path is evaluated independently of any acknowledgement. [Gazebo Harmonic Entity creation](https://gazebosim.org/api/sim/8/entity_creation.html) · [UserCommands API](https://gazebosim.org/api/sim/8/classgz_1_1sim_1_1systems_1_1UserCommands.html)

Each SB3 vector index is serviced by a single Python worker with a dedicated Gazebo child process. Its pipe carries Gymnasium outcomes and seeded reset information. A known crashed worker is replaced and the interrupted episode is represented as a fault truncation. The parent tracks child process groups for cleanup. A standard VecNormalize wrapper can be attached later.

## Measured verification

All ten consecutive zero-command episodes and all ten micro-motion episodes timed out at 300 decisions. The acceptance random sequence produced four timeouts and six boundary terminations. All 30 finished with zero simulator faults. There were no retries in the paused-pose path.

The paused source reproduced all 16 stored Task 13.3 samples with matching timestamps and 0 m maximum position deviation. Light and full verification matched exactly on all 31 samples in the moving-layout reference. The legacy moving-topic reference also matched those 31 positions at 0 m. The two existing read-only integrations, all 15 offline Gazebo regressions, 52 legacy detector fixtures, and 15 legacy validation probes passed.

The full suite passed **236 Python tests** (152 core and 84 benchmark tests). Four training-dependent CartPole fixtures were skipped. The eight CPA examples in the midterm Table 2 (p. 10), the sealed-test guard, threat slots for every family, reward components, and exact paused pose checks passed. Gymnasium and SB3 environment checkers passed, and five fresh episodes produced 21 identical observations and 20 identical rewards each. Gymnasium warned about the intentionally unbounded Box used for raw finite SI values.

The 4- and 10-worker vector checks each reproduced 12 identical steps across workers under equal seeds. Each deliberate crash produced one flagged fault truncation and a new worker with a new partition. Other workers advanced by the expected 100 ms. VecNormalize accepted the vector spaces, and both runs left zero Gazebo process leaks.

### Layout switch results

| Mechanism | Mean wall time | Repeated state and cross-family result |
| --- | ---: | --- |
| Fresh server from copied SDF | 2.950 s including previous teardown | Five S3 and five X1 starts, alternating families. Exact repeated hover, mover, time and iteration traces, with 0 m maximum position deviation. Every scene inventory matched the intended layout. S3 recorded physical contact and X1 recorded zone entry on all five respective probes. |
| Remove/create, then reset.all | 1.352 s for mutation and reset | Five requests removed the solid and created the zone before reset. Reset restored the old solid and removed the new zone each time. Target-layout hover, movers and detector reconstruction were not verified. |
| reset.all alone | 0.519 s | Rewound to paused iteration and time zero and retained the existing model inventory. No layout switch occurred. |

The production environment uses fresh servers. A Python model-message registration error initially blocked the factory and fresh-inventory probes. The final probes obtained inventory through the official Gazebo CLI and validated the transitions separately. The production Gazebo adapter remained unchanged.

### Validation sanity rollouts

Ten validation seeds per family and controller (180 episodes total). Every completed episode had both success flags recorded. All 60 straight-line outcomes matched the corresponding Task 13.7 seeds. Terminal times changed by −4 to +52 ms. The default slew, paused observations and body rotation were all active in the new tests. Their individual effects were not isolated.

| Family | Controller | Goal / contact / zone / boundary / timeout / fault | Strict / thesis successes | Lower / upper altitude boundary | Mean decisions | Mean minimum clearance (m) |
| --- | --- | --- | --- | --- | ---: | ---: |
| s1_static | straight | 4/6/0/0/0/0 | 4/4 | 0/0 | 93.7 | 0.134 |
| s1_static | zero | 0/0/0/0/10/0 | 0/0 | 0/0 | 300.0 | 2.422 |
| s1_static | random | 0/0/0/6/4/0 | 0/0 | 6/0 | 146.3 | 2.174 |
| s2_narrow_passage | straight | 4/6/0/0/0/0 | 4/4 | 0/0 | 100.5 | 0.099 |
| s2_narrow_passage | zero | 0/0/0/0/10/0 | 0/0 | 0/0 | 300.0 | 2.793 |
| s2_narrow_passage | random | 0/0/0/6/4/0 | 0/0 | 6/0 | 146.3 | 2.520 |
| s3_encounter | straight | 3/7/0/0/0/0 | 3/3 | 0/0 | 93.4 | 0.114 |
| s3_encounter | zero | 0/0/0/0/10/0 | 0/0 | 0/0 | 300.0 | 0.838 |
| s3_encounter | random | 0/1/0/5/4/0 | 0/0 | 5/0 | 141.7 | 2.571 |
| s4_side_crossing | straight | 4/6/0/0/0/0 | 4/4 | 0/0 | 99.4 | 0.205 |
| s4_side_crossing | zero | 0/0/0/0/10/0 | 0/0 | 0/0 | 300.0 | 2.746 |
| s4_side_crossing | random | 0/0/0/6/4/0 | 0/0 | 6/0 | 146.3 | 2.761 |
| s5_multiple_threat | straight | 4/3/3/0/0/0 | 4/4 | 0/0 | 98.2 | 0.347 |
| s5_multiple_threat | zero | 0/0/0/0/10/0 | 0/0 | 0/0 | 300.0 | 1.634 |
| s5_multiple_threat | random | 0/0/0/6/4/0 | 0/0 | 6/0 | 146.3 | 1.331 |
| x1_restricted_zone | straight | 4/0/6/0/0/0 | 4/4 | 0/0 | 91.2 | 1.104 |
| x1_restricted_zone | zero | 0/0/0/0/10/0 | 0/0 | 0/0 | 300.0 | 1.763 |
| x1_restricted_zone | random | 0/0/0/6/4/0 | 0/0 | 6/0 | 146.3 | 1.359 |

The flight volume is X ±5.75 m, Y ±3.90 m, and Z 0–3.00 m. The 0.37 m proxy contracts the allowed center volume to X ±5.38 m, Y ±3.53 m, and Z 0.37–2.63 m. Measured start altitude was 0.4543955 m, only 84.4 mm above the effective lower boundary. Random actions hit the lower boundary in 35/60 episodes (58.3%) and the upper boundary in 0/60. Maximum random yaw drift was 3.386°. The action conversion uses the measured yaw each decision. Random command streams were seeded by layout seed and shared across families when those seed numbers coincided.

Mean observation construction time across the sanity run was 0.160 ms, with p95 0.277 ms. The clearance column uses the tracker’s signed obstacle proxy, excludes ground and zones, and averages episodes with available values. [Sanity results](../results/task13-8-m7nGGoXR/sanity-paused.json)

## Isolated throughput and remaining risks

Ten workers with uniform-random actions completed **9,000 decisions in 300.035 s**, or **30.00 decisions/s**, including layout changes and episode resets. The run completed **79 episodes** (**947.9 episodes/hour**), including 62 boundary terminations and 17 timeouts. It had zero simulator faults, zero restarts, and zero orphan Gazebo processes. The first and last complete minute averaged 21.17 and 20.00 decisions/s. Aggregate process RSS rose from approximately 2.276 to 2.311 GiB (+35.9 MiB). Summed RSS can count shared pages more than once.

The Task 13.7 baseline was 169.92 decisions/s with fixed layouts and `reset.all`. The new measured rate is approximately 82.3% lower. Fresh resets averaged 3.297 s. They block lockstep steps when even one worker ends an episode. Mean observation construction was 0.126 ms (p95 0.217 ms). A short ten-worker comparison with no switches completed 1,200 zero-command decisions at 195.86 decisions/s. The comparison used a fixed clear layout and different actions. Taken together with the 3.297 s reset time, it identifies resets as the primary observed bottleneck. Initial startup is outside both measured intervals. [VecEnv profile](../results/task13-8-m7nGGoXR/throughput.json)

A future switch optimization could evaluate replacing entities after reset with explicit reconstruction of moving-object state and the contact and pose journals. Another option is a bounded pool of already prepared servers. Both require independent reset, isolation, and exact-boundary evidence before adoption. Their throughput is not verified here.

The 84.4 mm initial lower-boundary margin and the 35/60 random lower-boundary terminations make early altitude behavior a material risk for a PPO smoke test. The commanded normalized components are world-aligned, and the characterized range was measured per axis. Simultaneous body-axis extrema under a nonzero yaw, broader flight limits, policy normalization, and all reward and hyperparameter choices remain unverified. Measurements here use validation layouts only. No sealed test world was simulated.

## Reproduction

From Ubuntu WSL, make a scratch directory and extract the already pinned packages from the Task 6.2 CPU image. The Gazebo container uses its system interpreter and native bindings plus read-only access to the extracted packages through `PYTHONPATH`. No image is rebuilt or dependency installed on WSL. The compiler build helper uses a temporary toolchain. All simulator runs are network-disabled.

```bash
out=$(mktemp -d "$PWD/results/task13-8-replay-XXXXXXXX")
scratch=$(mktemp -d)
mkdir "$scratch/rl"
bash tests/build-functional-ledger.sh "$scratch/ledger.so"
docker run --rm --network none --pull never uav-avoidance-rl-cpu:task6.2 \
  tar -C /opt/rl-venv/lib/python3.12 -cf - site-packages | tar -C "$scratch/rl" -xf -

run() {
  docker run --rm --init --network none --pull never --user "$(id -u):$(id -g)" \
    -v "$PWD:/workspace:ro" -v "$out:/evidence" \
    -v "$scratch/ledger.so:/plugin.so:ro" -v "$scratch/rl/site-packages:/rl:ro" \
    -e PYTHONPATH=/workspace/src:/rl -e GZ_IP=127.0.0.1 \
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
    -w /workspace uav-avoidance-dev:task1 "$@"
}
for phase in reference persistent fresh checker acceptance sanity; do
  run /usr/bin/python3 -Bu tests/task13-8-verification.py "$phase" --output "/evidence/$phase.json"
done
for n in 4 10; do
  run /usr/bin/python3 -Bu tests/task13-8-verification.py vec --workers "$n" --output "/evidence/vec-$n.json"
done
run timeout --kill-after=12s 420s /usr/bin/python3 -Bu tests/task13-8-verification.py throughput \
  --workers 10 --seconds 300 --output /evidence/throughput.json
run /usr/bin/python3 -Bu tests/task13-8-verification.py no_reset --workers 10 \
  --output /evidence/no-reset-comparison.json
run bash tests/task5-checks.sh
```

To reproduce the original source divergence, build the journal at commit `4ab2df76c4d9a26df389bb2fbb3c4f4f4d544156` in a disposable checkout and mount that binary as `/plugin.so`. Run `tests/task138_pose_evidence.py --runs 6`. The extra ECM trace uses the saved [diagnostic patch](../results/task13-8-m7nGGoXR/diagnostic-ecm-trace.patch) on that disposable source with `git apply --unidiff-zero` and `--runs 1 --trace`. The patch was used for diagnosis only.

The independent benchmark unit suite was run with the existing CPU image and its training-only fixture disabled.

```bash
docker run --rm --init --network none --pull never -i --user "$(id -u):$(id -g)" \
  -v "$PWD:/workspace:ro" -w /workspace -e PYTHONPATH=/workspace/src \
  uav-avoidance-rl-cpu:task6.2 python -B - <<'PY'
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
