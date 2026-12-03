#!/usr/bin/env python3
"""Validate and launch the passive Gazebo worlds in the CPU test container."""

import os
import re
import signal
import subprocess
import tempfile
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit


ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "scenarios"
X3 = ROOT / "assets/drones/x3_uav"
WORLD_NAMES = {
    "empty": "task1_empty",
    "civilian_demo": "civilian_demo",
    "x3_demo": "x3_demo",
    "environment_demo": "environment_demo",
    "passive_demo": "passive_demo",
}
MODELS = [
    X3 / "model.sdf",
    *(ROOT / "assets/environment" / f"environment_{shape}" / "model.sdf"
      for shape in ("box", "cylinder", "wall")),
]
MESHES = {
    X3 / "meshes" / name
    for name in ("x3.dae", "propeller_ccw.dae", "propeller_cw.dae")
}
TEXTURE = X3 / "meshes/x3.png"
ANSI = re.compile(r"\x1b\[[0-9;]*m")
SIM_ERROR = re.compile(
    r"\[(?:err|error|fatal|wrn|warn)\]|(?:^|\s)(?:error|fatal):|"
    r"error code|segmentation fault|terminate called|"
    r"(?:unable|failed) to (?:find|load|resolve|open)|missing (?:mesh|texture)",
    re.IGNORECASE,
)


def local_file(path):
    path = path.resolve()
    if not path.is_relative_to(ROOT) or not path.is_file() or path.stat().st_size == 0:
        raise RuntimeError(f"Missing, empty, or non-local file: {path}")
    return path


def resolve_uri(source, value):
    if not value:
        raise RuntimeError(f"Empty URI in {source.relative_to(ROOT)}")
    uri = urlsplit(value.strip())
    if uri.scheme == "model" and uri.netloc == "x3_uav":
        return local_file(X3 / uri.path.lstrip("/"))
    if uri.scheme or uri.netloc or Path(uri.path).is_absolute():
        raise RuntimeError(f"Unsupported local URI in {source.relative_to(ROOT)}: {value}")
    return local_file(source.parent / uri.path)


def check_assets(worlds):
    for model in MODELS:
        config = ET.parse(local_file(model.with_name("model.config")))
        if resolve_uri(model, config.findtext("sdf")) != model:
            raise RuntimeError(f"model.config does not select {model.relative_to(ROOT)}")

    references = set()
    for source in [*worlds, *MODELS]:
        for uri in ET.parse(local_file(source)).iter("uri"):
            references.add(resolve_uri(source, uri.text))

    expected_models = set(MODELS)
    if not (expected_models | MESHES).issubset(references):
        raise RuntimeError("One or more required model or mesh references are absent")

    textures = set()
    for mesh in sorted(MESHES):
        for image in ET.parse(mesh).findall("./{*}library_images/{*}image/{*}init_from"):
            textures.add(resolve_uri(mesh, image.text))
    if TEXTURE not in textures:
        raise RuntimeError("The body mesh does not reference the required X3 texture")
    return f"{len(expected_models)} local models, {len(MESHES)} meshes, {len(textures)} texture"


def validate_sdf(path):
    result = subprocess.run(
        ["gz", "sdf", "-k", path.name], cwd=path.parent, capture_output=True,
        text=True, timeout=15,
    )
    output = ANSI.sub("", result.stdout + result.stderr).strip()
    if result.returncode or output != "Valid.":
        raise RuntimeError(f"gz sdf exited {result.returncode}: {output}")
    return output


def verify_x3_scene(world, env):
    result = subprocess.run(
        ["gz", "service", "-s", f"/world/{world}/scene/info",
         "--reqtype", "gz.msgs.Empty", "--reptype", "gz.msgs.Scene",
         "--timeout", "5000", "--req", ""],
        env=env, capture_output=True, text=True, timeout=10,
    )
    names = ["X3/base_link", *(f"X3/rotor_{index}_visual" for index in range(4))]
    meshes = [Path(name) for name in re.findall(r'filename: "([^"]+)"', result.stdout)]
    if (result.returncode or any(f'name: "{name}"' not in result.stdout for name in names)
            or len(meshes) != 5 or set(meshes) != MESHES):
        raise RuntimeError(f"Scene query did not return the five expected local X3 visuals:\n"
                           f"{result.stdout}{result.stderr}")


def run_headless(filename, world):
    env = os.environ.copy()
    for name in ("DISPLAY", "WAYLAND_DISPLAY"):
        env.pop(name, None)
    env.update(GZ_IP="127.0.0.1", GZ_PARTITION=f"uav-regression-{uuid.uuid4().hex}",
               GZ_SIM_RESOURCE_PATH=str(X3.parent))
    iterations = "100" if filename == "empty" else "3000"
    with tempfile.TemporaryFile(mode="w+t") as log:
        with subprocess.Popen(
            ["gz", "sim", "-s", "-r", "--iterations", iterations, "-v", "4", f"{filename}.sdf"],
            cwd=SCENARIOS, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        ) as server:
            started = time.monotonic()
            try:
                if filename in {"x3_demo", "passive_demo"}:
                    verify_x3_scene(world, env)
                server.wait(timeout=max(0, 30 - (time.monotonic() - started)))
            except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
                if server.poll() is None:
                    try:
                        os.killpg(server.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    server.wait()
                log.seek(0)
                raise RuntimeError(f"{error}\n{ANSI.sub('', log.read()).strip()}") from error

        log.seek(0)
        output = ANSI.sub("", log.read())
    markers = (
        f"World [{world}] initialized",
        "Loaded system [gz::sim::systems::Physics]",
        "Shutting down gz-sim-server",
    )
    if server.returncode or SIM_ERROR.search(output) or not all(marker in output for marker in markers):
        raise RuntimeError(f"Gazebo exited {server.returncode}:\n{output.strip()}")
    detail = f"{iterations} requested iterations, clean shutdown"
    if filename in {"x3_demo", "passive_demo"}:
        detail += ", five local X3 visuals"
    return detail


def main():
    start = time.monotonic()
    worlds = [SCENARIOS / f"{name}.sdf" for name in WORLD_NAMES]
    passed = failed = 0

    def check(label, action, *args):
        nonlocal passed, failed
        try:
            detail = action(*args)
        except (RuntimeError, OSError, ValueError, ET.ParseError, subprocess.SubprocessError) as error:
            failed += 1
            print(f"FAIL {label}: {error}", flush=True)
        else:
            passed += 1
            print(f"PASS {label}: {detail}", flush=True)

    check("Local asset references", check_assets, worlds)
    for path in [*worlds, *MODELS]:
        check(f"SDF {path.relative_to(ROOT)}", validate_sdf, path)
    for filename, world in WORLD_NAMES.items():
        check(f"Headless {filename}.sdf", run_headless, filename, world)

    print(f"{passed} passed, {failed} failed in {time.monotonic() - start:.2f}s", flush=True)
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
