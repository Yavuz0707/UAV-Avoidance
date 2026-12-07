# Task 12 civilian scenario infrastructure verification

## Scope and scene inventory

All six worlds in the [scenario catalog](../scenarios/catalog.json) are classified as `visualization_only`. They support offline scene inspection in Gazebo Harmonic with the existing CPU and WSLg images. Each uses the shared arena ground and lighting, blue start disc, amber destination square, and static OpenRobotics X3 display. The [README](../README.md#civilian-scenario-catalog) describes the catalog and links the scene instructions.

| World | Scene contents | Completed headless run |
| --- | --- | ---: |
| `civilian_static_obstacles` | Three solid boxes | 2,000 steps |
| `civilian_narrow_passage` | Two walls, two boxes, and a 1.50 m geometric gap between the wall faces | 2,000 steps |
| `civilian_moving_crossing` | Two solid boxes and a crate moving across the marker alignment | 9,000 steps |
| `civilian_moving_parallel` | Two solid boxes and a crate moving parallel to the marker alignment in an offset lane | 9,000 steps |
| `civilian_restricted_zones` | Two solid boxes and two translucent red zones | 2,000 steps |
| `civilian_multiple_obstacles` | Two solid boxes, two walls, a solid cylinder, two translucent red zones, and a moving crate | 9,000 steps |

The animated worlds use the same local [crate mesh](../assets/environment/visualization_crate/crate.dae) with predefined eight-second loops. The crate motion is independent of the static X3. The zones, reference markers, and animated crate have no collision geometry.

## Completed verification

- Tasks 12.1–12.5 completed the bounded, network-disabled headless runs shown above using DART at a 1 ms timestep. The project owner manually inspected the six scenes in WSLg. Viewport captures in the animated worlds showed the crate changing position.
- Task 12.6 passed `gz sdf -k` for all six worlds, with each check run from its world directory to resolve relative includes. The catalog validated all six entries and the discovery CLI listed ten other SDF worlds. The existing arenas retain their separate catalog.
- The Task 12.6 offline Python suite passed 98 tests, including eight scenario-catalog tests and seven arena tests. The catalog tests covered adding a new entry without changing the loader, missing files, duplicate identifiers, invalid metadata, path restrictions, and inventory mismatches.
- Task 12.6 confirmed that all 158 pre-existing experiment files retained their SHA-256 checksums. Generated results stay outside the commit.

The original GUI runs reported Qt layout and anti-aliasing warnings. The rigid crate mesh also produced a missing-skeleton warning, while its waypoint animation rendered successfully. The evidence above records the earlier verification runs.

## Experiment-readiness limits

These visualization scenes contain no learning interface. An RL experiment would need a seeded reset protocol, synchronized observations and simulation steps, a defined action interface, and explicit reward, episode, and outcome definitions. The marker pads do not define a route or a success condition.

Visual overlap with the crate or a restricted zone does not produce a contact event or a zone-entry measurement. The narrow passage dimensions describe its geometry and do not establish operational clearance. A defensible evaluation would also need documented measurement procedures, reproducibility checks, and independent held-out cases. The current results support visual inspection and offline loading only.
