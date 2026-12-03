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
