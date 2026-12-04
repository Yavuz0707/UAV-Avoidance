# Task 11 stabilized flight demonstration verification

## Configuration and provenance

The packaged `multicopter_velocity_control.sdf` matched the [Gazebo Sim 8.15.0 example](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/examples/worlds/multicopter_velocity_control.sdf). Its SHA-256 was `836751d49d0049171586c5dbc58a18ad7a37ef8a475de9a796b5b1ff8168547b`. The offline copy resolved the X3 include to the repository's [OpenRobotics Fuel revision 4 asset](../assets/drones/x3_uav/ATTRIBUTION.md) and omitted the separate Fuel-hosted X4 include. The X3 motor and controller settings, stock ascend and zero-velocity inputs, and upstream 4 ms timestep were preserved.

The bounded headless run used DART in a network-disabled container. Gazebo resolved the five local mesh references and the body texture. Four `MulticopterMotorModel` systems, one `MulticopterVelocityControl` system, and the odometry publisher initialized. The server exited with status 0 and logged no warnings or errors.

## Headless hover evidence

Heights refer to the sampled X3 model origin in the `multicopter` world frame. The observation window followed the upstream zero-body-velocity input.

| Measurement | Observed result |
| --- | --- |
| Initial height at 0.604 s | 0.053906 m |
| Height before the zero-velocity input at 3.984 s | 0.306715 m |
| Hover window | 6.328–8.328 s, 101 unique pose timestamps |
| Height range | 0.385614–0.386742 m |
| Altitude span | 1.13 mm |
| Maximum horizontal displacement within the window | 1.76 × 10⁻¹⁶ m |
| Maximum sampled rotation from world-frame identity | 5.36 × 10⁻¹⁵° |

The window met the predeclared demonstration criteria, including a 10 mm maximum altitude span. The observed horizontal displacement and rotation were at floating-point scale. The NDJSON read-back preserved all 385 observations, including 379 poses. The prepared SDF, criteria, log, observations, and summary are archived locally under the ignored `results/task11-1-ef49dgbk/` directory.

## Manual WSLg inspection

Project-owner inspection confirmed that the X3 rendered correctly, Gazebo ran, and the grounded pose was visible. The airborne hover evidence comes from the separate headless run.

## Limits of the evidence

The evidence covers a two-second, undisturbed hover in this simulator configuration. The stock controller regulates body-frame velocity using simulator ground truth. Exact command application times were unavailable, and the measurements came from sampled poses. Absolute position hold, disturbance rejection, autonomous obstacle avoidance, and real-world flight validation remain outside the verified scope. [Gazebo velocity-control documentation](https://gazebosim.org/api/sim/8/classgz_1_1sim_1_1systems_1_1MulticopterVelocityControl.html)
