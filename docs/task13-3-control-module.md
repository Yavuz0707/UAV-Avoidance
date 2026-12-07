# Task 13.3 synchronous stock X3 control and characterization

The [control adapter](../src/uav_avoidance/adapters/x3_control.py) targets the stock X3 in a private Gazebo Transport partition. The tests used Gazebo Sim 8.15.0, DART, and a 4 ms physics step. The [probe](../tests/x3-control-characterization.py) made temporary world copies and resolved the X3 to the local Fuel revision 4 asset. The X3 controller gains and motor configuration came directly from the installed multicopter example. Source checksums and raw samples are in the [Task 13.3 evidence directory](../results/task13-3-jWjoUREk/). All 158 prior result files and the scenario catalog retained their SHA-256 checksums.

## API and synchronization

| API | Verified behavior |
| --- | --- |
| `X3Control(world_name, *, partition, timeout_s=5.0, settle_s=0.025)` | Discovers the `x3` model and connects persistent statistics and pose subscriptions and a Twist publisher. Use one sequential client in a private partition. |
| `pause()`, `resume()` | Require a successful service response and matching statistics. Resume requires advancing iteration and simulation time. |
| `step(n_substeps)` | Requires a verified paused boundary. Checks acknowledgment, exact final iteration and simulation-time deltas, and that the world is paused again. A fresh paused report may legitimately give a zero current step size. |
| `send_twist(vx, vy, vz, yaw_rate)` | Publishes finite body-frame linear velocity in m/s and yaw rate in rad/s. A successful publish is a Transport result. |
| `read_pose()` | Requires a full timestamped model pose at the exact time of a paused boundary or at least the last verified running time. Older samples are ignored. The world-frame velocity is a finite difference of the last two distinct returned position samples and is unavailable on the first or a duplicate sample. |
| `control_step(action, n_substeps)` | Publishes, allows a configurable wall-time delivery interval, advances and verifies the step batch, then returns the exact boundary pose, pre/post statistics, and measured wall time. Tested with 25 and 50 substeps. |
| `close()` | Releases the subscriptions and node; also called by the context manager. After an external reset, open a new session so the old epoch and entity identity cannot leak into the next trial. |

The step service and timestamps confirm the observation boundary. The 25 ms delivery interval is a practical setting for this setup. The native Twist interface supplies no controller-side acceptance or application timestamp. Exact command activation time and a delivery-latency bound are **not verified**. [Gazebo pause/run API](https://gazebosim.org/api/sim/8/pause_run_simulation.html)

## Step response and coordinate frames

Each response began after a hover warmup, then ran for 3 s with a setpoint at every 100 ms control boundary. The descent trial started higher at 2.543 m. Estimates use interval-averaged velocity from position differences, or wrapped yaw differences for yaw rate. The final 1 s mean is the steady-speed estimate. Delay is the interpolated crossing of 5% of that estimate. The apparent time constant is the time from the 5% crossing to 63.2%. The rise time uses the 10% and 90% crossings. These summaries describe the sampled curve and do not establish a first-order model or substep-resolution onset.

| Setpoint | Delay estimate (s) | Apparent time constant (s) | 10–90% rise (s) | Final 1 s mean |
| --- | ---: | ---: | ---: | ---: |
| Body X +0.5 m/s | 0.223 | 0.381 | 0.569 | +0.459 m/s |
| Body Y +0.5 m/s | 0.215 | 0.415 | 0.673 | +0.458 m/s |
| Body Z +0.5 m/s | 0.078 | 0.510 | 1.117 | +0.495 m/s |
| Body Z −0.5 m/s | 0.105 | 0.510 | 1.139 | −0.494 m/s |
| Yaw +0.5 rad/s | 0.053 | 0.501 | 1.084 | +0.462 rad/s |

The X trace covered 0.451153 m by 1.5 s and 1.136752 m by 3 s. Against the ideal 0.750 m with immediate setpoint tracking, about 0.061 m of the 0.299 m difference comes from the measured late-window speed shortfall. The remaining 0.237 m is the area lost during the transient relative to that late-window speed. The prior 0.451153 m observation agrees at the displayed precision.

At zero initial yaw, positive X and Y commands moved mainly along their respective positive world axes. Positive Z moved up and negative Z moved down. Positive yaw increased world yaw by 1.162394 rad over 3 s. With the X3 starting at +90° yaw in a temporary world, the same positive body-X command displaced it by `(-0.003013, +0.677736, -0.014296)` m in 2 s. That axis change verifies the body-frame command convention. Poses and derived velocities are expressed in world coordinates. [Gazebo multicopter velocity controller](https://gazebosim.org/api/sim/8/classgz_1_1sim_1_1systems_1_1MulticopterVelocityControl.html)

## Altitude and setpoint persistence

| 10 s case with zero Z command | End minus start height | Peak-to-peak height |
| --- | ---: | ---: |
| All command components zero | +0.465 mm | 0.468 mm |
| Body X +0.5 m/s | −39.687 mm | 42.870 mm |

The forward command also persisted when published only once. After 2 s of stepped simulation, X displacement was +0.677736 m and the last interval's X velocity was +0.457452 m/s. Persistence beyond 2 s without refresh is **not verified**. A zero Z velocity setpoint provides no demonstrated position-hold guarantee.

## Reset mechanisms

Each service mechanism was exercised twice after forward motion. The fresh-state comparison used the idle pose after 50 ticks with no new Twist and the hover pose after an explicit lift and zero-velocity warmup. Matching positions used a 10 nm tolerance and idle yaw used a 10 nrad tolerance. Readiness wall time runs from the request or process launch through the first verified paused pose. It includes the runner's wait and subscription setup. Controller and motor internals were **not verified** directly.

| Mechanism | Observed service/launch outcome | Fresh-state comparison | Ready wall time | Hover wall time |
| --- | --- | --- | ---: | ---: |
| `WorldControl.reset.all` | Accepted twice; time and iteration returned to zero | Idle and hover position matched exactly | 0.301–0.301 s | 7.25–7.44 s |
| `WorldControl.reset.time_only` | Accepted twice; time and iteration returned to zero | Idle and hover position matched exactly on this installed build | 0.301–0.302 s | 7.25–7.43 s |
| `set_pose` by model name | Accepted twice; model pose moved to start while world time continued | Idle deviated 60.0 mm, hover deviated 236.8 mm | 0.301–0.302 s | 7.25–7.33 s |
| `set_pose_vector` with entity ID | Accepted twice; same observed effect as model-name pose set | Idle deviated 60.0 mm, hover deviated 236.8 mm | 0.302–0.303 s | 7.23–7.25 s |
| Remove and create X3 with its stock plugins | Both accepted twice; world time continued | Hover was available; idle and hover position each differed by 4.0 µm | 0.504 s | 7.54–7.65 s |
| Full server restart | New private process initialized at iteration and time zero | Fresh reference repeated exactly | 2.29–2.34 s | 9.36–9.46 s |

Select `reset.all` for this stock world. It preserves the observed baseline and takes about 0.30 s to produce a verified grounded pose. The 6.8 s simulated reset-to-hover procedure is part of the observed reference. The identical result for `time_only` is version-specific and does not establish general time-only semantics. [Gazebo reset API](https://gazebosim.org/api/sim/8/reset_simulation.html)

## Repeatability

With Gazebo seed 42, five same-process trials used `reset.all` between episodes. Five additional headless trials started a fresh server, and one WSLg software-rendered trial used the same seed and actions. Each trial produced an initial hover sample and 15 samples from five X commands, five Y commands, and five zero commands. All sampled simulation times matched.

| Comparison | Paired positions | Maximum deviation (m) | Mean deviation (m) |
| --- | ---: | ---: | ---: |
| Five trials, reset all between trials | 160 | 0 | 0 |
| Five fresh headless servers | 160 | 0 | 0 |
| Headless versus WSLg GUI | 16 | 0 | 0 |

Pairwise Euclidean position deviations are from the stored values. This is enough repeatability to use the fixed stock script for controlled simulator evaluation. Other seeds, loads, physics engines, longer trajectories, and contact scenes are **not verified**. The GUI run logged the Qt layout and anti-aliasing fallback warnings and exited with code 0.

## Headless throughput and active civilian scene

The isolated benchmark ran 295 control steps with 25 physics substeps each after the hover warmup. It advanced 29.500 simulated seconds in 60.054 wall seconds, or **0.491 simulated seconds per wall second** (4.91 decisions per wall second). The timing includes the 25 ms delivery interval, Gazebo stepping, statistics confirmation, and pose delivery. This is the measured WSL2/Docker headless CPU setup. Throughput with GPU rendering or a policy in the loop is **not verified**.

The temporary `civilian_static_obstacles_active` world retained the Task 12 ground and obstacles. In that copy, the probe replaced the static display include with the stock active X3 and used a 4 ms step in place of the original visualization world's 1 ms step. At simulation time zero, the X3 origin was `(-5.0, -2.5, 0.075)` m, centered above the start marker. Over the 1 s measured zero-command hover, X and Y were unchanged and Z ranged from 0.454411 to 0.454807 m, a 0.396 mm span. Five 50-substep forward control calls then moved X to −4.769355 m, a displacement of +0.230645 m in 1 s. The server initialized DART, four motor systems, and the stock controller, and exited with code 0.

The command topic remains `/X3/gazebo/command/twist`. World-scoped endpoints use `/world/civilian_static_obstacles_active/` in place of `/world/multicopter/`, including `control`, `stats`, and `pose/info`. The scene copy was used only for spawn, hover, and short-motion evidence. Collision detection and collision outcomes are **not verified**.

## Reproduction and test results

From the repository root in WSL, create a fresh evidence directory. Run one phase at a time to reproduce the timing conditions. Keep the throughput trial isolated from the other probes.

```bash
out=$(mktemp -d results/task13-3-XXXXXXXX)
for phase in responses altitude reset repeat repeat_reset_all throughput scene; do
  docker run --rm --pull=never --network none --user "$(id -u):$(id -g)" \
    --mount "type=bind,source=$PWD,target=/workspace,readonly" \
    --mount "type=bind,source=$PWD/$out,target=/evidence" -w /workspace \
    -e PYTHONPATH=/workspace/src -e GZ_IP=127.0.0.1 uav-avoidance-dev:task1 \
    timeout --kill-after=5s 175s /usr/bin/python3 -Bu tests/x3-control-characterization.py \
    "$phase" --output "/evidence/$phase.json"
done
```

For the GUI comparison, use phase `gui`, image `uav-avoidance-dev:gui`, flags `-e DISPLAY -e QT_QPA_PLATFORM=xcb -e LIBGL_ALWAYS_SOFTWARE=1`, and the existing read-only WSLg X11 socket mount from the [README](../README.md#gazebo-gui-on-windows-with-wslg). Verify this task's evidence using `sha256sum -c SHA256SUMS` from its evidence directory.

The offline [Task 5 checks](../tests/task5-checks.sh) passed 108 core unit tests, including all 10 new X3 control tests, both read-only integration cases, and all 15 Gazebo regression checks. The benchmark suite discovered 77 tests, passed 73, and skipped the four CartPole checkpoint tests because their fixture trains PPO. The prior 110-test set plus the 10 new tests passed. In total 181 Python tests passed, four were skipped, and no training ran. Raw test output is included in the evidence directory.

For future experiments, the open questions are command application at a specific physics tick, observation synchronization under parallel load, measured contacts, and behavior with a wider range of actions and initial conditions. The current measurements establish a reusable simulator test interface and a fixed-script reference.
