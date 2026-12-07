#!/usr/bin/env python3
"""Collect bounded, offline evidence for the stock 4 ms simulated X3."""

import argparse
from contextlib import contextmanager
from copy import deepcopy
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import signal
import statistics
import subprocess
import tempfile
import time
import traceback
from uuid import uuid4
from xml.etree import ElementTree as ET

from uav_avoidance.adapters.x3_control import X3Control

ROOT = Path(__file__).resolve().parents[1]
SOURCE = Path("/usr/share/gz/gz-sim8/worlds/multicopter_velocity_control.sdf")
SOURCE_SHA = "836751d49d0049171586c5dbc58a18ad7a37ef8a475de9a796b5b1ff8168547b"
MODEL = ROOT / "assets/drones/x3_uav/model.sdf"
SCENE = ROOT / "scenarios/civilian_static_obstacles.sdf"
ZERO = (0.0, 0.0, 0.0, 0.0)
AXES = {"x": (0.5, 0., 0., 0.), "y": (0., 0.5, 0., 0.), "z_up": (0., 0., 0.5, 0.),
        "z_down": (0., 0., -0.5, 0.), "yaw": (0., 0., 0., 0.5)}
RESET_TOLERANCE_M = 1e-8
RESET_TOLERANCE_RAD = 1e-8


def make_world(directory, *, yaw=0, scene=False):
    source = SOURCE.read_bytes()
    if sha256(source).hexdigest() != SOURCE_SHA:
        raise ValueError("Unexpected packaged velocity-control world")
    document = ET.fromstring(source)
    world = document.find("world")
    x3 = None
    for include in world.findall("include"):
        uri = include.find("uri")
        if "X3 UAV/4" in uri.text:
            x3 = include
            uri.text = str(MODEL)
        elif "X4 UAV Config 1" in uri.text:
            world.remove(include)
        else:
            raise ValueError(f"Unknown stock include: {uri.text}")
    model = ET.parse(MODEL).find("model")
    for plugin in x3.findall("plugin"):
        model.append(deepcopy(plugin))
    if scene:
        document = ET.parse(SCENE).getroot()
        world = document.find("world")
        world.set("name", "civilian_static_obstacles_active")
        world.find("physics/max_step_size").text = "0.004"
        start = world.find("./model[@name='start_marker']/pose").text.split()
        pose = x3.find("pose")
        if pose is None:
            pose = ET.SubElement(x3, "pose")
        pose.text = f"{start[0]} {start[1]} 0.075 0 0 0"
        for include in world.findall("include"):
            uri = include.find("uri")
            if include.findtext("name") == "x3_display":
                world.remove(include)
            else:
                uri.text = str((SCENE.parent / uri.text).resolve())
        world.append(x3)
    elif yaw:
        ET.SubElement(x3, "pose").text = f"0 0 0 0 0 {yaw}"
    file = directory / "probe.sdf"
    ET.ElementTree(document).write(file, encoding="utf-8")
    return file, world.get("name"), ET.tostring(model, encoding="unicode")


@contextmanager
def server(*, yaw=0, scene=False, gui=False, seed=None, world_transform=None):
    with tempfile.TemporaryDirectory(prefix="x3-characterization-") as scratch:
        directory = Path(scratch)
        file, world, model = make_world(directory, yaw=yaw, scene=scene)
        if world_transform is not None:
            world_transform(file)
        partition = f"x3-probe-{uuid4().hex}"
        env = os.environ | {"GZ_PARTITION": partition, "GZ_IP": "127.0.0.1",
                            "GZ_SIM_RESOURCE_PATH": str(MODEL.parents[1])}
        args = ["gz", "sim", "-v", "4"]
        if seed is not None:
            args.extend(("--seed", str(seed)))
        args.append(str(file))
        if not gui:
            args.insert(2, "-s")
        log = directory / "gazebo.log"
        diagnostics = {"mode": "gui" if gui else "headless"}
        start = time.monotonic()
        with log.open("w") as stream:
            process = subprocess.Popen(args, env=env, stdout=stream, stderr=subprocess.STDOUT,
                                       start_new_session=True)
            if world_transform is not None:
                diagnostics["process_group"] = process.pid
            try:
                yield world, partition, model, start, diagnostics
            finally:
                if process.poll() is None:
                    os.killpg(process.pid, signal.SIGINT)
                try:
                    diagnostics["server_exit_code"] = process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    diagnostics["server_exit_code"] = process.wait(timeout=3)
                data = re.sub(r"\x1b\[[0-9;]*m", "", log.read_text(errors="replace"))
                diagnostics["warnings_errors"] = [
                    line for line in data.splitlines() if re.search(r"\[(?:Err|Wrn|Fatal)\]", line)
                ]
                diagnostics["controller_initialized"] = "Loaded system [gz::sim::systems::MulticopterVelocityControl]" in data
                diagnostics["motor_count"] = data.count("Loaded system [gz::sim::systems::MulticopterMotorModel]")
                diagnostics["dartsim"] = "gz-physics-dartsim-plugin" in data


def snapshot(observation):
    pose = observation.pose
    point = pose.position
    quat = pose.orientation
    yaw = math.atan2(2 * (quat.w * quat.z + quat.x * quat.y), 1 - 2 * (quat.y**2 + quat.z**2))
    return {"time_ns": pose.timestamp.nanoseconds, "position_m": (point.x, point.y, point.z),
            "orientation_xyzw": (quat.x, quat.y, quat.z, quat.w), "yaw_rad": yaw,
            "velocity_world_mps": observation.linear_velocity_world_mps}


def warmup(control, *, high=False):
    control.send_twist(0, 0, 0.5 if high else 0.1, 0)
    time.sleep(0.05)
    control.step(1250 if high else 1000)
    control.send_twist(*ZERO)
    time.sleep(0.05)
    control.step(650)
    point = snapshot(control.read_pose())
    if point["position_m"][2] < (1.6 if high else 0.25):
        raise RuntimeError(f"X3 did not reach the required initial hover height: {point}")
    return point


def connect(world, partition):
    return X3Control(world, partition=partition, timeout_s=9)


def rollout(control, action, count=30, substeps=25):
    samples = [snapshot(control.read_pose())]
    for _ in range(count):
        step = control.control_step(action, substeps)
        row = snapshot(step.observation)
        row.update(iteration=step.after.iterations, wall_seconds=step.wall_seconds)
        samples.append(row)
    return samples


def curve_metrics(samples, axis, direction=1):
    first = samples[0]
    t0 = first["time_ns"]
    times = [(row["time_ns"]-t0)/1e9 for row in samples]
    if axis == "yaw":
        coordinates = [row["yaw_rad"] for row in samples]
        velocity = [math.remainder(b-a, 2*math.pi) / (tb-ta)
                    for a, b, ta, tb in zip(coordinates, coordinates[1:], times, times[1:])]
    else:
        index = "xyz".index(axis[0])
        coordinates = [row["position_m"][index] for row in samples]
        velocity = [row["velocity_world_mps"][index] for row in samples[1:]]
    velocity = [direction * value for value in velocity]
    steady = statistics.mean(velocity[-10:])

    def threshold(fraction):
        target = steady * fraction
        for i, value in enumerate(velocity):
            if value >= target:
                # Crossing estimated within control intervals. The first
                # velocity value averages motion over the first interval.
                previous = velocity[i-1] if i else 0
                return times[i] + (times[i+1]-times[i]) * (target-previous)/(value-previous)

    if steady <= 0:
        raise RuntimeError(f"Nonpositive directed response for {axis}: {steady}")
    t05, t10, t63, t90 = [threshold(fraction) for fraction in (0.05, 0.1, 0.632, 0.9)]
    half = next((value for value, t in zip(coordinates, times) if math.isclose(t, 1.5)), None)
    return {"steady_signed": steady * direction, "delay_5_percent_s": t05,
            "time_constant_from_onset_s": t63-t05, "rise_10_to_90_s": t90-t10,
            "delta_at_1_5": half-coordinates[0] if half is not None else None,
            "delta_at_3": coordinates[-1]-coordinates[0]}


def response(axis):
    with server() as (world, partition, _, _, diag):
        result = {"server": diag}
        with connect(world, partition) as control:
            control.pause()
            result["hover"] = warmup(control, high=axis == "z_down")
            result["samples"] = rollout(control, AXES[axis])
            result["metrics"] = curve_metrics(result["samples"], axis, -1 if axis == "z_down" else 1)
    return result


def probe_frame():
    with server(yaw=math.pi/2) as (world, partition, _, _, diag):
        with connect(world, partition) as control:
            control.pause()
            warmup(control)
            samples = rollout(control, AXES["x"], count=10, substeps=50)
            delta = [b-a for a, b in zip(samples[0]["position_m"], samples[-1]["position_m"])]
    return {"samples": samples, "delta_m": delta, "server": diag}


def altitude(action):
    with server() as (world, partition, _, _, diag):
        with connect(world, partition) as control:
            control.pause()
            warmup(control)
            samples = rollout(control, action, count=50, substeps=50)
            heights = [row["position_m"][2] for row in samples]
    return {"samples": samples, "drift_mm": 1000*(heights[-1]-heights[0]),
            "span_mm": 1000*(max(heights)-min(heights)), "server": diag}


def persistence():
    with server() as (world, partition, _, _, diag):
        with connect(world, partition) as control:
            paused = control.pause()
            resumed = control.resume()
            repaused = control.pause()
            initial = warmup(control)
            control.send_twist(*AXES["x"])
            time.sleep(0.05)
            samples = [initial]
            for _ in range(10):
                control.step(50)
                samples.append(snapshot(control.read_pose()))
    return {"samples": samples, "publications_during_window": 1,
            "pause_resume_iterations": [s.iterations for s in (paused, resumed, repaused)],
            "pause_resume_times_ns": [s.timestamp.nanoseconds for s in (paused, resumed, repaused)],
            "server": diag}


def request(partition, endpoint, message):
    from gz.msgs10.boolean_pb2 import Boolean
    from gz.transport13 import Node, NodeOptions

    options = NodeOptions()
    options.partition = partition
    node = Node(options)
    ok, reply = node.request(endpoint, message, type(message), Boolean, 2000)
    return {"request_ok": bool(ok), "ack": bool(ok and reply.data)}


def fresh_baseline():
    with server() as (world, partition, _, start, diag):
        with connect(world, partition) as control:
            control.pause()
            initial = snapshot(control.read_pose())
            ready_s = time.monotonic() - start
            control.step(50)
            idle = snapshot(control.read_pose())
            hover = warmup(control)
            hover_s = time.monotonic() - start
    return {"initial": initial, "idle": idle, "hover": hover,
            "ready_wall_s": ready_s, "hover_wall_s": hover_s, "server": diag}


def reset_probe(kind, baseline):
    from gz.msgs10.entity_factory_pb2 import EntityFactory
    from gz.msgs10.entity_pb2 import Entity
    from gz.msgs10.pose_pb2 import Pose
    from gz.msgs10.pose_v_pb2 import Pose_V
    from gz.msgs10.world_control_pb2 import WorldControl
    from uav_avoidance.adapters.gazebo_transport import GazeboTransportReader

    result = {"mechanism": kind}
    with server() as (world, partition, model, _, diag):
        result["server"] = diag
        prefix = f"/world/{world}"
        with connect(world, partition) as control:
            control.pause()
            warmup(control)
            control.control_step(AXES["x"], 150)
            result["before"] = snapshot(control.read_pose())
        start = time.monotonic()
        try:
            if kind in ("all", "time_only"):
                cmd = WorldControl(pause=True)
                setattr(cmd.reset, kind, True)
                reply = request(partition, prefix+"/control", cmd)
            elif kind in ("set_pose", "set_pose_vector"):
                target = baseline["initial"]["position_m"]
                pose = Pose(name="x3")
                pose.position.x, pose.position.y, pose.position.z = target
                pose.orientation.w = 1
                if kind == "set_pose_vector":
                    with GazeboTransportReader(world, partition=partition, timeout_s=3) as reader:
                        pose.id = next(item.entity_id for item in reader.list_models(timeout_s=3) if item.name == "x3")
                    payload = Pose_V()
                    payload.pose.add().CopyFrom(pose)
                else:
                    payload = pose
                reply = request(partition, prefix + "/" + kind, payload)
            else:
                reply = request(partition, prefix+"/remove", Entity(name="x3", type=Entity.MODEL))
                result["remove"] = reply
                if reply["ack"]:
                    # UserCommands consumes the request during an update.
                    request(partition, prefix+"/control", WorldControl(pause=True, multi_step=1))
                    time.sleep(0.22)
                    reply = request(partition, prefix+"/create",
                                    EntityFactory(sdf=f"<sdf version='1.6'>{model}</sdf>", name="x3"))
                    request(partition, prefix+"/control", WorldControl(pause=True, multi_step=1))
            result["request"] = reply
            if reply["ack"]:
                time.sleep(0.16)
                with connect(world, partition) as control:
                    control.pause()
                    result["after"] = snapshot(control.read_pose())
                    result["ready_wall_s"] = time.monotonic()-start
                    control.step(50)
                    result["idle"] = snapshot(control.read_pose())
                    result["idle_error_m"] = math.dist(result["idle"]["position_m"], baseline["idle"]["position_m"])
                    result["idle_yaw_error_rad"] = abs(math.remainder(
                        result["idle"]["yaw_rad"]-baseline["idle"]["yaw_rad"], 2*math.pi))
                    result["matches_fresh_idle"] = (result["idle_error_m"] <= RESET_TOLERANCE_M
                                                    and result["idle_yaw_error_rad"] <= RESET_TOLERANCE_RAD)
                    result["hover"] = warmup(control)
                    result["hover_wall_s"] = time.monotonic()-start
                    result["hover_error_m"] = math.dist(result["hover"]["position_m"], baseline["hover"]["position_m"])
                    result["matches_fresh_hover"] = result["hover_error_m"] <= RESET_TOLERANCE_M
        except Exception as error:
            result["error"] = f"{type(error).__name__}: {error}"
            traceback.print_exc()
        result["wall_s_to_result"] = time.monotonic()-start
    return result


def scripted_rollout(control):
    warmup(control)
    samples = [snapshot(control.read_pose())]
    for action in (AXES["x"], AXES["y"], ZERO):
        samples.extend(rollout(control, action, count=5)[1:])
    return samples


def repeat(gui=False, seed=42):
    with server(gui=gui, seed=seed) as (world, partition, _, start, diag):
        with connect(world, partition) as control:
            control.pause()
            ready = time.monotonic()-start
            samples = scripted_rollout(control)
    return {"samples": samples, "ready_wall_s": ready, "server": diag}


def repeat_reset_all(seed):
    from gz.msgs10.world_control_pb2 import WorldControl

    trials = []
    with server(seed=seed) as (world, partition, _, started, diag):
        for index in range(5):
            if index:
                started = time.monotonic()
                reply = request(partition, f"/world/{world}/control", WorldControl(pause=True, reset={"all": True}))
                if not reply["ack"]:
                    raise RuntimeError(f"Reset all was rejected: {reply}")
                time.sleep(0.16)
            with connect(world, partition) as control:
                clock = control.pause()
                if clock.iterations != 0 or clock.timestamp.nanoseconds != 0:
                    raise RuntimeError(f"Trial {index+1} did not start at iteration and time zero: {clock}")
                ready = time.monotonic() - started
                trials.append({"ready_wall_s": ready, "samples": scripted_rollout(control)})
    return {"trials": trials, "server": diag}


def speed():
    with server() as (world, partition, _, _, diag):
        with connect(world, partition) as control:
            control.pause()
            warmup(control)
            before = control.pause()
            control.read_pose()
            start = time.monotonic()
            batches = 0
            while time.monotonic()-start < 60:
                after = control.control_step(ZERO, 25).after
                batches += 1
            elapsed = time.monotonic()-start
    simulated = (after.timestamp.nanoseconds-before.timestamp.nanoseconds)/1e9
    return {"batches": batches, "substeps": 25, "sim_s": simulated, "wall_s": elapsed,
            "sim_s_per_wall_s": simulated/elapsed, "server": diag}


def active_scene():
    with server(scene=True) as (world, partition, _, _, diag):
        with connect(world, partition) as control:
            control.pause()
            spawned = snapshot(control.read_pose())
            hover = warmup(control)
            hover_samples = rollout(control, ZERO, count=5, substeps=50)
            samples = rollout(control, AXES["x"], count=5, substeps=50)
    return {"world": world, "spawned": spawned, "hover": hover, "hover_samples": hover_samples,
            "samples": samples, "server": diag}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("responses", "altitude", "reset", "repeat", "repeat_reset_all", "gui", "throughput", "scene", "smoke"))
    parser.add_argument("--seed", type=int, default=42, help="Gazebo seed for repeat and GUI phases")
    parser.add_argument("--output", type=Path, required=True, help="Fresh JSON file in a writable evidence directory")
    args = parser.parse_args()
    phase = args.phase
    cases = {
        "responses": {axis: lambda axis=axis: response(axis) for axis in AXES} | {"frame": probe_frame},
        "altitude": {"zero": lambda: altitude(ZERO), "forward": lambda: altitude(AXES["x"]),
                     "persistence": persistence},
        "repeat": {f"run_{index+1}": lambda: repeat(seed=args.seed) for index in range(5)},
        "repeat_reset_all": {"reset_all": lambda: repeat_reset_all(args.seed)},
        "gui": {"gui": lambda: repeat(gui=True, seed=args.seed)},
        "throughput": {"headless": speed},
        "scene": {"active": active_scene},
        "smoke": {"fresh": fresh_baseline},
    }
    if phase == "reset":
        baseline = fresh_baseline()
        cases["reset"] = {"restart": lambda: baseline} | {
            kind: lambda kind=kind: reset_probe(kind, baseline)
            for kind in ("all", "time_only", "set_pose", "set_pose_vector", "respawn")
        }
    report = {"schema_version": 1, "phase": phase, "stock_world_sha256": SOURCE_SHA,
              "local_model_sha256": sha256(MODEL.read_bytes()).hexdigest(),
              "stock_step_ns": 4_000_000,
              "seed": args.seed if phase in ("repeat", "repeat_reset_all", "gui") else None, "cases": {}}
    for key, operation in cases[phase].items():
        started = time.monotonic()
        try:
            report["cases"][key] = operation()
            print(f"{phase}/{key}: collected", flush=True)
        except Exception as error:
            report["cases"][key] = {"error": f"{type(error).__name__}: {error}"}
            traceback.print_exc()
        report["cases"][key]["case_wall_s"] = time.monotonic()-started
    with args.output.open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2, allow_nan=False)
        stream.write("\n")
    return 1 if any("error" in result for result in report["cases"].values()) else 0


if __name__ == "__main__":
    raise SystemExit(main())
