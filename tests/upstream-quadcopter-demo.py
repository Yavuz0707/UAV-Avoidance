#!/usr/bin/env python3
"""Run the stock Gazebo 8.15.0 quadcopter example with the local X3 asset."""

import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from math import atan2, hypot
import os
from pathlib import Path
import re
import signal
import subprocess
import tempfile
import time
from uuid import uuid4

from uav_avoidance.adapters.gazebo_transport import GazeboTransportReader
from uav_avoidance.analysis.export import ExportRecord, read_ndjson, write_ndjson

SOURCE = Path("/usr/share/gz/gz-sim8/worlds/quadcopter.sdf")
SOURCE_SHA256 = "1eb9563abe4c3d0b70d02f4b9c2ab021f9b83bb15faa10c56b93a94bf770f86a"
FUEL_URI = b"https://fuel.gazebosim.org/1.0/OpenRobotics/models/X3 UAV/4"
X3 = Path(__file__).resolve().parents[1] / "assets/drones/x3_uav/model.sdf"
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def prepare(directory):
    source = SOURCE.read_bytes()
    if sha256(source).hexdigest() != SOURCE_SHA256 or source.count(FUEL_URI) != 1:
        raise RuntimeError("Expected the unmodified Gazebo Sim 8.15.0 example")
    if not X3.is_file():
        raise RuntimeError(f"Local X3 model is missing: {X3}")
    target = directory / "upstream-quadcopter.sdf"
    target.write_bytes(source.replace(FUEL_URI, os.fsencode(X3)))
    validation = subprocess.run(
        ["gz", "sdf", "-k", str(target)], capture_output=True, text=True, timeout=10,
    )
    diagnostics = ANSI.sub("", validation.stdout + validation.stderr).strip()
    if validation.returncode != 0 or diagnostics != "Valid.":
        raise RuntimeError(f"Gazebo did not validate the prepared world: {diagnostics}")
    return target


def pulse(payload):
    # These are the two stock inputs documented in the upstream example.
    subprocess.run(
        ["gz", "topic", "-t", "/X3/gazebo/command/motor_speed", "--msgtype", "gz.msgs.Actuators",
         "-p", payload], check=True, timeout=5,
    )


def collect_motion():
    # Register the nested protobuf type used by the native Pose_V transport decoder.
    import gz.msgs10.pose_pb2  # noqa: F401

    with GazeboTransportReader("quadcopter", timeout_s=5) as reader:
        inventory = reader.list_models(timeout_s=2)
        model = next((item for item in inventory if item.name == "x3"), None)
        if model is None:
            raise RuntimeError("Scene inventory is missing the X3 model")
        clock = reader.read_clock(timeout_s=2)
        statistics = reader.read_statistics(timeout_s=2)
        if statistics.step_size_ns != 1_000_000 or statistics.paused is not False:
            raise RuntimeError("Expected a running world with a 1 ms timestep")

        samples = []

        def read_until(target_ns):
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                pose = reader.read_pose(model, timeout_s=min(1, max(0, deadline - time.monotonic())))
                samples.append(pose)
                if pose.timestamp.nanoseconds >= target_ns:
                    return pose
            raise TimeoutError("Did not reach the requested simulation timestamp")

        initial = read_until(600_000_000)
        pulse("velocity:[700, 700, 700, 700]")
        before_zero = read_until(initial.timestamp.nanoseconds + 500_000_000)
        pulse("velocity:[0, 0, 0, 0]")
        final = read_until(before_zero.timestamp.nanoseconds + 1_100_000_000)

    records = tuple(ExportRecord(model.run_id, model.world_name, record)
                    for record in (clock, statistics, *samples))
    return records, initial, before_zero, final


def check_scene():
    result = subprocess.check_output(
        ["gz", "service", "-s", "/world/quadcopter/scene/info", "--reqtype", "gz.msgs.Empty",
         "--reptype", "gz.msgs.Scene", "--timeout", "2000", "--req", ""],
        text=True, timeout=5,
    )
    names = ["X3/base_link", *(f"X3/rotor_{index}_visual" for index in range(4))]
    meshes = sorted(re.findall(r'filename: "([^"]+)"', ANSI.sub("", result)))
    if (not all(f'name: "{name}"' in result for name in names)
            or len(meshes) != 5 or not all(Path(mesh).is_file() for mesh in meshes)):
        raise RuntimeError("The headless scene did not resolve the expected X3 visuals")
    texture = X3.parent / "meshes/x3.png"
    if not texture.is_file():
        raise RuntimeError("X3 body texture is missing")
    return names, [Path(mesh).name for mesh in meshes]


def describe_pose(sample):
    return {
        "simulation_time_ns": sample.timestamp.nanoseconds,
        "frame": asdict(sample.frame),
        "position_m": asdict(sample.position) if sample.position is not None else None,
        "orientation_xyzw": asdict(sample.orientation) if sample.orientation is not None else None,
    }


def run_headless(world, output):
    log_path = output / "gazebo.log"
    with log_path.open("wb") as log:
        with subprocess.Popen(
            ["gz", "sim", "-s", "-r", "--iterations", "6500", "-v", "4", str(world)],
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        ) as server:
            try:
                records, initial, before_zero, final = collect_motion()
                export = output / "observations.ndjson"
                write_ndjson(export, records)
                if read_ndjson(export) != records:
                    raise RuntimeError("The NDJSON observations did not round-trip")
                names, meshes = check_scene()
                exit_code = server.wait(timeout=9)
            finally:
                if server.poll() is None:
                    os.killpg(server.pid, signal.SIGINT)
                    try:
                        server.wait(timeout=4)
                    except subprocess.TimeoutExpired:
                        os.killpg(server.pid, signal.SIGKILL)
                        server.wait(timeout=3)

    log = ANSI.sub("", log_path.read_text(errors="replace"))
    motors = log.count("Loaded system [gz::sim::systems::MulticopterMotorModel]")
    if (exit_code != 0 or motors != 4 or "gz-physics-dartsim-plugin" not in log
            or "World [quadcopter] initialized" not in log or "Shutting down gz-sim-server" not in log
            or re.search(r"\[(?:Err|Fatal)\]", log)):
        raise RuntimeError(f"Unexpected Gazebo initialization or shutdown. See {log_path}")

    poses = [row.observation for row in records[2:]]
    peak = max((sample for sample in poses if sample.position is not None),
               key=lambda pose: pose.position.z, default=None)
    attitudes = [sample.orientation for sample in poses if sample.orientation is not None]
    if (initial.position is None or final.position is None or peak is None
            or peak.position.z <= initial.position.z + 0.05
            or abs(final.position.z - initial.position.z) > 0.01):
        raise RuntimeError("The example did not show the expected sampled rise and return")

    report = {
        "schema_version": 1,
        "source_sha256": SOURCE_SHA256,
        "local_model_sha256": sha256(X3.read_bytes()).hexdigest(),
        "server_exit_code": exit_code,
        "loaded_motor_systems": motors,
        "visuals": names,
        "mesh_references": meshes,
        "observations": len(records),
        "simulation_step_ns": records[1].observation.step_size_ns,
        "initial": describe_pose(initial),
        "last_before_zero_command": describe_pose(before_zero),
        "sampled_peak": describe_pose(peak),
        "final": describe_pose(final),
        "orientation_samples": len(attitudes),
        "max_sampled_rotation_from_world_identity_rad": max(
            (2 * atan2(hypot(q.x, q.y, q.z), abs(q.w)) for q in attitudes), default=None),
    }
    payload = json.dumps(report, indent=2, allow_nan=False) + "\n"
    (output / "summary.json").write_text(payload, encoding="utf-8")
    print(payload, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--gui", action="store_true", help="Open the prepared world paused for inspection")
    mode.add_argument("--results", type=Path, help="Keep headless logs and observations under this directory")
    args = parser.parse_args()

    os.environ.setdefault("GZ_PARTITION", f"upstream-quadcopter-{uuid4().hex}")
    os.environ.setdefault("GZ_IP", "127.0.0.1")
    os.environ["GZ_SIM_RESOURCE_PATH"] = str(X3.parents[1])
    with tempfile.TemporaryDirectory(prefix="upstream-quadcopter-") as scratch:
        world = prepare(Path(scratch))
        if args.gui:
            return subprocess.call(["gz", "sim", "-v", "4", str(world)])
        output = (Path(tempfile.mkdtemp(prefix="task9-3-", dir=args.results))
                  if args.results is not None else Path(scratch))
        if args.results is not None:
            print(f"Headless evidence: {output}", flush=True)
        run_headless(world, output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
