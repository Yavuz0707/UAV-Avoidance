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

## Upstream civilian quadcopter demonstration

The Gazebo Sim 8.15.0 package includes the official `quadcopter.sdf` motor-model example. The launcher verifies that packaged file against the SHA-256 of the version-tagged upstream source. It changes only the X3 include URI in a scratch copy so Fuel revision 4 resolves to the repository's [local X3 asset](assets/drones/x3_uav/ATTRIBUTION.md). The stock motor systems, settings, and example inputs are used. The packaged Fuel URL requires either network access or a populated Fuel cache. In the earlier empty-cache offline run, Gazebo logged an unresolved model URI despite returning exit code zero. [Gazebo Sim 8.15.0 quadcopter example](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/examples/worlds/quadcopter.sdf)

### Reproduce the headless check

From the repository root in WSL, use the existing CPU image. The checkout is mounted read-only and the results directory is mounted separately. The launcher requires a clean SDF validation result before starting the bounded server run. It checks scene assets, DART initialization, all four motor systems, sampled rise and return, and clean shutdown. It uses the read-only Gazebo adapter for observations and checks the NDJSON export by reading it back. Each run with `--results` keeps the versioned summary, observations, and Gazebo log in a fresh ignored results directory.

```bash
docker run --rm --pull=never --network none \
  --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount "type=bind,source=$PWD/results,target=/workspace/results" \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  /usr/bin/python3 -B tests/upstream-quadcopter-demo.py --results /workspace/results
```

### Open the WSLg inspection view

Run from the repository root in a WSLg shell with the existing GUI image and `DISPLAY` set. The window starts paused for inspection. Use Gazebo's Play control to observe the scene, and close the window to remove the disposable container. The GUI launcher prepares the same world and leaves the input sequence to the headless check or to the upstream example instructions.

```bash
docker run --rm -it --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount type=bind,source=/mnt/wslg/.X11-unix,target=/tmp/.X11-unix,readonly \
  -e DISPLAY -e QT_QPA_PLATFORM=xcb -e LIBGL_ALWAYS_SOFTWARE=1 \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:gui \
  /usr/bin/python3 -B tests/upstream-quadcopter-demo.py --gui
```

### Observations and interpretation

| Evidence | Initial model-origin height | Highest sampled height | Final sampled height |
| --- | ---: | ---: | ---: |
| Task 9.2 offline probe | 0.053909 m at 0.607 s | 0.209027 m at 1.451 s | 0.054997 m at 2.234 s |
| Task 9.3 launcher verification | 0.053907 m at 0.605 s | 0.183158 m at 1.483 s | 0.054997 m at 2.214 s |

The Task 9.2 probe verified 92 NDJSON observations in a temporary directory. Those raw samples were ephemeral and the recorded summary did not expose orientation. The Task 9.3 launcher retained 86 observations, including 84 world-relative model poses. The sampled quaternions stayed effectively at identity. The maximum sampled rotation from world-frame identity was `1.56e-17 rad`, and the maximum horizontal displacement from the initial sample was `7.72e-18 m`, both at floating-point scale in this run. The simulator reported a 1 ms step and exited cleanly after loading all four motor systems. The owner separately confirmed rendering, position inspection, and simulation execution in WSLg, with an indicated real-time factor of about 0.918–0.938.

These are model-origin positions and sampled peaks. Stock input publication and pose reads use separate Transport operations, so command application and pose timestamps are not synchronized per physics step. The sampled peaks differed by about 26 mm. The two runs reproduce the rise and return, while peak-height repeatability and exact command-to-motion timing remain unestablished. The stock motor inputs demonstrate a rise and return in an empty scene. Stabilization, obstacle clearance, and behavior outside this demonstration remain unverified. The example motor parameters have no independent calibration against a physical X3 in this project.

The next research stage should define a simulation-only measurement protocol for repeatable input timing, pose and attitude coverage, and bounded response criteria. Claims about physical fidelity or accidental-contact behavior need independent reference measurements, uncertainty estimates, and traceable acceptance criteria.

## Standard stabilized X3 demonstration

The offline Gazebo Sim 8.15.0 velocity-control example used the local X3 Fuel revision 4 asset with the upstream controller settings and a **4 ms** physics step. The bounded headless run initialized four motor systems and the stock velocity controller. It recorded **385 observations**, including **379 poses**. After the stock zero-body-velocity input, the sampled model-origin height stayed between **0.385614 and 0.386742 m** for two seconds, an altitude span of **1.13 mm**.

The owner's WSLg inspection confirmed model rendering and simulation execution with the X3 grounded. The measured airborne hover came from the headless run. Absolute position hold, disturbance rejection, autonomous obstacle avoidance, and real-world flight validation remain unverified. See the [Task 11 verification record](docs/task11-verification.md) for configuration, measurements, and limitations.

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

## Static civilian arenas

The [arena catalog](scenarios/arenas/catalog.json) records the unique world IDs, intended uses, and obstacle instances. All four worlds use the same directional lighting, grid, and gray 20 × 20 m ground visual. Their right-handed world frame has Z up, with positions in metres and rotations in radians. The ground collision is at Z = 0. The common [ground model](assets/environment/arena_ground/model.sdf) offsets the rendered surface slightly below the grid to avoid overlapping surfaces. Obstacles use the existing local teal box, orange cylinder, and slate-blue wall assets. [Gazebo Harmonic SDF world guide](https://gazebosim.org/docs/harmonic/sdf_worlds/) · [SDFormat world and include reference](https://sdformat.org/spec/1.10/world/)

| Arena ID | Contents and purpose |
| --- | --- |
| `arena_empty` | Ground, light, and grid for baseline inspection |
| `arena_single` | One box centered on the world origin |
| `arena_multiple` | Two boxes, two cylinders, and one wall for mixed-scene inspection |
| `arena_inspection_holdout` | One box, cylinder, and wall with separate placements and rotated geometry for an independent manual inspection layout |

The held-out designation reserves a layout for visual inspection. It does not define a train/test split or establish generalization. These worlds contain static geometry for passive inspection. The ground visual and grid do not define enclosing boundaries.

### Validate and run offline

Run from the project root with the existing Task 1 CPU image. The command syntax-checks each arena and runs it for 2,000 iterations at a 1 ms step. Review the server log for the named world's initialization, clean shutdown, and any error diagnostics.

```bash
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  -w /workspace/scenarios/arenas -e GZ_IP=127.0.0.1 \
  uav-avoidance-dev:task1 bash -ec '
    for sdf in arena_empty.sdf arena_single.sdf arena_multiple.sdf arena_inspection_holdout.sdf; do
      gz sdf -k "$sdf"
      GZ_PARTITION="arena-check-${sdf%.sdf}" \
        timeout --kill-after=3s 15s gz sim -s -r --iterations 2000 -v 4 "$sdf"
    done
  '
```

The offline acceptance run validated the four worlds and all four referenced model files. Each arena initialized with DART, returned the expected model names and poses, and shut down cleanly after 2,000 iterations. Two samples of each static model showed zero translational displacement.

### Open an arena in WSLg

From the project root in a WSLg shell, define the command below with the existing GUI image and `DISPLAY` set. Run one arena at a time and close its window to remove the disposable container.

```bash
inspect_arena() {
  docker run --rm -it --pull=never --network none \
    --mount "type=bind,source=$PWD,target=/workspace,readonly" \
    --mount type=bind,source=/mnt/wslg/.X11-unix,target=/tmp/.X11-unix,readonly \
    -w /workspace/scenarios/arenas \
    -e DISPLAY -e QT_QPA_PLATFORM=xcb -e LIBGL_ALWAYS_SOFTWARE=1 \
    -e GZ_IP=127.0.0.1 -e GZ_PARTITION="arena-view-$1" \
    uav-avoidance-dev:gui gz sim -v 4 -r "$1.sdf"
}

inspect_arena arena_empty
inspect_arena arena_single
inspect_arena arena_multiple
inspect_arena arena_inspection_holdout
```

## Civilian static-obstacle visualization

[`civilian_static_obstacles.sdf`](scenarios/civilian_static_obstacles.sdf) defines a separate static scene with the world ID `civilian_static_obstacles`. It shares the arena ground, grid, directional lighting, and right-handed Z-up coordinates. Positions below are model origins in metres. The box yaw values are in radians.

| Object | Asset or geometry | World position `(x, y, z)` |
| --- | --- | --- |
| `arena_ground` | Shared 20 × 20 m ground model | `(0, 0, 0)` |
| `box_west` | Local teal box, yaw 0 | `(-2.4, -0.4, 0)` |
| `box_center` | Local teal box, yaw 0.55 | `(0.3, 1.3, 0)` |
| `box_east` | Local teal box, yaw −0.30 | `(2.6, -1.8, 0)` |
| `start_marker` | Blue disc, 1.4 m diameter | `(-5, -2.5, 0)` |
| `destination_marker` | Amber square, 1.4 m per side | `(5, 2.5, 0)` |
| `x3_display` | Local X3 Fuel revision 4, fixed above the start marker | `(-5, -2.5, 0.075)` |
| `sun` | Shared arena-style directional light | `(0, 0, 10)` |

The markers are visual pads without collision geometry. The local X3 is made static at the world include. The markers designate locations for inspection; the scene defines neither a route nor a destination success condition. The four existing arenas keep their own catalog entries.

The network-disabled CPU check validated the scenario and its three referenced SDFs. Gazebo initialized with DART, returned the seven expected model names and both marker visuals, resolved five X3 mesh references and the body texture locally, and exited cleanly after 2,000 steps at a 1 ms timestep. Two X3 pose samples agreed exactly.

From the repository root in WSLg, open the scene with the existing GUI image. Zoom out if either marker is outside the initial view, and close the window to remove the disposable container.

```bash
docker run --rm -it --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount type=bind,source=/mnt/wslg/.X11-unix,target=/tmp/.X11-unix,readonly \
  -w /workspace/scenarios -e DISPLAY -e QT_QPA_PLATFORM=xcb -e LIBGL_ALWAYS_SOFTWARE=1 \
  -e GZ_IP=127.0.0.1 -e GZ_PARTITION=civilian-static-obstacles-gui \
  -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones \
  uav-avoidance-dev:gui gz sim -v 4 -r civilian_static_obstacles.sdf
```

## Civilian narrow passage visualization

[`civilian_narrow_passage.sdf`](scenarios/civilian_narrow_passage.sdf) defines the world ID `civilian_narrow_passage`. It uses the same ground, grid, light, and marker styling as the static-obstacle scene. The passage is 3.2 m long along the world X axis, with **1.50 m between the inner wall faces**. The width is a geometric measurement for visual inspection.

| Object | Asset or geometry | World position `(x, y, z)` in metres |
| --- | --- | --- |
| `arena_ground` | Shared arena ground | `(0, 0, 0)` |
| `wall_north`, `wall_south` | Two slate-blue wall models, aligned along X | `(0, 0.86, 0)`, `(0, -0.86, 0)` |
| `box_northwest`, `box_southwest` | Two teal box models outside the passage entrance | `(-2.5, 1.58, 0)`, `(-2.5, -1.58, 0)` |
| `start_marker` | Blue disc, 1.4 m diameter | `(-5, 0, 0)` |
| `destination_marker` | Amber square, 1.4 m per side | `(5, 0, 0)` |
| `x3_display` | Local X3 Fuel revision 4, fixed above the start marker | `(-5, 0, 0.075)` |
| `sun` | Shared arena-style directional light | `(0, 0, 10)` |

The marker pads are visual only and the X3 is static. A network-disabled headless run validated the world and all four referenced SDF assets. Gazebo returned the eight expected models, resolved both marker visuals and the X3's local meshes and texture, and completed 2,000 iterations at a 1 ms step with DART. The sampled X3 pose stayed fixed. This scene defines no route or traversal test, and the geometric width does not establish vehicle clearance.

From the repository root in WSLg, open the scene with the existing GUI image. Zoom out to see both markers and the full passage.

```bash
docker run --rm -it --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount type=bind,source=/mnt/wslg/.X11-unix,target=/tmp/.X11-unix,readonly \
  -w /workspace/scenarios \
  -e DISPLAY -e QT_QPA_PLATFORM=xcb -e LIBGL_ALWAYS_SOFTWARE=1 \
  -e GZ_IP=127.0.0.1 -e GZ_PARTITION=civilian-narrow-passage-gui \
  -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones \
  uav-avoidance-dev:gui gz sim -v 4 -r civilian_narrow_passage.sdf
```

## Civilian moving-object visualization

The two worlds share the 20 × 20 m arena ground, grid, directional light, and right-handed Z-up frame. Each contains the teal box instances `box_northwest` at `(-2.5, 1.25, 0)` and `box_southeast` at `(2.5, -1.25, 0)`. The blue start disc is at `(-5, 0, 0)` and the amber destination square is at `(5, 0, 0)`. The local X3 is fixed at `(-5, 0, 0.075)`. Positions are in metres.

| World ID and SDF | Motion of `moving_crate` |
| --- | --- |
| [`civilian_moving_crossing`](scenarios/civilian_moving_crossing.sdf) | Crosses the marker alignment along Y from `(0, -3)` to `(0, 3)` and back. |
| [`civilian_moving_parallel`](scenarios/civilian_moving_parallel.sdf) | Moves along X in an offset lane from `(-3, 2.6)` to `(3, 2.6)` and back. |

The pink crate uses a [local, project-authored COLLADA mesh](assets/environment/visualization_crate/crate.dae) without textures. Its SDFormat actor starts with the simulation, reaches the opposite endpoint at 4 simulated seconds, and returns at 8 seconds before looping. The motion uses predefined waypoints independent of the X3. The crate is a visual actor without collision geometry, and the markers provide location references. The scenes do not measure contact, clearance, or traversal. The motion is visible in the rendered viewport; a headless server-only run checks world initialization. Gazebo Sim 8.15 may warn that the rigid crate mesh has no skeleton. Its waypoint animation works without one. [Gazebo Harmonic actors](https://gazebosim.org/docs/harmonic/actors/)

From the repository root in WSLg, launch either scene using the existing software-rendered GUI image. Close the window before running the next command. If needed, zoom out to see the full start disc and crate motion.

```bash
view_moving_scene() {
  docker run --rm -it --pull=never --network none \
    --mount "type=bind,source=$PWD,target=/workspace,readonly" \
    --mount type=bind,source=/mnt/wslg/.X11-unix,target=/tmp/.X11-unix,readonly \
    -w /workspace/scenarios \
    -e DISPLAY -e QT_QPA_PLATFORM=xcb -e LIBGL_ALWAYS_SOFTWARE=1 \
    -e GZ_IP=127.0.0.1 -e GZ_PARTITION="$1-gui" \
    -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones \
    uav-avoidance-dev:gui gz sim -v 4 -r "$1.sdf"
}

view_moving_scene civilian_moving_crossing
view_moving_scene civilian_moving_parallel
```

Both scenes passed `gz sdf -k` and completed 9,000 offline server iterations at the 1 ms timestep using DART. Four WSLg viewport captures per scene showed the pink crate moving while the boxes, markers, and X3 stayed fixed.

## Civilian restricted-zone visualization

[`civilian_restricted_zones.sdf`](scenarios/civilian_restricted_zones.sdf) defines a separate world with the shared 20 × 20 m arena ground, grid, and directional light. Object centers and model origins below are in world metres with Z up.

| Object | Geometry or asset | World position `(x, y, z)` |
| --- | --- | --- |
| `restricted_zone_north` | Red box volume, 2.4 × 1.6 × 1.2 m | `(-0.8, 2.25, 0.62)` |
| `restricted_zone_south` | Red cylinder volume, 1.9 m diameter and 1.3 m tall | `(1, -2.35, 0.67)` |
| `box_west`, `box_east` | Two solid teal boxes from the existing environment model | `(-2.7, -1.3, 0)`, `(2.9, 1.5, 0)` |
| `start_marker`, `destination_marker` | Blue disc and amber square | `(-5, 0, 0)`, `(5, 0, 0)` |
| `x3_display` | Local X3 Fuel revision 4, fixed above the start marker | `(-5, 0, 0.075)` |

Both zone volumes use SDFormat transparency of 0.60, have no collision geometry, and cast no shadows. They serve as visual annotations. The scene measures neither zone entry nor avoidance performance. [SDFormat visual specification](https://sdformat.org/spec/1.10/visual/)

The world and all referenced model SDFs passed `gz sdf -k`. Gazebo completed 2,000 headless steps at 1 ms in a network-disabled container. A WSLg viewport capture showed both translucent zones alongside the opaque teal boxes.

From the repository root in WSLg, run the command below. Close the window to remove the disposable container.

```bash
docker run --rm -it --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount type=bind,source=/mnt/wslg/.X11-unix,target=/tmp/.X11-unix,readonly \
  -w /workspace/scenarios \
  -e DISPLAY -e QT_QPA_PLATFORM=xcb -e LIBGL_ALWAYS_SOFTWARE=1 \
  -e GZ_IP=127.0.0.1 -e GZ_PARTITION=civilian-restricted-zones-gui \
  -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones \
  uav-avoidance-dev:gui gz sim -v 4 -r civilian_restricted_zones.sdf
```

## Civilian mixed obstacle visualization

[`civilian_multiple_obstacles.sdf`](scenarios/civilian_multiple_obstacles.sdf) combines the existing arena ground, grid, and directional light with solid obstacles and visual annotations. Positions are in world metres with Z up.

| Object | Asset or geometry | Position or animation |
| --- | --- | --- |
| `box_west`, `box_east` | Two solid teal boxes | `(-2.8, 2.55, 0)`, `(3.2, -1.65, 0)` |
| `wall_west`, `wall_east` | Two solid slate-blue walls | `(-1.55, -3.65, 0)`, `(3.55, 2.9, 0)` |
| `cylinder_center` | Solid orange cylinder | `(1.05, 0.75, 0)` |
| `restricted_zone_north` | Translucent red box, 2.4 × 1.6 × 1.2 m | `(-0.25, 2.45, 0.62)` |
| `restricted_zone_south` | Translucent red cylinder, 1.9 m diameter and 1.3 m tall | `(0.95, -2.5, 0.67)` |
| `moving_crate` | Existing pink crate mesh on a looping SDFormat actor | `(-2, -1.8, 0)` to `(-2, 1.4, 0)` in 4 simulated seconds, then back in 4 seconds |
| `start_marker`, `destination_marker` | Blue disc and amber square | `(-5, 0, 0)`, `(5, 0, 0)` |
| `x3_display` | Passive local X3 Fuel revision 4 | `(-5, 0, 0.075)` |

The solid obstacles have collision geometry. The red zones use 60% transparency and have no collision geometry. The marker pads and the pink crate are also visual only. The crate follows predefined waypoints independently of the static X3. The scene provides no zone enforcement, traversal test, or avoidance evaluation.

The world and five referenced model SDFs passed `gz sdf -k`. The offline headless server ran 9,000 iterations at 1 ms using DART. Four WSLg viewport captures confirmed the crate changed position while the rest of the scene stayed fixed. Gazebo GUI can warn that the rigid crate mesh has no skeleton. Its waypoint animation renders without one.

From the repository root in WSLg, launch the scene with the existing software-rendered GUI image. Close the window to remove the disposable container.

```bash
docker run --rm -it --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount type=bind,source=/mnt/wslg/.X11-unix,target=/tmp/.X11-unix,readonly \
  -w /workspace/scenarios \
  -e DISPLAY -e QT_QPA_PLATFORM=xcb -e LIBGL_ALWAYS_SOFTWARE=1 \
  -e GZ_IP=127.0.0.1 -e GZ_PARTITION=civilian-multiple-obstacles-gui \
  -e GZ_SIM_RESOURCE_PATH=/workspace/assets/drones \
  uav-avoidance-dev:gui gz sim -v 4 -r civilian_multiple_obstacles.sdf
```

## Civilian scenario catalog

The [scenario catalog](scenarios/catalog.json) lists the six Task 12 worlds. Each version 1 entry records a unique ID matching the SDF world name, a category, a world path relative to `scenarios/`, an entity inventory, a visualization description, the grid setting, and an explicit `visualization_only` readiness status. The inventory separates ground, solid obstacles, animated visuals, restricted zones, reference markers, passive displays, and lights. Each world uses the same right-handed Z-up convention with positions in metres. See the [Task 12 verification record](docs/task12-verification.md) for completed checks and experiment-readiness limits.

Run the catalog validator from the repository root in WSL. Add `--discover` to list SDF world files under `scenarios/` that are outside this catalog, including the separately managed arenas and earlier demos. To register another visualization scene, add its SDF and a catalog entry with the matching ID and actual entity names. Categories use lowercase identifiers and can be added in the catalog. The loader checks the listed world, supported local asset references, grid setting, and inventory against the SDF. It recognizes local single-model SDF includes, inline models, actor media, mesh references, and COLLADA image references. Discovery alone does not classify or register a world.

```bash
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" -w /workspace \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  /usr/bin/python3 -SB -m uav_avoidance.scenarios --discover

docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" -w /workspace \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  /usr/bin/python3 -SB -m unittest discover -s tests -p 'test_scenarios.py' -v
```

The validator performs static checks without starting Gazebo. Run `gz sdf -k <world-file>.sdf` from the directory containing the world for schema validation with relative includes. The separate [arena catalog](scenarios/arenas/catalog.json) retains its own static-scene inspection workflow.

### Experiment readiness

The scenes support visual inspection. A functional learning environment would also require a defined reset and seed protocol, synchronized observations and simulation steps, an action interface, and explicit episode and outcome definitions. The animated crate and restricted zones lack collision geometry, so visual overlap does not provide a contact or zone-entry measurement. Experiment comparisons would need a documented measurement procedure, reproducibility checks, and held-out evaluations. No Task 12 scene has been qualified for learning or safety evaluation.

## Read-only arena inspection interface

The `uav_avoidance.arenas` module selects a static world by its exact ID in the [arena catalog](scenarios/arenas/catalog.json). It checks catalog metadata, world identity, local static-model includes, and expected instance names before launch. The held-out world is marked `inspection_only` in its exported metadata.

`select_arena(root, identifier)` returns a validated arena. Use `with open_arena(arena) as inspection` to start a headless server and obtain an initialized snapshot. Each server and reader use a dedicated Gazebo Transport partition. Initialization shares one wall-clock deadline, five seconds by default. Leaving the context reaps the server and removes its temporary log. Initialization errors include the arena ID and the captured diagnostic tail. [Gazebo Transport partitions](https://gazebosim.org/api/transport/13/classgz_1_1transport_1_1NodeOptions.html)

From the repository root in WSL, inspect all four arenas offline with the existing CPU image. To inspect just one arena, pass only its ID. Omit `--results` and the writable results mount for a console-only inspection.

```bash
docker run --rm --pull=never --network none \
  --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount "type=bind,source=$PWD/results,target=/workspace/results" \
  -e PYTHONPATH=/workspace/src -e GZ_IP=127.0.0.1 uav-avoidance-dev:task1 \
  /usr/bin/python3 -B -m uav_avoidance.arenas \
  arena_empty arena_single arena_multiple arena_inspection_holdout \
  --results /workspace/results
```

Each export creates a fresh ignored directory. `summary.json` records the schema version, run and world identity, catalog description and role, clock and timestep, model identifiers, and SHA-256 digests of the catalog, world, and referenced model SDFs. `observations.ndjson` uses the existing schema and contains one clock sample, one statistics sample, and one pose per model. The records retain their own simulation timestamps and may come from different updates. The four arenas returned 1, 2, 6, and 4 model records respectively, including the shared ground. All reported a 1 ms step.

For example, in the saved `arena_multiple` inspection, the clock sample was at 3 ms, statistics were at 98 ms, and the six poses spanned 100–185 ms of simulation time. The 1 ms physics step does not determine observation cadence. Treat these as separate observations. Comparisons that require simultaneity need samples aligned by simulation timestamp, with missing matches reported explicitly.

Run Gazebo inspection with `/usr/bin/python3` in `uav-avoidance-dev:task1` to use the installed Gazebo Transport and Messages bindings. The educational Gymnasium and Stable-Baselines3 benchmarks use the separate `/opt/rl-venv` interpreter in `uav-avoidance-rl-cpu:task6.2`. Simulator-independent Python records and saved reports can be used for offline analysis in either environment.

The snapshot covers top-level scene models. Contacts, continuous trajectories, and GUI rendering performance remain outside its scope. The owner separately confirmed that all four layouts rendered in WSLg, with an indicated real-time factor of approximately 0.89–0.95. The held-out designation is for manual inspection rather than a statistical evaluation split.

Run the arena unit tests without saved results or a live Gazebo server:

```bash
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  /usr/bin/python3 -SB -m unittest discover -s tests -p 'test_arenas.py' -v
```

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

## Optional CPU CartPole benchmark environment

The [standalone benchmark package](src/rl_benchmarks/) runs headless CartPole without Gazebo. Its optional Docker image uses Ubuntu 24.04 on Linux `amd64` and CPython 3.12. The image installs packages into `/opt/rl-venv`, runs as an unprivileged user, and leaves the Gazebo image, Compose services, and project requirements untouched.

The [CPU lock](docker/rl-cpu/requirements-cpu.lock) and [PyTorch lock](docker/rl-cpu/torch-cpu.lock) pin one wheel per dependency with SHA-256 hashes. A build stage fetches the PyTorch CPU wheel from the official PyTorch CPU index and the remaining wheels from PyPI. The final stage installs from that wheelhouse with networking disabled and runs `pip check`. The final image contains the installed virtual environment and lock files. An initial build needs network access to Ubuntu and the wheel sources. Fresh builds follow Ubuntu's APT security updates for the interpreter and operating system packages.

Build the optional image from the repository root.

```bash
docker build --platform linux/amd64 --progress=plain \
  -t uav-avoidance-rl-cpu:task6.2 docker/rl-cpu
```

Check the Python interpreter and installed dependencies from a fresh offline container.

```bash
docker run --rm --pull=never --network none uav-avoidance-rl-cpu:task6.2 \
  sh -ec 'python -VV; python -m pip check; python -m pip list --disable-pip-version-check'
```

Run the bounded, headless smoke test. Repeat the command to verify that a new container uses the same installed environment and produces the same seeded result.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD/src,target=/workspace/src,readonly" \
  uav-avoidance-rl-cpu:task6.2 \
  timeout --kill-after=5s 45s python -B -m rl_benchmarks.cartpole_smoke
```

The smoke test imports the four pinned libraries, checks a CPU matrix multiplication, and exercises two independently created `CartPole-v1` environments using the same seed and fixed actions. It checks the observation and action spaces and compares both trajectories for up to 16 steps, stopping at termination or truncation. For the existing Gazebo and passive-data tests, use the separate [Task 5 verification command](#end-to-end-physics-data-verification).

The verified image uses Python 3.12.3 with Gymnasium 1.4.0, Stable-Baselines3 2.9.2, PyTorch 2.15.0+cpu, and NumPy 2.5.5. The 15 wheels totaled 236,465,220 bytes, and the installed virtual environment was 996,943,173 apparent bytes. Two fresh offline containers produced identical smoke-test output, including 16 steps and a return of 16 with seed 123.

## Educational grid-world benchmark

[`make_grid_world`](src/rl_benchmarks/grid_world.py) creates a standalone Gymnasium environment for an abstract agent on a 6 × 8 grid. Each reset samples a layout from the selected split and then samples one of its two safe start cells. The `train` split uses `train_gap` and `train_detour`. The `held_out` split uses `held_out_offset` and `held_out_gap`. Both splits have the same spaces and distinct layouts. Layout validation checks that a destination is reachable from each start without entering a restricted cell.

The observation is a flat `float32` binary vector of length 192. It contains the agent, blocked-cell, restricted-cell, and destination masks in that order, with each mask flattened by row. `Discrete(4)` maps `0` to north, `1` to east, `2` to south, and `3` to west. A step returns the observation, reward, termination flag, truncation flag, and diagnostic information. The `info` dictionary reports the layout ID, grid position, step count, and transition event. [Gymnasium environment API](https://gymnasium.farama.org/api/env/)

| Transition | Reward | Episode outcome |
| --- | ---: | --- |
| Move to a free cell | −0.01 | Continue |
| Attempt to enter a blocked cell or leave the grid | −0.05 | Continue from the same cell |
| Enter the destination | +1.00 | Terminate successfully |
| Enter a restricted cell | −1.00 | Terminate unsuccessfully |

The default limit is 64 steps. Reaching the limit without a terminal transition truncates the episode. If the destination or a restricted cell is reached on the last allowed step, the terminal transition takes precedence. The endpoint reward replaces the movement penalty.

Seed the first reset with `env.reset(seed=42)`. Subsequent calls to `reset()` advance the environment's seeded generator. Matching reset seeds and action sequences reproduce the episode observations and outcomes. Seed the action space separately if using sampled actions.

From the repository root in Ubuntu WSL, render a seeded held-out episode in the terminal or run the focused unit tests using the existing offline CPU image.

```bash
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" -w /workspace \
  -e PYTHONPATH=/workspace/src uav-avoidance-rl-cpu:task6.2 \
  python -B -m rl_benchmarks.grid_world --split held_out --seed 42

docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" -w /workspace \
  -e PYTHONPATH=/workspace/src uav-avoidance-rl-cpu:task6.2 \
  python -B -m unittest discover -s tests/benchmarks -p 'test_grid_world.py' -v
```

All 12 focused tests passed. Gymnasium and Stable-Baselines3 interface checks passed for both splits. An untrained Stable-Baselines3 CPU `MlpPolicy` produced valid actions for both splits at zero training timesteps. The benchmark exposes the entire grid, uses deterministic transitions after reset, and has four small fixed layouts. It is suitable for a first abstract PPO experiment. Policy performance and generalization beyond these layouts remain unmeasured. The benchmark has no physical dynamics or Gazebo integration. [Stable-Baselines3 custom environment guide](https://stable-baselines3.readthedocs.io/en/master/guide/custom_env.html)

## CartPole observations, actions, and seeded random policy

[The factory](src/rl_benchmarks/cartpole.py) creates a fresh headless `CartPole-v1` instance. The observation is a NumPy `float32` array in a `Box` with shape `(4,)`.

| Index | Observation | Unit |
| --- | --- | --- |
| 0 | Cart position | m |
| 1 | Cart velocity | m/s |
| 2 | Pole angle from vertical | rad |
| 3 | Pole angular velocity | rad/s |

The action space is `Discrete(2)` starting at zero. Action `0` pushes the cart left and action `1` pushes it right. `reset(seed=...)` returns `(observation, info)`. `step(action)` returns `(observation, reward, terminated, truncated, info)`. CartPole terminates when the cart position exceeds ±2.4 m or the pole angle exceeds ±12°. The standard wrapper truncates at 500 steps. Both flags can be true on the same step and either ends the episode. [CartPole specification](https://gymnasium.farama.org/environments/classic_control/cart_pole/) · [Gymnasium environment API](https://gymnasium.farama.org/api/env/)

[The random-policy runner](src/rl_benchmarks/random_policy.py) seeds the environment reset and the action space separately with the requested seed. It checks each sampled action and validates all reset and step observations. Each episode record contains the seed, return, length, both raw end flags, and a reason derived from the flags. The reasons are `state_threshold`, `time_limit`, and `state_threshold_and_time_limit`. The state-threshold label covers either CartPole failure condition.

From the repository root, run the benchmark unit tests and the existing smoke test in the Task 6.2 image.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 \
  timeout --kill-after=5s 45s python -B -m unittest discover -s tests/benchmarks -v

docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 \
  timeout --kill-after=5s 45s python -B -m rl_benchmarks.cartpole_smoke
```

The table records Task 6.3 results. The [batch evaluation command](#cartpole-reward-accounting-and-batch-evaluation) reproduces the same episode records with aggregate statistics.

| Seed | Return | Steps | Terminated | Truncated | Reason |
| ---: | ---: | ---: | --- | --- | --- |
| 123 | 19.0 | 19 | true | false | `state_threshold` |
| 456 | 13.0 | 13 | true | false | `state_threshold` |
| 789 | 18.0 | 18 | true | false | `state_threshold` |

Two fresh network-disabled containers produced byte-identical JSON for these three seeds. The eight benchmark tests passed in 0.053 s, covering the observation and action spaces, reset and step signatures, seeded replay, and all three episode end cases. The existing smoke test passed with a 16-step fixed-action rollout. The [unified Task 5 checks](#end-to-end-physics-data-verification) also passed with 57 unit tests, two integration cases, and 15 Gazebo checks in 31.070 s.

These three seeds form a reproducible smoke baseline for the pinned image. The report summarizes episodes and does not store the per-step observations or actions.

## CartPole reward accounting and batch evaluation

Standard `CartPole-v1` emits `+1.0` for each step, including the step that ends an episode. The tests read the raw Gymnasium rewards for a naturally terminated run and a one-step time limit. The benchmark uses the original environment reward. [Gymnasium CartPole rewards](https://gymnasium.farama.org/environments/classic_control/cart_pole/#rewards)

[Episode accounting](src/rl_benchmarks/episode_stats.py) sums raw rewards and counts every step, including zero-reward steps. When either end flag becomes true, it returns an immutable record containing the seed, cumulative return, length, and both flags. Further steps on that accumulator raise an error. Records require a nonnegative integer seed, a positive integer length, finite return, and boolean end flags with at least one set.

[Batch evaluation](src/rl_benchmarks/random_policy.py) opens and closes a fresh CartPole environment for each requested seed and retains input order. The `return_statistics` report contains the episode count, mean, population standard deviation, minimum, and maximum return. A single episode has zero standard deviation. An empty batch raises `ValueError`.

From the repository root, generate the JSON report.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 \
  timeout --kill-after=5s 45s python -B -m rl_benchmarks.random_policy --seed 123 --seed 456 --seed 789 \
  > results/task6-4-cartpole-evaluation.json
```

The three episodes reproduced the per-episode results above, in order. The mean return was **16.666666666666668**, the population standard deviation was **2.6246692913372702**, and the minimum and maximum returns were **13.0** and **19.0**. Repeating the command in a fresh offline container produced byte-identical JSON.

The [benchmark unit and smoke commands](#cartpole-observations-actions-and-seeded-random-policy) passed. The benchmark suite ran 17 tests in 0.055 s. The [unified Task 5 command](#end-to-end-physics-data-verification) passed 57 Python tests, both live integration cases, and all 15 Gazebo regression checks in 30.772 s. The results describe three fixed seeds on the pinned CPU image.

## First CPU PPO experiment on CartPole

[Training](src/rl_benchmarks/train_ppo.py) uses the existing standard, headless `CartPole-v1` factory. The run used Stable-Baselines3 2.9.2 PPO with `MlpPolicy`, one environment, one PyTorch CPU thread, seed 42, and a requested 50,000 environment steps. Actor and critic each use two 64-unit Tanh layers with orthogonal initialization.

| PPO setting | Value |
| --- | ---: |
| Rollout steps | 2,048 |
| Minibatch size, optimization epochs | 64, 10 |
| Learning rate | 0.0003 |
| Discount, GAE lambda | 0.99, 0.95 |
| Policy clip, value-loss coefficient | 0.2, 0.5 |
| Entropy coefficient, max gradient norm | 0, 0.5 |

Advantage normalization is enabled. Value-function clipping, target KL stopping, and state-dependent exploration are disabled. The remaining settings use SB3 2.9.2 defaults. [Stable-Baselines3 PPO reference](https://stable-baselines3.readthedocs.io/en/v2.9.2/modules/ppo.html)

Run these commands from the repository root in Ubuntu WSL with the Task 6.2 image available. For a repeat experiment, choose a new output directory and pass the same directory to evaluation. Both commands use fresh offline containers.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD/src,target=/workspace/src,readonly" \
  --mount "type=bind,source=$PWD/results,target=/workspace/results" \
  uav-avoidance-rl-cpu:task6.2 \
  timeout --kill-after=5s 180s python -B -m rl_benchmarks.train_ppo \
  --output-dir results/task6-5-cartpole-ppo --timesteps 50000 --seed 42

docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD/src,target=/workspace/src,readonly" \
  --mount "type=bind,source=$PWD/results,target=/workspace/results" \
  uav-avoidance-rl-cpu:task6.2 \
  timeout --kill-after=5s 60s python -B -m rl_benchmarks.evaluate_ppo \
  --run-dir results/task6-5-cartpole-ppo --first-seed 10000 --episodes 20
```

The run directory contains `configuration.json` with effective settings and software versions, `training-progress.jsonl` with every completed training episode and rollout, `training-summary.json` with measured time and checkpoint SHA-256, `model.zip`, and `evaluation.json` with all paired episode records. Use checkpoints created by this experiment. The evaluation process checks the checkpoint size, SHA-256, ZIP integrity, and trained timestep count on reload.

Training completed **51,200** steps across 25 full rollouts, with **391** completed episodes. The requested budget is rounded up to a full rollout. The learning call took **22.739 s** and averaged **2,251.62 steps/s**, including progress logging. The checkpoint was **141,711 bytes**.

| Timestep | Mean return of episodes ending in that rollout |
| ---: | ---: |
| 2,048 | 21.97 |
| 10,240 | 87.22 |
| 20,480 | 390.20 |
| 22,528 | 379.00 |
| 26,624 | 500.00 |
| 28,672 | 446.50 |
| 51,200 | 500.00 |

[Evaluation](src/rl_benchmarks/evaluate_ppo.py) loaded the checkpoint on CPU in a fresh process and used deterministic action selection. Both policies used the same 20 held-out reset seeds, 10000–10019.

| Policy | Mean return | Population standard deviation | Minimum | Maximum |
| --- | ---: | ---: | ---: | ---: |
| Reloaded PPO | 500.0 | 0.00 | 500 | 500 |
| Seeded random | 24.1 | 10.49 | 9 | 44 |

All PPO episodes reached the 500-step time limit. All random episodes terminated at a state threshold. These results describe one training seed and one held-out seed set.

The [benchmark unit and smoke commands](#cartpole-observations-actions-and-seeded-random-policy) passed with 24 tests, including a short separate checkpoint round trip and rejection of modified checkpoint bytes. The [unified Task 5 checks](#end-to-end-physics-data-verification) passed with 57 Python tests, two live integration cases, and 15 Gazebo checks in 30.794 s.

## CartPole PPO reproducibility and routine verification

Run the [routine benchmark checks](tests/task6-checks.sh) from the repository root in Ubuntu WSL. They use the existing CPU image, a read-only checkout, and no network. The suite runs all benchmark unit tests, including a 16-step training, checkpoint integrity, and reload test, followed by the headless CartPole smoke test.

```bash
time docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 bash tests/task6-checks.sh
```

The routine passed all 24 tests and the smoke test in **4.276 s**. The [unified Task 5 checks](#end-to-end-physics-data-verification) also passed, with 57 Python tests, two live integration cases, and 15 Gazebo checks in **30.734 s**.

### Optional three-seed training batch

The [batch runner](tests/run-cartpole-repro.sh) trains seeds 42, 43, and 44 sequentially with the Task 6.5 settings and a 50,000-step request. Each training run and each model reload uses a separate offline container. All evaluations use the same held-out seeds, 10000–10019. The runner saves exit codes and logs for all three seeds and returns failure if a training or evaluation process fails. The original run directory is outside its writable mount.

Run the batch with a new directory name. The measured batch is under `results/task6-6-cartpole-ppo/`. The [report script](tests/cartpole-repro-report.py) checks the saved configurations, progress totals, checkpoint integrity, and evaluation seed and checkpoint metadata. It also compares policy tensors and episode records with the Task 6.5 reference.

```bash
batch=task6-6-cartpole-ppo-repeat
time bash tests/run-cartpole-repro.sh "$batch"

docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 \
  timeout --kill-after=5s 45s python -B tests/cartpole-repro-report.py \
  --original results/task6-5-cartpole-ppo --batch "results/$batch" \
  > "results/$batch/aggregate.json"
```

| Run | Actual steps | Training time (s) | Steps/s | Completed training episodes | Mean training return | Last 100 mean training return |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Original seed 42 | 51,200 | 22.739 | 2,251.62 | 391 | 130.02 | 396.80 |
| Repeat seed 42 | 51,200 | 22.509 | 2,274.67 | 391 | 130.02 | 396.80 |
| Seed 43 | 51,200 | 24.770 | 2,067.03 | 362 | 140.62 | 394.90 |
| Seed 44 | 51,200 | 22.387 | 2,287.04 | 371 | 137.75 | 400.74 |

The three-run batch took **88.732 s** including training, evaluation, and Docker startup and shutdown. Each PPO run returned 500 on all 20 held-out episodes, so the mean, minimum, and maximum were 500 and the population standard deviation was zero. The random policy gave the same episode records in every evaluation, with mean 24.1, population standard deviation 10.4876, minimum 9, and maximum 44. All three fresh model reloads verified the checkpoint size, SHA-256, ZIP integrity, and stored timesteps.

The seed 42 repeat exactly matched all logged training events after removing elapsed-time fields, the policy tensors, and both policies' held-out episode records. The seed 42 policy and optimizer archive members were byte-identical. The complete checkpoint ZIPs had different timestamps and differed in SB3's serialized `data` member. Seeds 43 and 44 produced different training histories and policy tensors, while their held-out returns reached the same 500-step ceiling. The three fixed training seeds and the capped evaluation do not quantify variation on other hardware, versions, or tasks.

## Simulator-independent experiment evaluation

The [benchmark experiments package](src/benchmark_experiments/) uses the Python standard library. It implements the Task 7.1 separation of training, validation, and test data and can evaluate existing records without loading a simulator or a policy. The CartPole episode statistics reuse its scalar statistics calculation and retain their existing interface.

- [Records](src/benchmark_experiments/records.py) define immutable `SeedManifest`, `ExperimentConfig`, `EvaluationResult`, and `ExperimentRun` values. Configuration uses named experiment, benchmark, and algorithm identifiers. A run adds a run ID, execution status, optional wall-clock duration, and reproducibility metadata. Use `JsonObject` to take immutable snapshots of parameters and nested metadata such as package versions, source revisions, and artifact hashes.
- `SeedManifest` keeps independent ordered training, validation, and test seeds and rejects duplicates within or across splits. Each run can record at most one evaluation for each declared split and seed. An absent row is missing. A recorded failure or incomplete result stays in the run, including any partial measurements and notes. A completed evaluation can record `success=False`.
- [Evaluation](src/benchmark_experiments/evaluation.py) counts all four coverage outcomes and computes the mean, population standard deviation, minimum, and maximum of available completed scores. Success rate uses completed rows with known success flags as its denominator. An empty score or success sample yields `None`.
- `compare_paired(candidate, reference, split="test")` requires the same experiment, benchmark, and declared seed set for the chosen split. It emits every declared seed in candidate order and calculates candidate minus reference only when both rows have completed scores. `ExperimentRun.to_json()` and `ExperimentRun.from_json()` round-trip schema version 1, including partial results and reproducibility metadata. Unknown measurements appear as JSON `null`.

Run these commands from the repository root in Ubuntu WSL using the existing benchmark image. The first runs the synthetic tests with site packages disabled. The second runs the complete benchmark and smoke suite, including the existing bounded checkpoint test.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 \
  python -SB -m unittest discover -s tests/benchmarks -p test_experiment_eval.py -v

time docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 bash tests/task6-checks.sh
```

The [saved-results replay](tests/experiment-eval-replay.py) uses the existing `results/task6-5-cartpole-ppo/` files. It compares its summaries with the recorded statistics and verifies that both run records survive a JSON round trip.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 \
  python -SB tests/experiment-eval-replay.py results/task6-5-cartpole-ppo \
  > results/task7-2-cartpole-experiment-report.json
```

The saved CartPole evaluation reproduced 20 paired scores. PPO averaged 500.0 and the random policy averaged 24.1. The mean paired difference was 475.9, with a population standard deviation of 10.4876 and a range of 456 to 491. The input provides returns without explicit success labels, so the replay leaves both success rates unavailable.

The 13 synthetic tests passed, and the complete benchmark suite passed 37 tests plus the headless smoke test in 4.381 s. The [unified Task 5 checks](#end-to-end-physics-data-verification) passed 57 Python tests, both live integration cases, and all 15 Gazebo regression checks in 30.760 s.

The evaluator reports descriptive statistics for one paired run comparison. It assumes the same seed identifies the same benchmark instance in both runs. Cross-run uncertainty estimates and hierarchical comparisons are outside the current API.

## Importing saved CartPole PPO experiments

[The importer](src/rl_benchmarks/import_reports.py) reads the Task 6.5 original run and Task 6.6 batch manifest. It converts saved configuration, training summaries, evaluation rows, and process outcomes to the [generic experiment records](src/benchmark_experiments/records.py). The result preserves training and evaluation seeds, episode lengths and both end flags, and observed training time and timesteps. It checks that the batch settings match the original apart from the training seed, that evaluation uses the same seed set, and that checkpoint size and SHA-256 match both reports and the model file when available. This reads checkpoint bytes without loading models or running policies.

A failed or interrupted run can retain partial measurements. Missing data appears as JSON `null` or as a missing evaluation row, with counts in each summary. The original random-policy evaluation is the single paired reference for every PPO run. Per-run metrics include available completed episode scores. Aggregates give one observation to each independent training seed and exclude same-seed repeats and reuse of a verified checkpoint. Repeats and reused checkpoints remain in the report.

From the repository root in Ubuntu WSL, run the importer against the existing saved files.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 \
  python -SB -m rl_benchmarks.import_reports \
  --original results/task6-5-cartpole-ppo --batch results/task6-6-cartpole-ppo \
  > results/task7-3-cartpole-comparison.json
```

All four imported checkpoints verified. Independent training seeds 42, 43, and 44 each used 51,200 steps and scored 500.0 on every one of the 20 held-out seeds. The seed-42 repeat is listed separately. The random baseline averaged 24.1 (population standard deviation 10.4876, range 9–44). Each PPO run exceeded the random baseline by a mean of 475.9 on the shared seeds.

| Independent training metric | Mean | Population SD | Min | Max |
| --- | ---: | ---: | ---: | ---: |
| Wall-clock training seconds | 23.299 | 1.050 | 22.387 | 24.770 |
| Training steps per second | 2,201.90 | 96.45 | 2,067.03 | 2,287.04 |
| Completed training episodes | 374.67 | 12.12 | 362 | 391 |

The 500-step time limit caps the standard CartPole return. Equal capped scores leave differences beyond the horizon unmeasured. This report is descriptive and uses the original fixed evaluation seeds. Success remains unknown where the saved records supply no explicit success label.

Run the importer tests and the full benchmark suite using the existing offline CPU image.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 \
  python -SB -m unittest discover -s tests/benchmarks -p test_import_reports.py -v

time docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 bash tests/task6-checks.sh
```

All 10 importer tests passed with site packages disabled. The full benchmark suite passed 47 tests and the existing smoke test in 4.408 s. The [unified Task 5 checks](#end-to-end-physics-data-verification) passed 57 Python tests, both live integration cases, and 15 Gazebo regression checks in 30.587 s.

## Mathematical potential field diagnostics

The [independent diagnostics module](src/potential_diagnostics/interval.py) samples a scalar function `U(x)` on a closed one-dimensional interval. It reports sampled global extrema including endpoints, interior local extrema, nearly flat bands, and numerical stationarity candidates. The analytic derivative, when supplied, measures approximation error independently of those detections.

The example grid has 1,001 binary64 samples on `[-2, 3]`, nominal spacing `0.005`, and machine epsilon about `2.22e-16`. The slope estimate uses centered differences inside the interval and second-order one-sided differences at the endpoints. Local extrema use the sign of neighboring value differences. Adjacent values differing by at most `1e-12` form near-flat bands. Absolute numerical derivatives up to `1e-4` mark near-zero interior bands in the example. A change between nonzero derivative signs is recorded as a bracket. [NumPy gradient reference](https://numpy.org/doc/stable/reference/generated/numpy.gradient.html)

| Example | Analytic and sampled observations | Max absolute derivative error |
| --- | --- | ---: |
| `x²` | Sampled minimum 0 at `x=0`. Sampled maximum 9 at the right endpoint. | 1.87e-13 |
| `x⁴/4 − x³/3 − x²` | Higher local minimum −5/12 at `x=-1`, local maximum 0 at `x=0`, and global minimum −8/3 at `x=2`. The derivative factors as `(x+1)x(x-2)`. | 1.33e-4 |
| `x³` | Stationary inflection at 0 with a near-zero band from about −0.005 to 0.005. Sampled extrema occur at the endpoints. | 5.00e-5 |
| `max(|x|−0.5, 0)²` | Flat minimum on `[-0.5, 0.5]`. The sampled minimum selects the first tied sample. | 2.50e-3 |

Grid extrema are resolved to grid spacing. Off-grid extrema, narrow features, and stationary points without sign changes can be missed. Tolerances depend on the magnitude and units of the field. A numerical near-zero band is evidence to inspect, and analytic confirmation requires additional information. The flat-bottom example is once differentiable and its second derivative jumps at the band edges. For academic context on local minima and assumptions behind special potential functions, see [Koren and Borenstein (1991)](https://www.cs.cmu.edu/~motionplanning/papers/sbp_papers/integrated1/borenstein_potential_field_limitations.pdf) and [Rimon and Koditschek (1992)](https://doi.org/10.1109/70.163777).

From the repository root in Ubuntu WSL, generate the JSON report in the existing offline benchmark image. The numerical fields matched exactly across two fresh containers after excluding measured wall times.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 python -B -m potential_diagnostics \
  > results/task7-4-potential-diagnostics.json
```

The command below discovers the complete benchmark suite. Four tests share a fixture that trains PPO, so this command skips them and blocks the training entry point during the run. The 54 other tests passed, including all 11 diagnostics tests. The existing saved CartPole reports also passed the [read-only importer check](#importing-saved-cartpole-ppo-experiments).

```bash
time docker run --rm --pull=never --network none --init -i \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 python -B - <<'PY'
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, "tests/benchmarks")
from test_ppo import PPOCheckpointTests

unittest.skip("Task 7.4 prohibits PPO training")(PPOCheckpointTests)
with patch("rl_benchmarks.train_ppo.PPO.learn", side_effect=AssertionError("training disabled")):
    suite = unittest.defaultTestLoader.discover("tests/benchmarks")
    result = unittest.TextTestRunner(verbosity=2).run(suite)
sys.exit(not result.wasSuccessful())
PY
```

The benchmark command took 1.719 s. The [unified Task 5 checks](#end-to-end-physics-data-verification) passed 57 Python tests, both live integration cases, and 15 Gazebo regression checks in 30.574 s.

## Consolidated abstract research report

The [consolidator](src/benchmark_experiments/research_report.py) reads the existing CartPole comparison, scalar diagnostics, and optional PPO reproducibility evidence. It validates the embedded generic experiment records, recalculates descriptive and paired statistics, and preserves the saved episode details, training costs, diagnostic grids, numerical errors, and missing measurements. The exported JSON records source SHA-256 values.

The report has separate sections for learned-policy evaluation and mathematical function diagnostics. Comparable measurements share a quantity, unit, and evaluation scope. CartPole returns are paired on the same declared test seeds. CartPole returns and derivative errors have different meanings and units. PPO training and scalar-field sampling both report seconds for different workloads, so they cannot support a common speed ranking.

From the repository root in Ubuntu WSL, generate the summary using the existing offline CPU image and the saved Task 6.6, 7.3, and 7.4 artifacts. This command regenerates the scalar diagnostics for verification. It reads the saved PPO records without loading or training a model.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 bash -euo pipefail -c '
  python -B -m potential_diagnostics |
    python -SB -m benchmark_experiments.research_report \
      --cartpole results/task7-3-cartpole-comparison.json \
      --diagnostics results/task7-4-potential-diagnostics.json \
      --ppo-reproducibility results/task6-6-cartpole-ppo/aggregate.json \
      --diagnostics-replay-stdin
' > results/task7-5-research-summary.json
```

The three independent PPO runs averaged **500.0** across their run means, with population standard deviation **0.0** at the CartPole ceiling. The held-out random baseline averaged **24.1**, with population standard deviation **10.4876**. Mean paired PPO minus random return was **475.9**. Training used **51,200** steps per independent run and averaged **23.299 s**. The saved seed 42 repeat retained exact policy tensors, training events apart from timing, and held-out episode records. Its complete checkpoint archive differed byte for byte.

The scalar diagnostics reproduced the saved numerical fields exactly after excluding execution time. Maximum derivative error ranged from **1.87e-13** for the quadratic to **2.50e-3** for the flat-bottom example. The reported timings are the saved per-function sampling times. Two fresh executions produced identical consolidated JSON. CartPole's time limit and the finite scalar grids bound the conclusions from each study.

Run the focused tests and the routine benchmark suite.

```bash
docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 \
  python -SB -m unittest discover -s tests/benchmarks -p test_research_report.py -v

time docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 bash tests/task6-checks.sh
```

All 7 consolidation tests passed with site packages disabled. The benchmark suite passed 65 tests and its smoke test in 4.894 s, including the existing 16-step checkpoint fixture. The [unified Task 5 checks](#end-to-end-physics-data-verification) passed 57 Python tests, both live integration cases, and all 15 Gazebo regression checks in 31.047 s.

## Automated Task 7 research verification

The [Task 7 runner](tests/task7-checks.sh) reuses the four existing test modules for experiment records and pairing, saved CartPole report import, scalar diagnostics, and consolidated reporting. The routine uses synthetic fixtures and temporary files. It needs the existing CPU benchmark image and can run with only the source and test directories mounted.

From the repository root in Ubuntu WSL, run the routine checks without the saved results directory.

```bash
time docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD/src,target=/workspace/src,readonly" \
  --mount "type=bind,source=$PWD/tests,target=/workspace/tests,readonly" \
  uav-avoidance-rl-cpu:task6.2 bash -ec 'test ! -e results
    printf "PASS saved results directory is absent\n"
    bash tests/task7-checks.sh'
```

| Fixture suite | Passed | Unit test time |
| --- | ---: | ---: |
| Experiment records, seed separation, and descriptive and paired statistics | 13 | 0.003 s |
| CartPole report import, checkpoint metadata, missing values, and unsuccessful runs | 10 | 0.033 s |
| Scalar potential diagnostics and analytic checks | 11 | 0.005 s |
| Report generation, serialization, and measurement compatibility | 7 | 0.015 s |

All 41 tests passed. End-to-end wall time including Docker was 0.901 s.

### Optional replay of saved results

Use this command when the original Task 6.5 and 6.6 experiment artifacts and the Task 7.3 through 7.5 reports are available. The repository mount is read-only. The replay verifies the saved checkpoint hashes through the importer and compares its output with the saved CartPole comparison. It regenerates the scalar diagnostic fields, checks their numerical equality apart from wall times, and compares the final consolidated JSON with the saved report.

```bash
time docker run --rm --pull=never --network none --init \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-rl-cpu:task6.2 bash tests/task7-checks.sh --saved-artifacts
```

The replay passed in 0.855 s. All four checkpoints verified, the four numerical fields reproduced, and both JSON reports matched byte for byte. All original artifacts retained their checksums.

The [broader benchmark suite](#cartpole-ppo-reproducibility-and-routine-verification) passed 65 tests and its headless smoke test in 5.529 s, including the existing bounded 16-step checkpoint fixture. The [unified Task 5 suite](#end-to-end-physics-data-verification) passed 57 Python unit tests, both live integration cases, and all 15 Gazebo regression checks in 31.025 s.

The checks establish reproducibility for the pinned CPU image and supplied fixtures and artifacts. CartPole scores remain capped at 500. The scalar diagnostics depend on grid resolution and tolerances, and their timings describe a different workload from policy training.

## Passive rigid-body measurement validation

Run from the repository root in WSL or Linux with the existing CPU image. The runner uses a read-only checkout and a separate writable results mount. It creates a fresh results directory for every batch.

```bash
docker run --rm --pull=never --network none \
  --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount "type=bind,source=$PWD/results,target=/workspace/results" \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  /usr/bin/python3 -B tests/passive-physics-validation.py
```

The runner adds a stationary box marker and three sphere probes to a generated copy of the civilian cube world. The marker origin is `(1.25, -2.5, 0.75) m` and its body-to-world quaternion in `(x, y, z, w)` order is `(1, 2, 3, 4) / √30`. Its four distinct components make a field-ordering mistake observable. The probes are placed using SDF `relative_to` with unequal offsets along the three body axes. The expected directions of those axes in world coordinates are `(4, 28, -10) / 30`, `(-20, 10, 20) / 30`, and `(22, 4, 20) / 30`, respectively. The runner checks observed probe offsets against that mapping and the reported quaternion. A quaternion and its negative represent the same rotation. [SDFormat pose frame semantics](https://sdformat.org/tutorials/specification/pose_frame_semantics/1.7/)

The runner validates the generated SDF, then opens read-only pose, clock, and statistics subscriptions for each of three isolated headless trials. Each trial requests 2,000 iterations at 1 ms. The timing audit counts duplicates, backward transitions, off-grid stamps, and unobserved step slots between the first and last valid stamp of each stream. It joins messages only when their simulation timestamps match exactly and are unique in their streams. The streams publish at different rates. Gazebo Sim 8.15.0 limits the scene pose publisher to 60 messages per second, and transport startup can miss the first update. An unobserved step slot measures coverage of the sampled stream. Its cause cannot be inferred from these messages. [Gazebo Sim 8.15.0 SceneBroadcaster source](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/src/systems/scene_broadcaster/SceneBroadcaster.cc#L655-L664)

Acceptance criteria are defined in `src/uav_avoidance/analysis/physics_validation.py` and saved before starting Gazebo.

| Check | Acceptance |
| --- | --- |
| Marker | At most 1 µm position and probe-offset error and 1 µrad orientation error |
| Timing | Nonempty streams with monotonic, unique stamps on the 1 ms grid and a consistent iteration-to-time offset in running statistics |
| Free fall, 0.10–0.38 simulated seconds | At least 8 unique poses with no gap above 65 ms including window edges. At most 3 mm maximum height error, 2 mm RMSE, and 0.15 m/s² error in fitted gravity. |
| Rest, 1.10–1.90 simulated seconds | At least 20 unique poses with the same gap bound. At most 3 mm error from the 0.300 m resting height and at most 1 mm within-window height span. |
| Repeatability | All trials contribute at six fixed times. Cross-trial height span is at most 2 mm at each time. Use linear interpolation only between samples inside the same window and at most 65 ms apart. |

The free-fall reference is `z(t) = 1.2 - 0.5 × 9.81 × t²` in metres. The fit fixes the initial center height at 1.2 m and the initial velocity at zero. The rest reference is half of the 0.6 m cube edge above the ground collision plane. The windows exclude impact and the transition into rest.

Each batch saves `summary.json`, the generated SDF, and each trial's report, server log, and CSV and NDJSON observations when captured. The reports include world digests, Gazebo package versions, the loaded DART engine, fixture and physics settings, and trial outcomes. Exports are verified by reading them back. Failed or incomplete trials retain their outcome and any captured data. The batch exits nonzero if a trial or the repeatability check fails.

The verified batch passed all three trials. Each captured 17 free-fall and 47 rest samples. Free-fall RMSE was 1.246 mm and maximum error was 1.844 mm. The maximum rest-height error was 0.0203 mm. All three trials reported identical heights at all 17 shared fall timestamps and all 47 shared rest timestamps. The span at each of the six fixed reference times was also zero. Transport delivery timing can vary between runs.

The metrics describe this fixture, engine, and timestep. The runner does not measure forces, penetration, rebound, or sensitivity to changing the timestep. The exported statistics record the reported step size and simulation iterations. The detector and solver use runtime defaults and are not independently queried.

Run the regression suites from the same directory.

```bash
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-dev:task1 bash tests/task5-checks.sh

for task in 6 7; do
  docker run --rm --pull=never --network none \
    --mount "type=bind,source=$PWD,target=/workspace,readonly" \
    uav-avoidance-rl-cpu:task6.2 bash "tests/task${task}-checks.sh"
done
```

## Passive simulation measurement metrics

The simulator-independent `uav_avoidance.analysis.measurement_metrics` module uses the Task 8.2 timing audit and the generic experiment package's descriptive statistics. The replay reads existing pose and clock records through the NDJSON reader. It can run with Python's site packages disabled and does not start Gazebo.

### Record and metric definitions

`Measurement`, `ContactEvent`, `SamplingWindow`, `Tolerance`, and `MeasurementReport` are immutable. Each metric has a name, unit, value, and provenance. `measured` identifies a directly supplied observation or a count of supplied observations. `inferred` identifies a derived quantity or an estimate. For example, elapsed duration is computed from the endpoints even when the event itself was observed directly. `unavailable` carries a JSON `null`. A valid zero remains zero.

| Metric group | Definition and assumptions |
| --- | --- |
| Contact | Count supplied event IDs separately for observed and inferred events. A bounded event has duration `end_ns - start_ns`. The sum and maximum describe bounded durations only. Overlapping intervals each contribute their own duration. Unbounded events retain their identity and count. An empty collection means zero reported events; an unavailable collection gives null counts and durations. |
| Stationarity | For each position, compute the Euclidean displacement `‖pᵢ − p_ref‖₂` in metres. Use one model and frame with a declared reference position in that same frame. Report mean, population standard deviation, minimum, maximum, and counts of known and missing positions. |
| Timing | For an inclusive declared grid, `N = (end_ns − start_ns) / step_ns + 1`. Coverage is `unique on-grid stamps within the window / N`, and missing slots are `N − unique on-grid stamps`. Timestamp completeness is the fraction of supplied observations with a timestamp and is unavailable for an empty stream. Count absent timestamp fields, duplicate observations, backward transitions, in-window off-grid observations, and observations outside the window separately. Duplicates and maximum observed gaps are calculated from the supplied valid timestamps across the input stream. |
| Reference error | Pair each available observation with its known reference at the same timestamp. The residual is `eᵢ = observedᵢ − referenceᵢ`. Bias is `mean(eᵢ)`, MAE is `mean(abs(eᵢ))`, RMSE is `sqrt(mean(eᵢ²))`, and maximum absolute error is `max(abs(eᵢ))`. The summary preserves the number of pairs missing either side. |
| Acceptance | Each explicit tolerance provides an inclusive lower or upper bound, or both, in the metric's declared unit. The check yields `passed`, `failed`, or `unavailable`. The source run's `completed`, `failed`, or `incomplete` outcome is retained independently. |

Version 1 JSON contains `schema_version`, `run_id`, `source_outcome`, `measurements`, `tolerances`, `contacts`, and `checks`. Units are explicit per metric and tolerance. The supported units are `count`, `ns`, `m`, `m/s^2`, `rad`, and `1` for dimensionless values. Contact endpoints are integer nanoseconds. `contacts: null` means no contact collection was available, and `contacts: []` means the supplied collection was empty. Use a JSON reader that preserves integers when exchanging nanosecond timestamps. Reading back a report validates the schema version and checks that serialized acceptance results agree with the values.

### Reproduce the synthetic checks and saved cube replay

Run from the repository root. Substitute another Task 8.2 results directory if needed. The replay creates a unique ignored results directory, with one versioned JSON report per dataset.

```bash
docker run --rm --pull=never --network none \
  --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount "type=bind,source=$PWD/results,target=/workspace/results" \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  /usr/bin/python3 -SB tests/passive-measurement-replay.py results/task8-2-iumssqk_
```

For just the new unit tests, run the following command. The existing offline Task 5, Task 6, and Task 7 commands are in the preceding section. The Task 5 runner discovers these unit tests automatically.

```bash
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  /usr/bin/python3 -SB -m unittest discover -s tests -p 'test_measurement_metrics.py' -v
```

The synthetic replay retained two observed events with 12 ms of bounded duration, one with an unknown end, and one inferred event with 5 ms of duration. It also verified a 5 mm displacement, 60% expected-slot coverage, 80% timestamp completeness, one duplicate timestamp, and one absent timestamp field. All three saved cube trials reproduced the Task 8.2 free-fall RMSE of 1.246063 mm and maximum resting-height error of 0.020228 mm. The stationary marker's observed maximum displacement was 0 m. The cube pose stream covered 118 of 2,000 physics-step slots and the clock covered 1,999. Contact counts remain unavailable for these trials because they contain no contact event records.

Coverage depends on the declared schedule. For example, 5.9% cube pose coverage against a 1 ms physics grid is compatible with a throttled pose publisher. It cannot establish transport loss. The contact metrics describe supplied intervals and the durations for which both boundaries are available. Unknown boundaries, impact forces, collision severity, and real-world safety are outside the evidence of this replay. Comparisons should use the same units, observation window, provenance, and reference definitions.

## Passive rigid-body contact experiment

The isolated [contact fixture](scenarios/contact_validation.sdf) uses a 1 kg, 0.6 m cube dropped vertically from a center height of 1.2 m onto a plane at zero elevation. A stationary control box centered at `(3, -2, 1) m` is clear of the plane and drop. The fixture explicitly selects DART and requests collision names in contact reports. The solver and collision detector use runtime defaults.

The Harmonic Contact system reads physics-generated contact data for named collision elements. The fixture publishes `gz.msgs.Contacts` on `/passive_contact/cube` and `/passive_contact/control`. The runner subscribes before starting the headless world. It verifies the cube–plane pair by scoped collision name in either order and records the positive snapshots using their simulation stamps. A decoded raw NDJSON stream retains the topic and full message for each received batch. Pose, clock, and statistics records use the existing versioned observation exporter. [Gazebo Harmonic contact-sensor guide](https://gazebosim.org/docs/harmonic/sensors/#contact-sensor) · [Gazebo Sim 8.15.0 Contact implementation](https://github.com/gazebosim/gz-sim/blob/gz-sim8_8.15.0/src/systems/contact/Contact.cc#L133-L163)

The Contact system publishes only when contact data is present. The first positive snapshot is the first received observation of contact. A silent interval provides no event boundary, and the last positive snapshot does not establish separation. When the expected pair appears, the measurement report retains one confirmed occurrence with unknown onset and end to represent evidence of at least one contact. Duration and total distinct episode count remain unknown. The control reports the count of received positive messages, and its true event count remains unknown. The server log confirms that both publishers initialized.

### Protocol and acceptance

Run three independent trials per timestep at 0.5, 1, and 2 ms. Each starts a fresh Gazebo server in its own Transport partition and runs for two simulated seconds. The analytic first-touch time for free fall from rest is `sqrt(2 × (1.2 − 0.3) / 9.81) = 0.428352937 s`, rounded to the nearest nanosecond for comparison. The height reference in the rest window is half the cube edge, 0.300 m. The batch writes the acceptance rules and fixture hashes before collecting each group's observations.

| Check | Declared acceptance |
| --- | --- |
| First received cube–plane contact | Absolute difference from the analytic first-touch time at most two timesteps plus 1 ms. The expected pair, timestamps, DART initialization, and reported timestep must be verified. |
| Cube rest | During 1.10–1.90 simulated seconds, at least 20 valid position samples, gaps no larger than 65 ms including window edges, and a maximum height error of 3 mm. |
| Stationary control | At least 20 positions, maximum displacement of 1 µm from the declared origin, and zero received contact messages. |
| Clock | At least 95% unique coverage against the declared step grid. |
| Within-timestep repeatability | All three trials complete. First-seen timestamp span is at most one timestep and resting mean height span is at most 1 mm. |

An ignored batch directory retains `summary.json`, exact generated world variants, and individual trial outcomes, logs, raw contact messages, measurements, and clock and pose exports. Positive samples can recur at consecutive physics steps. The summary records the observed contact cadence and gaps separately from the clock coverage. A numerical failure or incomplete batch exits nonzero and preserves the available evidence.

### Reproduce the experiment

Run from the repository root with the existing CPU image. The command mounts the checkout read-only and mounts the ignored results directory separately for output.

```bash
docker run --rm --pull=never --network none \
  --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  --mount "type=bind,source=$PWD/results,target=/workspace/results" \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  /usr/bin/python3 -B tests/passive-contact-experiment.py
```

Run the new contact unit tests separately with the same image. The existing Task 5 runner discovers them automatically. The Task 5, Task 6, and Task 7 offline run commands are listed in the [passive rigid-body measurement validation section](#passive-rigid-body-measurement-validation).

```bash
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  /usr/bin/python3 -SB -m unittest discover -s tests -p 'test_contact_validation.py' -v
```

### Observed results

All nine trials passed. Each cube–plane stream contained one positive snapshot per step from its first received snapshot through the final update at 2.000 simulated seconds. No collision names or contact timestamps were missing in those snapshots. All nine control trials returned zero contact messages and measured zero displacement.

| Timestep | First observed contact | Difference from ideal time | Positive snapshots per trial | Mean resting center height | Largest resting-height error | Span of trial mean resting heights |
| --- | --- | --- | --- | --- | --- | --- |
| 0.5 ms | 429.0 ms | +0.647063 ms | 3,143 | 0.299401465 m | 0.99704 mm | 0.001531 mm |
| 1 ms | 429.0 ms | +0.647063 ms | 1,572 | 0.299996902 m | 0.02023 mm | 0 mm |
| 2 ms | 430.0 ms | +1.647063 ms | 786 | 0.298353195 m | 2.04242 mm | 0.000933 mm |

The first observed timestamp was identical across all three trials at each timestep. The 1 ms group had the smallest resting-height error in this sweep. The three settings establish timestep sensitivity for this fixture and sampled rest window. They do not establish a convergence rate.

This experiment measures positive contact reports and geometric displacement for one simulated fixture. Simulator contact, continuous physical onset, and receipt time can differ. Step quantization, contact solver behavior, and transport scheduling can affect the observations. The experiment establishes no independent contact-force calibration, collision severity, or real-world physical fidelity.

## Consolidated passive physics report

The report combines saved Task 8.2 physics trials, Task 8.3 measurement replay and synthetic checks, and Task 8.4 contact trials. It generates deterministic version 1 JSON with per-trial values, explicit metric units, acceptance tolerances, recorded fixture checksums, and SHA-256 digests of the input JSON files. Missing measurements remain null, and aggregate ranges state how many trials supplied a value. Task 8.3 replay summarizes the same Task 8.2 runs and adds no independent trials.

From the repository root, run:

```bash
out=$(mktemp -d results/task8-5-XXXXXX)
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  -e PYTHONPATH=/workspace/src uav-avoidance-dev:task1 \
  /usr/bin/python3 -SB -m uav_avoidance.analysis.passive_physics_report \
  --physics results/task8-2-iumssqk_ \
  --measurements results/task8-3-ji2o0s6i \
  --contact results/task8-4-rl1qf7ok > "$out/summary.json"
```

The command reads saved JSON and starts no simulation. To run the report unit tests, replace the Python invocation and its options with `/usr/bin/python3 -SB -m unittest discover -s tests -p test_passive_physics_report.py`.

Positive contact snapshots provide evidence of the named collision pair. They leave independent event counts, exact onset, separation, and duration unavailable. Sampling coverage is relative to the declared time grid. The three timestep settings show sensitivity for this fixture and rest window, without establishing a convergence rate or a universally preferable timestep. Remaining research gaps include independent bench references with uncertainty, instrumentation for both contact boundaries, cross-host replication, and a claim-to-evidence table for the academic report.

## Automated Task 8 verification

From the repository root, run the Task 8 unit suites and validate the contact fixture SDF in the existing CPU image. The empty results mount demonstrates that the routine check is independent of saved experiments. SDF validation does not start a simulator.

```bash
docker run --rm --pull=never --network none \
  --tmpfs /workspace/results:ro \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-dev:task1 bash tests/task8-checks.sh
```

When the archived results are available, run the optional read-only replay. It regenerates the consolidation from the saved Task 8.2, 8.3, and 8.4 reports and compares it byte for byte with the saved Task 8.5 JSON. It exits nonzero on a mismatch.

```bash
docker run --rm --pull=never --network none \
  --mount "type=bind,source=$PWD,target=/workspace,readonly" \
  uav-avoidance-dev:task1 bash tests/task8-checks.sh --saved-artifacts \
    results/task8-2-iumssqk_ results/task8-3-ji2o0s6i \
    results/task8-4-rl1qf7ok results/task8-5-h25eDa/summary.json
```

The routine check covers metric arithmetic, record validation, missing evidence, tolerance checks, and report generation from synthetic inputs. The replay checks reproducibility of the archived report. The physical evidence remains limited to the original passive fixtures, host, and tested timesteps. Positive contact snapshots cannot establish an independent event count, continuous contact boundaries, or real-world safety.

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
