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
