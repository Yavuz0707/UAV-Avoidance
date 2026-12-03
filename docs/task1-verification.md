# Task 1 verification

Verified on December 3, 2026 from Ubuntu 24.04 WSL2 on Windows 11. The host reported WSL2 kernel `6.18.58.1-microsoft-standard-WSL2`, amd64, Docker Engine and CLI `29.10.1`, Compose `5.8.1`, and Buildx `v0.39.0`.

## Results

| Check | Result |
| --- | --- |
| CPU Compose configuration | Pass, validation exited 0 |
| CPU plus NVIDIA override | Pass, validation exited 0 |
| Docker image build and start | Pass, BuildKit exported the image and Compose reported the service up |
| Ubuntu, Python, virtual environment, and Gazebo | Pass, versions and executable path confirmed |
| Headless empty-world simulation | Pass, completed inside the timeout with clean simulator logs |
| CPU runtime without GPU devices | Pass, no device requests or NVIDIA device nodes |
| NVIDIA passthrough | Pass, one-off `nvidia-smi` detected an RTX 4050 |
| Workspace read and write | Pass, source probe succeeded as `developer` |
| Output persistence | Pass, ownership was `1000:1000` and content survived creation of a different container |
| Dev Containers configuration | Pass, CLI startup and execution with GPU availability disabled |
| Package manifest | Pass, all 814 APT entries matched the Dev Containers image |

The image uses the official Ubuntu base and signed OSRF repository. The CPU and GPU services share the same image so enabling the GPU affects only runtime device access. UID and GID build arguments align workspace writes with the host developer. The checkout bind mount also covers `results/`, so a separate Docker volume is unnecessary. The image-owned virtual environment stays outside the bind mount. The CPU image includes Gazebo Harmonic's full dependency set because it installs the official metapackage.

## Build

```bash
BUILDKIT_PROGRESS=plain docker compose build
```

Build output excerpt. The command exited 0.

```text
#7 9.649 /usr/share/keyrings/pkgs-osrf-archive-keyring.gpg: OK
#7 10.27 Get:5 https://packages.osrfoundation.org/gazebo/ubuntu-stable noble InRelease [4273 B]
#7 131.6 Setting up gz-harmonic (1.0.0-1~noble) ...
#12 exporting manifest list sha256:5180bf483896d9412256722f203be51cec557443f392880024863fa9c5d9a41f 0.0s done
#12 unpacking to docker.io/library/uav-avoidance-dev:task1 11.6s done
#12 DONE 50.6s
#13 resolving provenance for metadata file
#13 DONE 0.0s
 Image uav-avoidance-dev:task1 Built
```

## CPU startup, versions, simulator, and image size

The following is the passing shell trace. The APT manifest is in [task1-packages.tsv](task1-packages.tsv). The virtual environment reported `pip==24.0` from `python -m pip list --format=freeze`.

```text
+ docker compose config --quiet
+ docker compose -f compose.yaml -f compose.gpu.yaml config --quiet
+ docker compose up -d --no-build dev
 Container uav-avoidance-dev-1 Running
+ docker compose ps dev
NAME                  IMAGE                     COMMAND            SERVICE   CREATED          STATUS          PORTS
uav-avoidance-dev-1   uav-avoidance-dev:task1   "sleep infinity"   dev       35 seconds ago   Up 35 seconds
+ docker compose exec -T dev cat /etc/os-release
PRETTY_NAME="Ubuntu 24.04.5 LTS"
NAME="Ubuntu"
VERSION_ID="24.04"
VERSION="24.04.5 LTS (Noble Numbat)"
VERSION_CODENAME=noble
ID=ubuntu
ID_LIKE=debian
HOME_URL="https://www.ubuntu.com/"
SUPPORT_URL="https://help.ubuntu.com/"
BUG_REPORT_URL="https://bugs.launchpad.net/ubuntu/"
PRIVACY_POLICY_URL="https://www.ubuntu.com/legal/terms-and-policies/privacy-policy"
UBUNTU_CODENAME=noble
LOGO=ubuntu-logo
+ docker compose exec -T dev id
uid=1000(developer) gid=1000(developer) groups=1000(developer)
+ docker compose exec -T dev python --version
Python 3.12.3
+ docker compose exec -T dev python -m pip --version
pip 24.0 from /opt/venv/lib/python3.12/site-packages/pip (python 3.12)
+ docker compose exec -T dev python -m pip check
No broken requirements found.
+ docker compose exec -T dev python -c 'import sys; assert sys.prefix == "/opt/venv" and sys.prefix != sys.base_prefix; print(sys.executable)'
/opt/venv/bin/python
+ docker compose exec -T dev git --version
git version 2.43.0
+ docker compose exec -T dev gz sim --version
Gazebo Sim, version 8.15.0
Copyright (C) 2018 Open Source Robotics Foundation.
Released under the Apache 2.0 License.

+ docker compose exec -T dev dpkg-query -W gz-harmonic gz-sim8-cli libgz-sim8 python3.12 python3.12-venv python3-pip-whl git curl ca-certificates
ca-certificates	20261130ubuntu0.24.04.1
curl	8.5.0-2ubuntu10.16
git	1:2.43.0-1ubuntu7.5
gz-harmonic	1.0.0-1~noble
gz-sim8-cli	8.15.0-1~noble
libgz-sim8:amd64	8.15.0-1~noble
python3-pip-whl	24.0+dfsg-1ubuntu1.3
python3.12	3.12.3-1ubuntu0.18
python3.12-venv	3.12.3-1ubuntu0.18
+ docker compose exec -T dev bash tests/gazebo-smoke.sh
[Msg] Gazebo Sim Server v8.15.0
[Msg] Loading SDF world file[/workspace/scenarios/empty.sdf].
[Msg] Serving entity system service on [/entity/system/add]
[Dbg] [Physics.cc:1004] Loaded [gz::physics::dartsim::Plugin] from library [/usr/lib/x86_64-linux-gnu/gz-physics-7/engine-plugins/libgz-physics-dartsim-plugin.so]
[Dbg] [SystemManager.cc:80] Loaded system [gz::sim::systems::Physics] for entity [1]
[Msg] Loaded level [default]
[Msg] Serving world controls on [/world/task1_empty/control], [/world/task1_empty/control/state] and [/world/task1_empty/playback/control]
[Msg] Serving GUI information on [/world/task1_empty/gui/info]
[Msg] World [task1_empty] initialized with [smoke_physics] physics profile.
[Msg] Serving world SDF generation service on [/world/task1_empty/generate_world_sdf]
[Msg] Serving world names on [/gazebo/worlds]
[Msg] Resource path add service on [/gazebo/resource_paths/add].
[Msg] Resource path get service on [/gazebo/resource_paths/get].
[Msg] Resource path resolve service on [/gazebo/resource_paths/resolve].
[Msg] Resource paths published on [/gazebo/resource_paths].
[Msg] Server control service on [/server_control].
[Msg] Found no publishers on /stats, adding root stats topic
[Msg] Found no publishers on /clock, adding root clock topic
[Dbg] [SimulationRunner.cc:627] Creating PostUpdate worker threads: 1
[Dbg] [gz.cc:434] Shutting down gz-sim-server
PASS: Gazebo loaded the empty world and physics system, then exited without warnings or errors (100 requested iterations).
++ docker compose ps -q dev
+ docker inspect --format 'user={{.Config.User}} privileged={{.HostConfig.Privileged}} gpu={{json .HostConfig.DeviceRequests}} devices={{json .HostConfig.Devices}}' 3e6b5e9ff056ba78699c18f0751f61fcf1b66fd4a73d89bbda6710380ce83d53
user=developer privileged=false gpu=null devices=null
+ docker compose exec -T dev bash -ec 'test ! -e /dev/dxg && test ! -e /dev/nvidia0 && test ! -e /dev/nvidiactl; echo "No NVIDIA device nodes"'
No NVIDIA device nodes
+ docker image inspect uav-avoidance-dev:task1 --format '{{.Id}} {{.Architecture}} {{.Size}} bytes'
sha256:5180bf483896d9412256722f203be51cec557443f392880024863fa9c5d9a41f amd64 2589162805 bytes
+ docker image ls uav-avoidance-dev:task1
IMAGE                     ID             DISK USAGE   CONTENT SIZE   EXTRA
uav-avoidance-dev:task1   5180bf483896       2.59GB          566MB   U
```

Docker reported the Compose build at 2.59 GB disk usage and 566 MB content size. Dev Containers produced a new image digest under the same tag when it added its metadata, with this size from `docker image inspect`.

```text
sha256:17fdd8ed9a115acc5d26238387f737371d08dc78c836ed6933a4550ee8f010b8 amd64 2589165497 bytes
```

## Independent NVIDIA test

The GPU was tested with a one-off container while the CPU service ran. Command and output follow.

```text
+ docker compose -f compose.yaml -f compose.gpu.yaml run --rm --no-deps -T dev nvidia-smi
 Container uav-avoidance-dev-run-060ef001b63c Creating
 Container uav-avoidance-dev-run-060ef001b63c Created
Thu Dec  3 11:38:52 2026
+-----------------------------------------------------------------------------------------+
| NVIDIA-SMI 620.73.04              KMD Version: 621.40        CUDA UMD Version: 13.5     |
+-----------------------------------------+------------------------+----------------------+
| GPU  Name                 Persistence-M | Bus-Id          Disp.A | Volatile Uncorr. ECC |
| Fan  Temp   Perf          Pwr:Usage/Cap |           Memory-Usage | GPU-Util  Compute M. |
|                                         |                        |               MIG M. |
|=========================================+========================+======================|
|   0  NVIDIA GeForce RTX 4050 ...    On  |   00000000:01:00.0 Off |                  N/A |
| N/A   43C    P3             14W /   69W |       0MiB /   6141MiB |      0%      Default |
|                                         |                        |                  N/A |
+-----------------------------------------+------------------------+----------------------+

+-----------------------------------------------------------------------------------------+
| Processes:                                                                              |
|  GPU   GI   CI              PID   Type   Process name                        GPU Memory |
|        ID   ID                                                               Usage      |
|=========================================================================================|
|  No running processes found                                                             |
+-----------------------------------------------------------------------------------------+
```

The NVIDIA line reports driver-side CUDA capability. The image contains no CUDA toolkit. The timestamp above is the container's own output.

## Workspace and persistence

The source probe used `mktemp`, wrote and read back a line as `developer`, and removed its temporary file.

```bash
docker compose exec -T dev bash -ec '
  test -r /workspace/README.md
  probe=$(mktemp /workspace/src/task1-probe.XXXXXX)
  trap "rm -f -- \"$probe\"" EXIT
  printf "%s\n" workspace-write > "$probe"
  test "$(cat "$probe")" = workspace-write
  printf "Source read/write OK as %s\n" "$(id -un)"
'
```

The results probe ran the [README verification commands](../README.md#verify-the-cpu-environment), including `stat` on the WSL host, `docker compose up -d --no-build --force-recreate dev`, and `cat` inside the replacement container. Output excerpt follows.

```text
Source read/write OK as developer
 Container uav-avoidance-dev-1 Recreate
 Container uav-avoidance-dev-1 Recreated
 Container uav-avoidance-dev-1 Starting
 Container uav-avoidance-dev-1 Started
Output owner 1000:1000, container 3e6b5e9ff056ba78699c18f0751f61fcf1b66fd4a73d89bbda6710380ce83d53 -> 31e3724034479ec65d742862a34d6e71d1f0d566e9ac69d44687942375a26d80, persisted content task1-persistent-output
```

## Dev Containers

Used the installed VS Code Dev Containers extension `0.486.0` and its bundled CLI `0.91.0` with the WSL VS Code server's Node.js `v24.22.1`. These commands refer to those two existing executables through `node_path` and `cli_path`.

```bash
"$node_path" "$cli_path" --version
docker compose down
"$node_path" "$cli_path" up --workspace-folder "$PWD" --gpu-availability none
"$node_path" "$cli_path" exec --workspace-folder "$PWD" bash -ec 'pwd; id; python --version; python -c "import sys; assert sys.prefix == \"/opt/venv\"; print(sys.executable)"'
```

```text
0.91.0
{"outcome":"success","containerId":"9456375ebcb7e22c1f4a5e627023e48bbd786ab6b5749b1aeac6f44b964f0554","composeProjectName":"uav-avoidance","remoteUser":"developer","remoteWorkspaceFolder":"/workspace","ociAuthDiagnostics":{"authLookupWouldBeBlocked":false,"authLookupBlockedKinds":[],"authLookupBlockedReasons":[],"registryRedirectWouldPreventCredentialForwarding":false,"authServerRedirect":false}}
/workspace
uid=1000(developer) gid=1000(developer) groups=1000(developer)
Python 3.12.3
/opt/venv/bin/python
user=developer privileged=false gpu=null
APT manifest matches Dev Containers image
```

The headless smoke test also passed inside the CLI-created container. This validates the Dev Containers startup and remote shell. The graphical VS Code attachment and Python extension installation were outside the CLI check.

## Resolved failures and limits

- The first smoke assertion failed because Gazebo put ANSI color codes between parts of the physics log line. Gazebo itself started and shut down. The smoke script now strips those codes before asserting, and the final CPU and Dev Containers runs passed.
- An intermediate host test batch passed a trailing carriage return in the one-off GPU command. The WSL command transport was corrected and the rerun succeeded.
- BuildKit reported that the base `ubuntu` account had no mail spool during account removal. The bundled Dev Containers CLI reported a Node `url.parse()` deprecation warning. Both commands exited successfully.
- The verified setup is Linux amd64 under WSL2. GUI forwarding, GPU rendering, CUDA workloads, and the second developer's machine remain unverified. Clean rebuilds can pick up updates to the unpinned APT dependencies listed in the README.

The CPU development container was left running. No project dependencies were installed on the WSL host. The repository remains local.
