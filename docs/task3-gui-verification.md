# Task 3 WSLg verification

Verified on December 3, 2026 on Windows 11 with Ubuntu 24.04.5 LTS under WSL2 and WSLg 1.0.79. Docker Desktop reported the `default` context and the `runc` default runtime. Gazebo Sim reported version 8.15.0.

## Display and image

```text
DISPLAY=:0
WAYLAND_DISPLAY=wayland-0
XDG_RUNTIME_DIR=/run/user/1000
XAUTHORITY=
/mnt/wslg/.X11-unix/X0                  UNIX socket
/mnt/wslg/runtime-dir/wayland-0          UNIX socket
/run/user/1000/wayland-0                 symlink to the WSLg socket
/dev/dxg                                 character device 10:258
```

The GUI uses Qt's X11 backend via WSLg. Docker verified the X11 and WSL driver bind mounts as read-only. The development and GUI Compose projects ran independently. Building the GUI image from the Task 1 image installed `libqt5svg5:amd64 5.15.13-1` from Ubuntu's APT repository. The version follows that repository. Installing the SVG plugin resolved Qt's unsupported-image errors for Gazebo icons.

## Missing scene and correction

At first, Gazebo opened a window and reported that it had created a 3D View, but the owner reported a blank viewport. The GUI's renderer and the simulation clock were active. The world advertised no `/world/task1_empty/scene/info` service because the SDF explicitly loaded only the Physics system. The existing empty world now loads SceneBroadcaster and sets a grid and background. It retains the original physics settings and contains zero models. [Gazebo Harmonic server configuration](https://gazebosim.org/api/sim/8/server_config.html)

After recreation, the following command returned scene data in both rendering modes.

```bash
docker compose -p uav-avoidance-gui -f compose.yaml -f compose.gui.yaml exec -T dev timeout 10s gz service -s /world/task1_empty/scene/info --reqtype gz.msgs.Empty --reptype gz.msgs.Scene --timeout 5000 --req ''
```

```text
background {
  r: 0.18
  g: 0.22
  b: 0.28
  a: 1
}
shadows: true
grid: true
origin_visual: true
```

The owner confirmed the grid was visible after the restart. Gazebo's `/gui/screenshot` service returned `data: true` and produced a 581 × 797 RGB PNG. The captured viewport showed the grid. The local evidence is `results/task3-gui-viewport.png`, which Git ignores.

## Rendering results

Launch, inspection, and shutdown commands are in the [README](../README.md#gazebo-gui-on-windows-with-wslg). Both GUI configurations and the Task 1 CPU and GPU Compose configurations passed `config --quiet`.

**Software mode** used the production GUI override in a separate verification project and returned:

```text
GL_VERSION = 4.5 (Compatibility Profile) Mesa 25.2.8-0ubuntu0.24.04.5
GL_VENDOR = Mesa
GL_RENDERER = llvmpipe (LLVM 20.1.2, 256 bits)
[GUI] [Msg] Added plugin [3D View] to main window
[Dbg] [SystemManager.cc:80] Loaded system [gz::sim::systems::SceneBroadcaster] for entity [1]
user=developer privileged=false devices=null requests=null
```

The test queried both scene data and a simulation statistics sample, then stopped its own Compose project.

**Hardware mode** initially selected llvmpipe despite the device mapping. Setting `GALLIUM_DRIVER=d3d12` selected the intended Mesa backend. On this host the verified launch selected NVIDIA with `MESA_D3D12_DEFAULT_ADAPTER_NAME=NVIDIA`. [Microsoft WSLg container integration](https://github.com/microsoft/wslg/blob/main/samples/container/Containers.md) · [GPU adapter selection](https://github.com/microsoft/wslg/wiki/GPU-selection-in-WSLg)

```text
GL_VERSION = 4.6 (Compatibility Profile) Mesa 25.2.8-0ubuntu0.24.04.5
GL_VENDOR = Microsoft Corporation
GL_RENDERER = D3D12 (NVIDIA GeForce RTX 4050 Laptop GPU)
```

After approximately 62 seconds the corrected hardware session reported 59,935 iterations and `status=running restarts=0 privileged=false`. The logs contained no fatal or error-level messages. Qt reported its container-local runtime directory, a WorldStats layout warning, and an Ogre anti-aliasing fallback. The confirmed hardware GUI was left running.

## Headless regression

```bash
docker compose exec -T dev bash tests/gazebo-smoke.sh
```

```text
[Msg] Serving scene information on [/world/task1_empty/scene/info]
[Dbg] [gz.cc:434] Shutting down gz-sim-server
PASS: Gazebo loaded the empty world and physics system, then exited without warnings or errors (100 requested iterations).
```

Verified scope covers the empty world's Windows desktop viewport and CPU fallback. Native Wayland forwarding and rendering sensors were outside this run.
