# UAV-Avoidance

Docker development environment for the university research project on simulated civilian UAV navigation and collision avoidance. Task 1 provides a Gazebo Harmonic server, Python 3.12, and a shared workspace for two developers.

## Set up the CPU environment

Use a Linux amd64 Docker engine with the Compose plugin. On Windows, use Ubuntu in WSL2 with Docker available from that distribution. Keep the project in the WSL Linux filesystem. On a second computer, copy or check out the same project files and change into that copy before running the commands. A GitHub repository is unnecessary.

Run from the project root in your Ubuntu or Linux shell.

```bash
docker version
docker compose version
docker compose config --quiet
docker compose build
docker compose up -d --no-build dev
docker compose exec dev bash
```

The image defaults to UID and GID 1000. If either `id -u` or `id -g` reports a different value, set both values in the project-root `.env` before building. If `.env` already exists, edit the two entries in place. The command below creates a new file and refuses to overwrite an existing one.

```bash
( set -o noclobber; printf 'UAV_UID=%s\nUAV_GID=%s\n' "$(id -u)" "$(id -g)" > .env )
```

The container runs as `developer`, with a writable Python virtual environment at `/opt/venv`. The bind-mounted checkout is available at `/workspace` and includes `/workspace/results`. Files written there stay on the host after the container is recreated. Git ignores generated files under `results/`. Rebuild the image after changing the Dockerfile, requirements, or UID/GID mapping.

## Open in VS Code

In WSL, run `code .` from the project root. With the WSL and Dev Containers extensions available, choose **Dev Containers: Reopen in Container** from the Command Palette. The editor uses the CPU Compose service, the non-root `developer` user, and `/opt/venv/bin/python`. The Python extension installs on the container side. For a separate terminal while VS Code is attached, use `docker compose exec dev bash` from the WSL project root.

## Verify the CPU environment

```bash
docker compose config --quiet
docker compose -f compose.yaml -f compose.gpu.yaml config --quiet
docker compose exec -T dev cat /etc/os-release
docker compose exec -T dev python --version
docker compose exec -T dev python -m pip --version
docker compose exec -T dev python -c 'import sys; assert sys.prefix == "/opt/venv" and sys.prefix != sys.base_prefix; print(sys.executable)'
docker compose exec -T dev gz sim --version
docker compose exec -T dev bash tests/gazebo-smoke.sh
docker inspect --format 'user={{.Config.User}} privileged={{.HostConfig.Privileged}} gpu={{json .HostConfig.DeviceRequests}} devices={{json .HostConfig.Devices}}' "$(docker compose ps -q dev)"
docker compose exec -T dev bash -ec 'test ! -e /dev/dxg && test ! -e /dev/nvidia0 && test ! -e /dev/nvidiactl; echo "No NVIDIA device nodes"'
docker image inspect uav-avoidance-dev:task1 --format '{{.Size}} bytes'
```

The smoke script starts the empty world in server-only mode with a 100-iteration limit and a 30-second timeout, followed by a five-second termination grace period. It prints the simulator log, fails on warnings or errors, and checks that the world and physics system loaded.

Run the following in a Bash subshell to verify that the non-root user reads the checkout, writes an output with your host ownership, and reads the same output after recreation. Close any attached editor session before recreating the service.

```bash
(
  set -e
  before=$(docker compose ps -q dev)
  test -n "$before"
  probe=$(docker compose exec -T dev bash -ec '
    test "$(id -u)" -ne 0
    test -r /workspace/README.md
    path=$(mktemp /workspace/results/task1-probe.XXXXXX)
    printf "%s\n" "task1-persistent-output" > "$path"
    printf "%s\n" "$path"
  ')
  host_probe=${probe#/workspace/}
  trap 'rm -f -- "$host_probe"' EXIT
  owner=$(stat -c '%u:%g' "$host_probe")
  test "$owner" = "$(id -u):$(id -g)"
  docker compose up -d --no-build --force-recreate dev
  after=$(docker compose ps -q dev)
  test -n "$after" && test "$before" != "$after"
  persisted=$(docker compose exec -T dev cat "$probe")
  test "$persisted" = task1-persistent-output
  printf 'Output owner %s, container %s -> %s, persisted content %s\n' "$owner" "$before" "$after" "$persisted"
)
```

## Verify optional NVIDIA passthrough

The Docker engine must already support NVIDIA GPUs. The override requests one NVIDIA device with compute and utility capabilities. Run this one-off check while the CPU service stays up.

```bash
docker compose -f compose.yaml -f compose.gpu.yaml config --quiet
docker compose -f compose.yaml -f compose.gpu.yaml run --rm --no-deps dev nvidia-smi
```

To run the development service with the GPU reservation, use the merged configuration. Reapply the base configuration to switch back to CPU.

```bash
docker compose -f compose.yaml -f compose.gpu.yaml up -d --no-build dev
docker compose -f compose.yaml -f compose.gpu.yaml exec dev nvidia-smi
docker compose up -d --no-build dev
```

The GPU check covers passthrough and the driver utility. Task 1 uses headless Gazebo physics. GPU rendering, GUI forwarding, and CUDA workloads have separate requirements.

## Gazebo GUI on Windows with WSLg

Run these commands from the project root in a WSL2 Ubuntu shell with Docker Desktop WSL integration enabled. The GUI opens on the Windows desktop. The empty world should show a grid against a blue-gray background. The GUI uses the existing empty world and runs in the separate Compose project `uav-avoidance-gui`, so the CPU development service can stay running.

```bash
printf 'DISPLAY=%s\nWAYLAND_DISPLAY=%s\nXDG_RUNTIME_DIR=%s\n' "$DISPLAY" "$WAYLAND_DISPLAY" "$XDG_RUNTIME_DIR"
ls -l /mnt/wslg/.X11-unix/
docker image inspect uav-avoidance-dev:task1 >/dev/null 2>&1 || docker compose build dev
docker compose -p uav-avoidance-gui -f compose.yaml -f compose.gui.yaml build dev
docker compose -p uav-avoidance-gui -f compose.yaml -f compose.gui.yaml up -d --no-build dev
```

The GUI image extends the local Task 1 image and adds Ubuntu's `libqt5svg5` package for Gazebo's interface icons. Rebuild it after changing the base image. The GUI override uses Qt's X11 backend through WSLg's Xwayland socket and defaults to Mesa software rendering. It mounts only the X11 socket directory, read-only.

### Optional hardware acceleration

Use this only on a WSLg host that exposes `/dev/dxg` and `/usr/lib/wsl`. It recreates the GUI service with Mesa D3D12. The adapter string selects NVIDIA on a multi-GPU host. Omit the variable to use Mesa's default adapter, or substitute a substring of the desired adapter's name.

```bash
MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA docker compose -p uav-avoidance-gui -f compose.yaml -f compose.gui.yaml -f compose.gui.vgpu.yaml up -d --no-build dev
```

The vGPU override uses the Windows graphics driver through WSLg. The Task 1 NVIDIA compute override is a separate path and is unnecessary for the GUI. Check the renderer reported by Gazebo's Ogre 2 log. `D3D12 (...)` identifies the adapter in use. `llvmpipe` indicates CPU rendering.

```bash
docker compose -p uav-avoidance-gui -f compose.yaml -f compose.gui.yaml exec -T dev bash -c 'grep -E "GL_VERSION =|GL_VENDOR =|GL_RENDERER =" "$HOME/.gz/rendering/ogre2.log"'
docker compose -p uav-avoidance-gui -f compose.yaml -f compose.gui.yaml exec -T dev timeout 10s gz topic -e -t /world/task1_empty/stats -n 1
```

### Shut down or troubleshoot the GUI

Use the same shutdown command in either rendering mode. It removes the GUI Compose project and leaves the separate CPU service running.

```bash
docker compose -p uav-avoidance-gui -f compose.yaml -f compose.gui.yaml down
```

- If the window is missing, verify that `DISPLAY` is set and that its local X11 socket is present under `/mnt/wslg/.X11-unix/`. Check Windows Alt+Tab and the service logs with `docker compose -p uav-avoidance-gui -f compose.yaml -f compose.gui.yaml logs dev`. Avoid changing X-server access permissions.
- If the vGPU device is unavailable or Ogre cannot initialize its OpenGL context, reapply the software launch command with just `compose.yaml` and `compose.gui.yaml`. Software mode is slower, especially for larger scenes.
- If the window opens with a blank viewport, recreate the GUI service with the current `scenarios/empty.sdf`. Its SceneBroadcaster publishes the grid and background to the GUI.
- If icons fail to decode as SVGs, rebuild the GUI image and restart the service. Qt's container-local runtime directory message, the WorldStats QML layout warning, and the anti-aliasing fallback were nonfatal in the empty-world run.
- This setup is verified for Windows 11 with WSL2 and WSLg over X11. Native Wayland forwarding and rendering sensor workloads were outside this check.

See the [GUI verification record](docs/task3-gui-verification.md) for the actual renderer and simulator output.

## Civilian robotics demo world

[`scenarios/civilian_demo.sdf`](scenarios/civilian_demo.sdf) contains a 20 × 20 m rendered ground plane, a visible grid, a directional light, and an orange 0.6 m cube. The 1 kg cube starts at a center height of 1.2 m and falls under gravity onto the ground collision plane. Its expected resting center height is 0.3 m. Physics uses a 1 ms step. The ground, light, and cube are all defined in SDF using built-in primitives. [Gazebo Harmonic SDF world guide](https://gazebosim.org/docs/harmonic/sdf_worlds/)

### Validate and run headless

From the project root, with the CPU image built:

```bash
docker compose up -d --no-build dev
docker compose exec -T dev gz sdf -k scenarios/civilian_demo.sdf
docker compose exec -T dev bash -c 'env -u DISPLAY -u WAYLAND_DISPLAY timeout --kill-after=5s 30s gz sim -s -r --iterations 1500 -v 4 scenarios/civilian_demo.sdf'
docker compose exec -T dev bash tests/gazebo-smoke.sh
```

### Launch the WSLg demo

Build the GUI image as described above. Use the following software-rendering command from the WSL project root.

```bash
docker compose -p uav-avoidance-demo -f compose.yaml -f compose.gui.yaml run -d --no-deps --name uav-avoidance-demo dev gz sim -v 4 -r scenarios/civilian_demo.sdf
```

For NVIDIA acceleration, launch with both GUI overrides instead.

```bash
MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA docker compose -p uav-avoidance-demo -f compose.yaml -f compose.gui.yaml -f compose.gui.vgpu.yaml run -d --no-deps --name uav-avoidance-demo dev gz sim -v 4 -r scenarios/civilian_demo.sdf
```

Gazebo starts unpaused, so the cube may already be resting by the time the window opens. Omit `-r` to start paused, then press Play to observe the drop. To stop and remove the demo before relaunching:

```bash
docker stop uav-avoidance-demo
docker rm uav-avoidance-demo
docker compose -p uav-avoidance-demo -f compose.yaml -f compose.gui.yaml down
```

On December 3, 2026, `gz sdf -k` returned `Valid.`, and the 1,500-iteration headless run exited successfully with container networking disabled. A separate headless physics check sampled 101 cube poses and observed a center height of 1.198136 m early in the drop and 0.300000 m at rest. The original empty-world smoke test passed. Both WSLg rendering modes loaded the scene, with Ogre reporting llvmpipe (OpenGL 4.5) in software mode and D3D12 on the RTX 4050 (OpenGL 4.6) in hardware mode. The owner confirmed the cube and grid were visible. The world is limited to rigid-body visualization and basic physics experiments.

## OpenRobotics X3 passive demo

[`scenarios/x3_demo.sdf`](scenarios/x3_demo.sdf) places the OpenRobotics X3 UAV on a gridded ground plane with directional lighting. The asset is pinned to Fuel revision 4 and stored with its three referenced meshes and body texture in [`assets/drones/x3_uav/`](assets/drones/x3_uav/ATTRIBUTION.md). The import preserves the upstream physical parameters and uses local mesh paths and inline propeller colors. The model runs passively under gravity.

Run the following from the repository root with the existing Task 1 and GUI images built. The world resolves its model include from the simulation working directory in Gazebo Harmonic. `GZ_SIM_RESOURCE_PATH` points to the parent of the local model folder inside the container, independent of the host checkout path.

### Validate and run offline

```bash
docker compose exec -T dev gz sdf -k assets/drones/x3_uav/model.sdf
docker compose exec -T -w /workspace/scenarios dev gz sdf -k x3_demo.sdf
docker run --rm --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  -w /workspace/scenarios -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones \
  uav-avoidance-dev:task1 timeout --kill-after=5s 30s \
  gz sim -s -r --iterations 1500 -v 4 x3_demo.sdf
```

### Open in the NVIDIA-accelerated WSLg GUI

```bash
MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA docker compose -p uav-avoidance-x3 \
  -f compose.yaml -f compose.gui.yaml -f compose.gui.vgpu.yaml \
  run -d --no-deps --name uav-avoidance-x3 \
  -w /workspace/scenarios -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones \
  dev gz sim -v 4 -r x3_demo.sdf
```

Once Gazebo is open, this command frames the model for inspection.

```bash
docker exec uav-avoidance-x3 gz service -s /gui/move_to/pose \
  --reqtype gz.msgs.GUICamera --reptype gz.msgs.Boolean --timeout 5000 \
  --req 'pose: {position: {x: 0.62, y: -0.39, z: 1.06}, orientation: {x: -0.42615330, y: 0.12288688, z: 0.86117579, w: 0.24833131}}'
```

To shut down this demo:

```bash
docker stop uav-avoidance-x3
docker rm uav-avoidance-x3
docker compose -p uav-avoidance-x3 -f compose.yaml -f compose.gui.yaml down
```

Both SDF files passed validation. A second headless test with networking disabled ran for 5,000 iterations and returned the body and four rotor visuals with five local mesh references. Ogre 2 reported OpenGL 4.6 via D3D12 on the RTX 4050. The viewport capture and owner confirmed the orange body and all four propellers. The empty-world smoke test and the 1,500-iteration civilian demo regression both passed.

## Static environment demo

[`scenarios/environment_demo.sdf`](scenarios/environment_demo.sdf) displays three static primitives on a lit, gridded ground plane. Each reusable model directory has a `model.config` and a `model.sdf`. Visuals and collisions use the same primitive dimensions and pose. The models have ground-level origins and use matte materials with distinct colors.

| Local model | Geometry | Color |
| --- | --- | --- |
| `assets/environment/environment_box` | Box, 1.2 × 1.0 × 0.9 m | Teal |
| `assets/environment/environment_cylinder` | Cylinder, radius 0.38 m and height 1.25 m | Orange |
| `assets/environment/environment_wall` | Thin box, 3.2 × 0.22 × 1.6 m | Slate blue |

The world includes the model files using paths relative to `scenarios/`. Run the following commands from the project root with the existing CPU and GUI images built. The commands set the simulation working directory explicitly.

### Validate and run headless offline

```bash
docker compose exec -T -w /workspace/scenarios dev bash -ec '
for model in box cylinder wall; do gz sdf -k "../assets/environment/environment_$model/model.sdf"; done
gz sdf -k environment_demo.sdf
'
docker run --rm --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  -w /workspace/scenarios uav-avoidance-dev:task1 \
  timeout --kill-after=5s 30s gz sim -s -r --iterations 3500 -v 4 environment_demo.sdf
```

### Open in WSLg

```bash
MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA docker compose -p uav-avoidance-environment \
  -f compose.yaml -f compose.gui.yaml -f compose.gui.vgpu.yaml \
  run -d --no-deps --name uav-avoidance-environment -w /workspace/scenarios \
  dev gz sim -v 4 -r environment_demo.sdf
```

For software rendering, use the same command with the base and GUI Compose files and omit the NVIDIA adapter variable. Once Gazebo is open, the following camera pose frames all three models.

```bash
docker exec uav-avoidance-environment gz service -s /gui/move_to/pose \
  --reqtype gz.msgs.GUICamera --reptype gz.msgs.Boolean --timeout 5000 \
  --req 'pose: {position: {x: 3, y: -4.5, z: 3.9}, orientation: {x: -0.23221523, y: 0.12685841, z: 0.84630432, w: 0.46233324}}'
```

To stop the demo:

```bash
docker stop uav-avoidance-environment
docker rm uav-avoidance-environment
docker compose -p uav-avoidance-environment -f compose.yaml -f compose.gui.yaml down
```

All three model files and the world passed SDF validation. With networking disabled, a 3,500-iteration run exited with status 0. Across 145 pose snapshots from 0.019 to 2.467 simulated seconds, all three models retained their initial positions and identity orientations within a tolerance of `1e-12` per component. The owner confirmed all three shapes in the GUI with D3D12 on the RTX 4050. The empty-world smoke test and bounded civilian and X3 demo runs passed. The static check covered gravity and time stepping. Contact response under an applied load was outside this test.

## Combined passive visualization demo

[`scenarios/passive_demo.sdf`](scenarios/passive_demo.sdf) places the passive OpenRobotics X3 beside the teal box, orange cylinder, and slate-blue wall on the same lit, gridded ground plane. The four models are spaced for inspection. The X3 uses its original mass, inertia, joints, and collision geometry and settles under gravity. See the [X3 attribution and provenance](assets/drones/x3_uav/ATTRIBUTION.md).

The reusable SDF models live in `assets/environment/` and `assets/drones/`. The `models/` directory is reserved for future machine-learning artifacts. From the repository root with the existing CPU and GUI images built, run:

### Validate and run offline

```bash
docker compose exec -T -w /workspace/scenarios dev gz sdf -k passive_demo.sdf
docker run --rm --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  -w /workspace/scenarios -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones \
  uav-avoidance-dev:task1 timeout --kill-after=5s 30s \
  gz sim -s -r --iterations 4500 -v 4 passive_demo.sdf
```

### Open in the NVIDIA-accelerated WSLg GUI

```bash
MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA docker compose -p uav-avoidance-passive \
  -f compose.yaml -f compose.gui.yaml -f compose.gui.vgpu.yaml \
  run -d --no-deps --name uav-avoidance-passive \
  -w /workspace/scenarios -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones \
  dev gz sim -v 4 -r passive_demo.sdf
```

Once Gazebo opens, frame the four models together:

```bash
docker exec uav-avoidance-passive gz service -s /gui/move_to/pose \
  --reqtype gz.msgs.GUICamera --reptype gz.msgs.Boolean --timeout 5000 \
  --req 'pose: {position: {x: 2.9, y: -4, z: 3.2}, orientation: {x: -0.22611070, y: 0.12308442, z: 0.84869737, w: 0.46199238}}'
```

To stop the combined demo:

```bash
docker stop uav-avoidance-passive
docker rm uav-avoidance-passive
docker compose -p uav-avoidance-passive -f compose.yaml -f compose.gui.yaml down
```

All five worlds and four reusable model SDFs passed validation. The network-disabled combined run completed 4,500 iterations and returned the ground, light, X3 and its four rotor visuals, and all three static models. Ogre 2 reported OpenGL 4.6 with D3D12 on the RTX 4050. The empty-world smoke test and the bounded civilian, X3, and static environment runs passed. Verification covered passive loading and visualization.

## Automated headless regression suite

Run from the project root with the existing CPU image built.

```bash
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-dev:task1 python -B tests/gazebo-regression.py
```

The one-off container uses the CPU image, a read-only checkout, and no external network. Gazebo Transport uses loopback and a unique partition for each server. This keeps the suite independent of the running development service and GUI demos.

The Python standard-library runner checks model manifests, world includes, the X3 meshes, and the COLLADA body texture reference. It validates all five worlds and four reusable models with `gz sdf -k`, then runs Gazebo in server-only mode for 100 requested iterations on the empty world and 3,000 on each demo. Each server run has a 30-second timeout. The X3 and combined demos also query Gazebo for the body and four rotor visuals and verify their resolved local mesh filenames. The runner checks exit codes and logs and prints one PASS or FAIL per check followed by the total and elapsed time. Any failed check yields exit status 1.

The suite covers local resource resolution and passive simulator startup and shutdown. Use the GUI instructions above for visual appearance checks.

## Python simulation data foundation

The package under `src/uav_avoidance/` uses Python 3.12 and the standard library. Run it from the source tree with `PYTHONPATH=/workspace/src` inside the existing container.

| Module | Purpose |
| --- | --- |
| `state.py` | Frozen, typed records for observations |
| `state_reader.py` | Read-only interface for a single run and world |
| `errors.py` | Invalid-record, unavailable-data, and read-timeout exceptions |
| `adapters/mock.py` | In-memory reader with fixed snapshots and simulated deadlines |
| `analysis/` | Package namespace for simulator-independent analysis |

Simulation timestamps use integer nanoseconds. A model identity includes its run, world, entity ID, and name, since numeric entity IDs can be reused. Positions are in metres, with an explicit reference frame and body frame. Orientations use a unit quaternion in `(x, y, z, w)` order, rotating body-frame vectors into the reference frame. Validation uses an absolute norm tolerance of `1e-6` and preserves the supplied quaternion.

A pose sample can have a position, an orientation, or both. Statistics can report iterations, paused state, step size, real time, and real-time factor. In both records, `None` means an unavailable optional measurement. Zero and `False` are valid values. Invalid observation values raise `InvalidRecordError`. Consumers handle `DataUnavailableError` when an entire requested observation is unavailable and `ReadTimeoutError` when its deadline expires. A successful inventory can be empty. Reader timeouts are wall-clock seconds, with zero permitting an immediate read.

Run the standard-library unit tests and the existing offline Gazebo regression suite from the repository root:

```bash
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  python -B -m unittest discover -s tests -v

docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-dev:task1 python -B tests/gazebo-regression.py
```

## Read-only Gazebo Transport inspection

The [Gazebo adapter](src/uav_avoidance/adapters/gazebo_transport.py) uses the official Gazebo Transport 13 and Messages 10 Python bindings already installed in the container. Use `/usr/bin/python3` with `PYTHONPATH=/workspace/src` inside the container. The isolated project venv keeps its system site-packages disabled. Gazebo imports happen when the adapter connects, so the records and mock reader also work in that venv.

Set `GZ_PARTITION` and `GZ_IP` before initializing Gazebo Transport. For an isolated run with reader and server in the same container, use the same unique partition and `GZ_IP=127.0.0.1` for both.

```python
from uav_avoidance.adapters.gazebo_transport import GazeboTransportReader

with GazeboTransportReader("civilian_demo", timeout_s=3.0) as reader:
    print(reader.discover_worlds(timeout_s=2.0))
    models = reader.list_models(timeout_s=2.0)
    print(models)
    print(reader.read_clock(timeout_s=2.0))
    print(reader.read_statistics(timeout_s=2.0))
    cube = next(model for model in models if model.name == "drop_cube")
    print(reader.read_pose(cube, timeout_s=2.0))
```

Discovery uses the `/gazebo/worlds` getter. Omit the world name to select the sole discovered world. If several worlds are found, supply a name from the listed choices. Inventory uses the selected world's `scene/info` getter and returns top-level `ModelIdentity` records. Each reader assigns its own run ID. Reconnect to give a new simulation session its own identity scope.

Clock, statistics, and pose reads take one message from `/world/<world>/clock`, `/world/<world>/stats`, or `/world/<world>/pose/info`. Each call unsubscribes when it finishes or times out. Pose reads require a top-level model from the latest inventory and use the pose frame's simulation timestamp, expressed in integer nanoseconds. Separate reads can represent different simulation steps.

A successful empty inventory returns an empty tuple. A received pose frame without the requested model raises `DataUnavailableError`, while no frame by the deadline raises `ReadTimeoutError`. Native service timeouts use millisecond precision. Use a context manager or call `close()` to release the node. [Gazebo Transport Python API](https://gazebosim.org/api/transport/13/python.html)

For protobuf time fields, a present message with zero seconds and nanoseconds becomes 0 ns. An absent optional time or pose field becomes `None`. Absent simulation time makes the observation unavailable. Iteration count, paused, and real-time factor are proto3 scalars without field presence, so the adapter preserves the values decoded from Gazebo, including 0 and `False`. Orientation, when present, is validated as a unit quaternion. This interface provides individual observations for passive inspection.

From the repository root, run the integration checks with the simulator and reader in the same disposable, network-disabled container. This checks protobuf zero and absent fields and compares the civilian cube's early fall and settled height with the known drop behavior.

```bash
(
  set -e
  for world in empty civilian_demo; do
    docker run --rm --pull=never --network none --init \
      --mount "type=bind,source=$PWD,target=/workspace,readonly" \
      -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
      /usr/bin/python3 -B tests/gazebo-transport-integration.py "$world"
  done
)
```

The unit test and Gazebo regression commands in [Python simulation data foundation](#python-simulation-data-foundation) also apply to this adapter.

## Generic physics data export

[The export module](src/uav_avoidance/analysis/export.py) uses Python 3.12 and the standard library. Wrap each simulation timestamp, pose, or statistics observation in an `ExportRecord(run_id, world_name, observation)` to attach its source identity. For poses, that identity must match the enclosed model. Pass an iterable of records and a file path to `write_csv` or `write_ndjson`. Use `read_csv` or `read_ndjson` to validate the schema and reconstruct the records in file order.

### Schema version 1

Every record has the same fields. The following groups list the fields in CSV header order. NDJSON uses the same field names and writes one UTF-8 JSON object per line.

| Applies to | Fields | Representation |
| --- | --- | --- |
| All records | `schema_version`, `record_type`, `run_id`, `world_name`, `simulation_time_ns` | Version integer `1`, type `clock`, `pose`, or `statistics`, run and world strings, and integer simulation time in nanoseconds |
| Pose identity and frames | `entity_id`, `model_name`, `reference_frame`, `body_frame` | Run-scoped integer entity ID and strings naming the model and two coordinate frames |
| Pose position | `position_x_m`, `position_y_m`, `position_z_m` | Cartesian coordinates in metres in the right-handed reference frame |
| Pose orientation | `orientation_qx`, `orientation_qy`, `orientation_qz`, `orientation_qw` | Unit quaternion rotating body-frame vectors into the reference frame |
| Statistics | `iterations`, `paused`, `step_size_ns`, `real_time_ns`, `real_time_factor` | Integer iteration count, boolean paused status, integer time values in nanoseconds, and dimensionless real-time factor |

Clock records use only the common fields. Pose records include at least one complete position or quaternion group. Statistics fields are individually optional. Unavailable and inapplicable fields are empty cells in CSV and `null` in NDJSON. CSV booleans are `true` and `false`, while integers such as `0` are written as decimal digits. An empty export is a header-only CSV or an empty NDJSON file. For exact large timestamps, use an integer-capable NDJSON reader or import CSV time columns as integer or text. Tools using binary64 for every number may round integers above `2**53`.

Writers consume the iterable once and replace the destination after a successful write. The parent directory must already exist. File errors surface as `OSError` subclasses, and invalid records or schemas raise `InvalidRecordError`. Readers return an in-memory tuple. The exporter preserves the supplied observations and frames as recorded.

### Reproduce the falling-cube exports

From the repository root with the CPU development service running, execute the following to replay two previously measured time and height pairs from the same `civilian_demo` run. The example assigns a replay-local run and entity ID, uses zero for the nominal horizontal position, and leaves the unreported orientation empty. It writes both files to the ignored `results/` directory and reads them back for comparison.

```bash
docker compose exec -T -e PYTHONPATH=/workspace/src dev python -B - <<'PYTHON'
from pathlib import Path

from uav_avoidance.analysis.export import ExportRecord, read_csv, read_ndjson, write_csv, write_ndjson
from uav_avoidance.state import CartesianPosition, CoordinateFrame, ModelIdentity, PoseSample, SimulationTimestamp

run_id, world_name = "task5-4-civilian-replay", "civilian_demo"
model = ModelIdentity(run_id, world_name, 0, "drop_cube")
frame = CoordinateFrame(world_name, "drop_cube")
samples = ((19_000_000, 1.198136), (1_043_000_000, 0.299962))
records = tuple(
    ExportRecord(
        run_id, world_name,
        PoseSample(model, SimulationTimestamp(time_ns), frame, position=CartesianPosition(0.0, 0.0, z_m)),
    )
    for time_ns, z_m in samples
)

for suffix, write, read in (("csv", write_csv, read_csv), ("ndjson", write_ndjson, read_ndjson)):
    path = Path("results") / f"task5-5-falling-cube.{suffix}"
    write(path, records)
    restored = read(path)
    assert restored == records
    print(f"{path}: {len(restored)} pose records verified")
    for record in restored:
        pose = record.observation
        print(f"  {pose.timestamp.nanoseconds} ns, Z = {pose.position.z:.6f} m")
PYTHON
```

The export tests use fixed `MockStateReader` data and run with the [Python unit tests](#python-simulation-data-foundation). Run the [headless Gazebo regression suite](#automated-headless-regression-suite) separately to verify the simulation worlds and local assets.

## End-to-end physics data verification

From the repository root, run all Task 5 checks using the existing CPU image.

```bash
time docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-dev:task1 bash tests/task5-checks.sh
```

The runner uses the system Python for the native Gazebo bindings. It runs the Python unit tests, probes the empty and falling-cube worlds, then runs the existing headless regression suite. The checkout is mounted read-only and the container has no external network. The reader and headless server share loopback and a unique Gazebo Transport partition for each world. Each probe has a 30-second outer deadline and a five-second grace period before forced termination. On a successful run the reader closes, the test removes its temporary export files, and it reaps the server. Docker removes the test container when the command exits.

| Check | Verified result |
| --- | --- |
| Python unit tests | 57 passed in 0.028 s |
| Empty world | Discovered `task1_empty`, returned an empty inventory, and exported live clock and statistics records |
| Falling-cube world | Discovered `civilian_demo`, returned `ground_plane` and `drop_cube`, and exported live clock, statistics, and two cube poses |
| Cube physics | Z = 1.199971 m at 2,000,000 ns and Z = 0.299952 m at 1,017,000,000 ns |
| CSV and NDJSON | Both recreated the exact records in order. Each format read back two live records and one fixture in the empty case, and four live records in the cube case |
| Expected errors | Missing providers raised `ReadTimeoutError` in 0.253 s and 0.250 s. Unavailable worlds and closed readers raised `DataUnavailableError`. Both writers rejected an invalid record with `InvalidRecordError` and a missing parent directory with `FileNotFoundError`. A failed write preserved the previous export |
| Offline Gazebo regression | 15 passed in 24.69 s |
| Total wall time | 30.739 s, including Docker startup and cleanup |

The live records preserve the observations exactly as received. A separately labeled protobuf fixture exercises a missing real-time field alongside a zero timestamp, a zero step size, and a false paused value. Live clock, statistics, and pose calls can sample different simulation steps. Exact sampling times vary between runs. The cube check uses a 1 cm tolerance for free fall and settled height, and requires its early sample within 380 simulated milliseconds. A heavily loaded host can miss that window.

## Reproducibility and version records

The Ubuntu 24.04 image index is pinned by digest. The OSRF signing key is verified against its recorded SHA-256, scoped to the official Gazebo APT source, and installed inside the image. The Harmonic metapackage, Sim CLI, and Sim runtime are pinned. Python is constrained to Ubuntu's `python3.12` package line. The Ubuntu patch revisions for Python, pip, Git, curl and CA certificates, and Ubuntu and Gazebo transitive APT packages come from their live repositories. This allows security updates but can change package revisions on a fresh build. The Gazebo pins require the corresponding versions to remain available from OSRF. Any future Python packages should use exact versions and hashes, which the image enforces at install time. VS Code and its extensions use locally installed versions.

See the [verified environment and outputs](docs/task1-verification.md) and the [complete installed APT package manifest](docs/task1-packages.tsv) for the recorded build. Compare another build against the reference manifest with the following command.

```bash
docker compose exec -T dev dpkg-query -W -f='${binary:Package}\t${Version}\n' | LC_ALL=C sort | diff -u docs/task1-packages.tsv -
```

Stop the project service with `docker compose down`. The local image and bind-mounted data stay available.

## Official references

- [Gazebo Harmonic installation on Ubuntu](https://gazebosim.org/docs/harmonic/install_ubuntu/)
- [Gazebo server-only execution](https://gazebosim.org/docs/harmonic/getstarted/)
- [Docker Compose GPU reservations](https://docs.docker.com/compose/how-tos/gpu-support/)
- [Docker Desktop GPU support on Windows](https://docs.docker.com/desktop/features/gpu/)
- [VS Code non-root Dev Containers](https://code.visualstudio.com/remote/advancedcontainers/add-nonroot-user)
- [Microsoft WSLg container integration](https://github.com/microsoft/wslg/blob/main/samples/container/Containers.md)
- [Microsoft WSLg GPU adapter selection](https://github.com/microsoft/wslg/wiki/GPU-selection-in-WSLg)
- [Docker Desktop WSL integration](https://docs.docker.com/desktop/features/wsl/)
- [Gazebo Harmonic graphics troubleshooting](https://gazebosim.org/docs/harmonic/troubleshooting/)
- [Gazebo Harmonic server configuration and scene broadcasting](https://gazebosim.org/api/sim/8/server_config.html)
