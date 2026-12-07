# Task 13.2 Gazebo control interface inventory

## Baseline and scope

The [Task 11 demonstration](task11-verification.md) used the stock Gazebo Sim 8.15.0 `multicopter_velocity_control.sdf`. The installed example matched the Task 11 SHA-256, `836751d49d0049171586c5dbc58a18ad7a37ef8a475de9a796b5b1ff8168547b`. The forward-motion probe used the same offline preparation in a temporary directory inside a network-disabled CPU container. It resolved the X3 to the local Fuel revision 4 asset and omitted the separate Fuel-hosted X4. DART, the 4 ms timestep, and the stock X3 controller settings were retained. The checkout was mounted read-only, and temporary files were removed with the probe. [Gazebo Sim 8.15.0 example](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/examples/worlds/multicopter_velocity_control.sdf)

Task 13.1 was committed separately as `01d87334c354aca2e7170be4e052967189ec566a`. It is an auxiliary educational Grid World experiment with zero training steps. The offline unit runs passed 98 core tests and 12 Grid World tests, for 110/110. No training was run.

## Topics and services

The Task 5 [reader](../src/uav_avoidance/adapters/gazebo_transport.py) accepts one message per read call and unsubscribes. It matches the X3 pose by entity ID and name and uses the pose frame's header stamp as simulation time. The rates below were observed by a separate persistent diagnostic subscriber during the 1.500 s forward interval. They use distinct simulation timestamps strictly inside the window, with rate calculated from the first and last retained stamps. The rates are specific to this run. [Gazebo 8.15.0 scene publisher](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/src/systems/scene_broadcaster/SceneBroadcaster.cc) · [Gazebo 8.15.0 world runner](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/src/SimulationRunner.cc)

| Endpoint | Message or request → reply | Direction | Rate or timing |
| --- | --- | --- | --- |
| `/X3/gazebo/command/twist` | `gz.msgs.Twist` | Publisher → stock X3 controller | One publication per setpoint in this probe. Minimum refresh rate and timeout behavior not verified. |
| `/world/multicopter/pose/info` | `gz.msgs.Pose_V` | Gazebo → reader | 78 distinct stamps, 52.03 Hz in simulation time, median 20 ms. Upstream transport limit 60 messages/s. |
| `/world/multicopter/clock` | `gz.msgs.Clock` | Gazebo → reader | 374 distinct stamps, 250.00 Hz in simulation time, median 4 ms. |
| `/world/multicopter/stats` | `gz.msgs.WorldStatistics` | Gazebo → reader | 14 distinct stamps, 9.76 Hz in simulation time, median 104 ms. Upstream transport limit 10 messages/s. |
| `/gazebo/worlds` | `gz.msgs.Empty` → `gz.msgs.StringMsg_V` | Reader ↔ Gazebo | On demand for world discovery. |
| `/world/multicopter/scene/info` | `gz.msgs.Empty` → `gz.msgs.Scene` | Reader ↔ Gazebo | On demand for model inventory. |
| `/world/multicopter/control` | `gz.msgs.WorldControl` → `gz.msgs.Boolean` | Client ↔ Gazebo | On demand. Completion checked via paused statistics and the iteration count. |

The controller accepts body-frame linear velocity and yaw rate. The stock example also configures an odometry publisher on `/model/x3/odometry` (`gz.msgs.Odometry`). It is outside the Task 5 reader path. Its live rate was not verified. [Gazebo multicopter velocity controller](https://gazebosim.org/api/sim/8/classgz_1_1sim_1_1systems_1_1MulticopterVelocityControl.html)

## World control

Step-by-step simulation is available. Within the isolated example's Gazebo partition, send `pause: true` with either `step: true` or `multi_step: N`. The service returned `data: true` and the probe verified one step from iteration 0 to 1 (0 to 4 ms) and five steps from iteration 1 to 6 (4 to 24 ms). Both batches finished paused. The forward interval also verified a 375-step batch. An accepted request should be followed by an observation of the expected paused iteration and timestamp before taking the next measurement. Single-step pose delivery, reset behavior, and standalone pause/resume calls were not verified. [Gazebo world pause and run API](https://gazebosim.org/api/sim/8/pause_run_simulation.html)

```bash
gz service -s /world/multicopter/control --reqtype gz.msgs.WorldControl \
  --reptype gz.msgs.Boolean --timeout 2000 --req 'pause: true step: true'

gz service -s /world/multicopter/control --reqtype gz.msgs.WorldControl \
  --reptype gz.msgs.Boolean --timeout 2000 --req 'pause: true multi_step: 5'
```

Use `pause: true` alone to request a pause and `pause: false` to request continuous running. A freshly paused world returned a valid zero current step size before any step had executed. The initial probe's equality assertion therefore failed before any command was published (probe exit 1, Gazebo server exit 0). The subsequent probe verified the configured 4 ms step from observed simulation-time and iteration deltas.

## Measured forward velocity response

Task 11 measured vertical rise and then a brief hover after a zero-velocity setpoint. It did not verify forward translation. For this probe, the X3 first received the stock +0.1 m/s vertical setpoint for 1,000 steps, then a zero setpoint for 650 steps. The next publish requested +0.5 m/s body X with zero commanded body Y, body Z, and yaw rate. After 375 steps, the Task 5 reader sampled the final pose and a zero setpoint was sent while paused.

```bash
gz topic -t /X3/gazebo/command/twist -m gz.msgs.Twist \
  -p 'linear: {x: 0.5 y: 0 z: 0} angular: {z: 0}'
```

| Observation | Simulation time | X (m) | Y (m) | Z (m) |
| --- | ---: | ---: | ---: | ---: |
| Start | 6.624 s | ≈0 | ≈0 | 0.449866 |
| End | 8.124 s | 0.451153 | 0.001566 | 0.438750 |
| Change | 1.500 s | +0.451153 | +0.001566 | −0.011116 |

The forward batch took 1.571 wall-clock seconds through paused-statistics confirmation. Each setpoint command and the successful probe exited with code 0. Gazebo shut down with code 0 and logged no warnings or errors in this run. Both boundary pose stamps matched the corresponding statistics timestamps. The experiment confirms a forward response in this simulation. Exact Transport-to-controller application time, steady-state speed tracking, and repeatability across runs were not verified.

## Collision evidence and limitations

The [local X3 SDF](../assets/drones/x3_uav/model.sdf) has a base-link box collision and four rotor cylinder collisions. It has no contact sensor. The rotor `surface/contact` elements configure collision surfaces and produce no sensor topic. The stock demo loads the rendering Sensors system. It does not load the Contact system or configure an X3 contact publisher.

Use Gazebo contact observations for physical collisions in a future instrumented copy of the X3. The installed Contact system and the existing [passive contact fixture](../scenarios/contact_validation.sdf) demonstrate the configuration pattern. A contact sensor names a link collision and can publish `gz.msgs.Contacts`. Preserve the collision pair and simulation timestamp, distinguish normal ground contact from obstacle contact, and track missing observations separately from a verified absence of contact. An instrumented X3, coverage of all five collision shapes, and contact delivery during a stepped run are not verified. [Gazebo Harmonic contact sensor guide](https://gazebosim.org/docs/harmonic/sensors/#contact-sensor)

Pose and axis-aligned bounding boxes are suitable for coarse proximity screening. An AABB overlap can overreport overlaps for rotated objects and can miss between-sample interactions. The virtual zones and animated crate in Task 12 have no collision geometry, so use separate geometry-based occupancy measurements for those annotations if needed.

This probe does not establish a synchronous action/observation contract. Pose and statistics publish at different cadences, and the reader itself provides no fixed observation rate. Command-to-step synchronization, reliable episode reset, and timestamp-aligned contact data remain unverified. No Gazebo RL environment or training was implemented.
