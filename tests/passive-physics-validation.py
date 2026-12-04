#!/usr/bin/env python3
"""Run three offline headless trials of an instrumented civilian cube world."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
from xml.etree import ElementTree as ET

from uav_avoidance.adapters.gazebo_transport import (
    _clock_timestamp, _pose_sample, _simulation_statistics, _time_ns,
)
from uav_avoidance.analysis import physics_validation as v
from uav_avoidance.analysis.export import ExportRecord, read_csv, read_ndjson, write_csv, write_ndjson
from uav_avoidance.errors import DataUnavailableError, InvalidRecordError
from uav_avoidance.state import ModelIdentity, PoseSample, SimulationStatistics

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "scenarios/civilian_demo.sdf"
WORLD = "civilian_demo"
FIXTURES = ("drop_cube", "frame_marker", *v.AXES)
ITERATIONS = 2000
TRIALS = 3
STREAMS = ("pose/info", "clock", "stats")
EXPECTED_ENGINE = "gz-physics-dartsim-plugin"
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def save_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def fixture_sdf(source):
    tree = ET.fromstring(source)
    world = tree.find("world")
    markers = {"frame_marker": v.ORIGIN, **v.LOCAL_PROBES}
    for name, position in markers.items():
        model = ET.SubElement(world, "model", name=name)
        ET.SubElement(model, "static").text = "true"
        if name == "frame_marker":
            pose = ET.SubElement(model, "pose", rotation_format="quat_xyzw")
            pose.text = " ".join(map(str, (*position, *v.MARKER_Q_XYZW)))
        else:
            pose = ET.SubElement(model, "pose", relative_to="frame_marker")
            pose.text = " ".join(map(str, (*position, 0, 0, 0)))
        link = ET.SubElement(model, "link", name="body")
        visual = ET.SubElement(link, "visual", name="shape")
        geometry = ET.SubElement(visual, "geometry")
        if name == "frame_marker":
            ET.SubElement(ET.SubElement(geometry, "box"), "size").text = "0.20 0.12 0.08"
        else:
            ET.SubElement(ET.SubElement(geometry, "sphere"), "radius").text = "0.04"
    return ET.tostring(tree, encoding="utf-8", xml_declaration=True)


def collect(sdf, log_path, report):
    from gz.msgs10.clock_pb2 import Clock
    from gz.msgs10.pose_v_pb2 import Pose_V
    from gz.msgs10.world_stats_pb2 import WorldStatistics
    from gz.transport13 import Node

    os.environ.update(GZ_PARTITION=f"passive-validation-{uuid4().hex}", GZ_IP="127.0.0.1")
    for name in ("DISPLAY", "WAYLAND_DISPLAY"):
        os.environ.pop(name, None)

    messages = {name: [] for name in STREAMS}
    node = Node()
    subscribed = []
    command = ["gz", "sim", "-s", "-r", "-v", "4", "--iterations", str(ITERATIONS), str(sdf)]
    report["server_command"] = command
    try:
        for name, cls in zip(STREAMS, (Pose_V, Clock, WorldStatistics), strict=True):
            topic = f"/world/{WORLD}/{name}"
            if not node.subscribe(cls, topic, messages[name].append):
                report["issues"].append(f"Subscription failed for {topic}")
                return messages
            subscribed.append(topic)
        with log_path.open("w", encoding="utf-8") as log:
            with subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                  start_new_session=True) as server:
                try:
                    server.wait(timeout=15)
                finally:
                    if server.poll() is None:
                        report["issues"].append("Server exceeded wall-clock deadline")
                        os.killpg(server.pid, signal.SIGKILL)
                        server.wait(timeout=3)
                    report["server_exit_code"] = server.returncode
        if report["server_exit_code"]:
            report["issues"].append(f"Server exited with {report['server_exit_code']}")
    except (OSError, subprocess.TimeoutExpired) as error:
        report["issues"].append(str(error))
    finally:
        for topic in subscribed:
            node.unsubscribe(topic)
    return messages


def summarize(messages, report):
    records, marker = [], []
    times = {name: [] for name in STREAMS}
    read_errors, heights = [], {}
    absent_poses = dict.fromkeys(FIXTURES, 0)
    run_id = report["run_id"]

    for name, convert in (("clock", _clock_timestamp), ("stats", _simulation_statistics)):
        for msg in messages[name]:
            try:
                observation = convert(msg)
            except (DataUnavailableError, InvalidRecordError) as error:
                read_errors.append(f"{name}: {error}")
                continue
            stamp = observation if name == "clock" else observation.timestamp
            times[name].append(stamp.nanoseconds)
            records.append(ExportRecord(run_id, WORLD, observation))

    identities = {}
    for msg in messages["pose/info"]:
        observed = {}
        if not msg.HasField("header") or not msg.header.HasField("stamp"):
            read_errors.append("Pose frame missing timestamp")
            continue
        header = msg.header.stamp
        try:
            # Use the same timestamp validator as the adapter, including for empty frames.
            stamp = _time_ns(header)
        except InvalidRecordError as error:
            read_errors.append(f"pose/info: {error}")
            continue
        times["pose/info"].append(stamp)
        for pose in msg.pose:
            if pose.name not in absent_poses:
                continue
            identity = identities.setdefault(
                pose.name, ModelIdentity(run_id, WORLD, pose.id, pose.name))
            try:
                sample = _pose_sample(msg, identity)
            except (DataUnavailableError, InvalidRecordError) as error:
                read_errors.append(f"{pose.name}: {error}")
                continue
            observed[pose.name] = sample
            records.append(ExportRecord(run_id, WORLD, sample))
        for name in FIXTURES:
            if name not in observed or observed[name].position is None:
                absent_poses[name] += 1
        cube = observed.get("drop_cube")
        if cube and cube.position is not None:
            heights.setdefault(stamp, cube.position.z)
        origin = observed.get("frame_marker")
        if origin and origin.position and origin.orientation and all(
                name in observed and observed[name].position for name in v.AXES):
            def xyz(sample):
                return sample.position.x, sample.position.y, sample.position.z

            marker.append(v.marker_errors(xyz(origin), origin.orientation,
                                          {name: xyz(observed[name]) for name in v.AXES}))

    audits = {name: v.timestamp_audit(stamps, v.STEP_NS) for name, stamps in times.items()}
    stats = [r.observation for r in records if isinstance(r.observation, SimulationStatistics)]
    iterations = [s for s in stats if s.iterations is not None and s.paused is False]
    offsets = sorted({s.iterations - s.timestamp.nanoseconds // v.STEP_NS for s in iterations})
    step_sizes = sorted({s.step_size_ns for s in stats}, key=lambda size: size or 0)
    marker_max = {key: max(values, default=None) for key, values in zip(
        ("marker_translation_m", "marker_angle_rad", "marker_axis_m"),
        zip(*marker, strict=True) if marker else ((), (), ()), strict=True)}
    report.update(
        topic_counts={name: len(rows) for name, rows in messages.items()},
        timestamps=audits,
        exact_alignment=v.alignment_audit(*(times[name] for name in STREAMS)),
        iteration_metadata={"running_messages_with_iteration": len(iterations),
                            "first_iteration": iterations[0].iterations if iterations else None,
                            "last_iteration": iterations[-1].iterations if iterations else None,
                            "iteration_minus_sim_step": offsets, "reported_step_sizes_ns": step_sizes},
        missing_fixture_positions=absent_poses,
        marker={"complete_frames": len(marker), **marker_max},
        trajectory=v.trajectory_metrics(heights),
        reference_heights_m=v.reference_heights(heights),
        observation_errors=read_errors,
    )
    require = report["issues"].append
    if read_errors or any(absent_poses.values()):
        require("Missing or invalid observations")
    for name, audit in audits.items():
        if (not audit["observations"] or audit["backward_transitions"]
                or audit["off_step_grid"] or audit["duplicate_observations"]):
            require(f"{name} failed timestamp checks")
    if (len(offsets) != 1 or step_sizes != [v.STEP_NS]
            or any(a.iterations >= b.iterations for a, b in zip(iterations, iterations[1:]))):
        require("Invalid or inconsistent running iteration metadata")
    if len(marker) != len(times["pose/info"]) or any(
            value is None or value > v.LIMITS[key] for key, value in marker_max.items()):
        require("Marker transform exceeded limits or had insufficient observations")
    for name in ("fall", "rest"):
        data = report["trajectory"][name]
        if (data["samples"] < v.LIMITS[f"min_{name}_samples"]
                or data["max_gap_including_edges_ns"] > v.LIMITS["max_gap_ns"]):
            require(f"Insufficient {name} coverage")
        if data.get("max_abs_m", float("inf")) > v.LIMITS[f"{name}_max_m"]:
            require(f"{name} height errors exceeded limits or were unavailable")
    fall, rest = (report["trajectory"][name] for name in ("fall", "rest"))
    if (fall.get("rmse_m", float("inf")) > v.LIMITS["fall_rmse_m"]
            or abs(fall.get("fitted_gravity_m_s2", float("inf")) - v.GRAVITY_M_S2)
            > v.LIMITS["gravity_error_m_s2"]):
        require("Free-fall RMSE or fitted gravity exceeded limits or was unavailable")
    if rest.get("span_m", float("inf")) > v.LIMITS["rest_span_m"]:
        require("Resting-height span exceeded limit or was unavailable")
    return tuple(records)


def trial(directory, sdf):
    path = directory / "trial.json"
    report = json.loads(path.read_text(encoding="utf-8"))
    report["status"] = "incomplete"
    save_json(path, report)
    started = time.monotonic()
    try:
        messages = collect(sdf, directory / "gazebo.log", report)
        records = summarize(messages, report)
        log = ANSI.sub("", (directory / "gazebo.log").read_text(encoding="utf-8", errors="replace"))
        report["physics_log"] = [line for line in log.splitlines()
                                 if EXPECTED_ENGINE in line or "collision detector" in line.lower()
                                 or "solver" in line.lower()]
        if EXPECTED_ENGINE not in log or re.search(r"\[Err\]|\[Error\]", log, re.IGNORECASE):
            report["issues"].append("Missing expected engine evidence or errors in Gazebo log")
        for extension, write, read in (("csv", write_csv, read_csv),
                                       ("ndjson", write_ndjson, read_ndjson)):
            output = directory / f"observations.{extension}"
            write(output, records)
            if read(output) != records:
                report["issues"].append(f"{extension} round trip failed")
        report["exported_records"] = len(records)
        report["status"] = "failed" if report["issues"] else "passed"
        if (not report["topic_counts"]["pose/info"]
                or not report["trajectory"]["fall"]["samples"]
                or not report["trajectory"]["rest"]["samples"]
                or not report["iteration_metadata"]["running_messages_with_iteration"]
                or report["marker"]["complete_frames"] == 0):
            report["status"] = "incomplete"
    except Exception as error:
        report["issues"].append(f"{type(error).__name__}: {error}")
    finally:
        report["duration_s"] = time.monotonic() - started
        save_json(path, report)
    print(f"{report['run_id']}: {report['status']} {report['issues']}", flush=True)
    return report["status"] != "passed"


def batch(results):
    directory = Path(tempfile.mkdtemp(prefix="task8-2-", dir=results))
    directory.chmod(0o755)
    print(f"Validation output: {directory}", flush=True)
    started = time.monotonic()
    source = SOURCE.read_bytes()
    sdf = directory / "measurement_world.sdf"
    sdf.write_bytes(fixture_sdf(source))
    metadata = {
        "schema_version": 1, "status": "incomplete", "world": WORLD,
        "fixture_names": FIXTURES,
        "source_sdf_sha256": hashlib.sha256(source).hexdigest(),
        "measurement_sdf_sha256": hashlib.sha256(sdf.read_bytes()).hexdigest(),
        "settings": {"engine_expected": EXPECTED_ENGINE, "solver": "runtime default",
                     "collision_detector": "runtime default", "timestep_ns": v.STEP_NS,
                     "target_real_time_factor": 1, "requested_iterations": ITERATIONS,
                     "gravity_vector_m_s2": (0, 0, -v.GRAVITY_M_S2),
                     "cube_size_m": 0.6, "cube_mass_kg": 1, "cube_start_z_m": v.START_Z_M,
                     "cube_rest_z_m": v.REST_Z_M, "fall_window_ns": v.FREE_NS,
                     "rest_window_ns": v.REST_NS, "repeat_reference_ns": v.REFERENCE_NS,
                     "marker_origin_m": v.ORIGIN, "marker_q_xyzw": v.MARKER_Q_XYZW,
                     "marker_probes_body_m": v.LOCAL_PROBES},
        "acceptance": v.LIMITS,
        "planned_trials": TRIALS,
        "limitations": [
            "One-way Transport subscriptions are throttled and can start after the first update.",
            "Unobserved simulation step slots include intentional topic cadence, startup and transport effects.",
            "Cross-topic alignment uses exact simulation timestamps and excludes ambiguous duplicate stamps.",
            "Repeatability at fixed reference times includes bounded interpolation error.",
            "Analytic free fall and resting height apply to this cube fixture and do not measure impact forces.",
        ],
    }
    summary = directory / "summary.json"
    save_json(summary, metadata)
    packages = subprocess.check_output(
        ["dpkg-query", "-W", "libgz-sim8", "libgz-physics7-dartsim", "libdart-core+collisions+odelcpsolver6.13",
         "libsdformat14", "python3-gz-transport13", "python3-gz-msgs10"], text=True, timeout=10)
    metadata["packages"] = dict(line.split("\t") for line in packages.splitlines())
    check = subprocess.run(["gz", "sdf", "-k", str(sdf)], capture_output=True, text=True, timeout=15)
    metadata["sdf_validation"] = {"exit_code": check.returncode, "output": (check.stdout + check.stderr).strip()}
    save_json(summary, metadata)
    if check.returncode or check.stdout.strip() != "Valid.":
        print(metadata["sdf_validation"])
        return 1
    reports = []
    for index in range(1, TRIALS + 1):
        run = directory / f"trial-{index}"
        run.mkdir()
        path = run / "trial.json"
        save_json(path, {"run_id": run.name, "status": "incomplete", "issues": []})
        result = subprocess.run(
            ["timeout", "--kill-after=3s", "28s", sys.executable, "-B", __file__,
             "--trial", str(run), "--sdf", str(sdf)], check=False)
        report = json.loads(path.read_text(encoding="utf-8"))
        if result.returncode not in (0, 1) or (result.returncode and "duration_s" not in report):
            report["issues"].append(f"Trial worker exited with {result.returncode}")
            save_json(path, report)
        reports.append(report)
    repeats = v.repeatability([report.get("reference_heights_m", {}) for report in reports])
    direct_heights = []
    for index, report in enumerate(reports, start=1):
        heights = {}
        export = directory / f"trial-{index}" / "observations.ndjson"
        if report.get("exported_records") is not None:
            for record in read_ndjson(export):
                sample = record.observation
                if (isinstance(sample, PoseSample) and sample.model.name == "drop_cube"
                        and sample.position is not None):
                    heights.setdefault(sample.timestamp.nanoseconds, sample.position.z)
        direct_heights.append(heights)
    repeat_passed = all(row["trials"] == TRIALS and row["span_m"] is not None
                        and row["span_m"] <= v.LIMITS["repeat_max_m"] for row in repeats.values())
    statuses = [row["status"] for row in reports]
    status = "passed" if statuses == ["passed"] * TRIALS and repeat_passed else "failed"
    if "incomplete" in statuses:
        status = "incomplete"
    metadata.update(status=status, trials=statuses, repeatability=repeats,
                    exact_repeatability=v.exact_repeatability(direct_heights), repeatability_passed=repeat_passed, duration_s=time.monotonic() - started)
    save_json(summary, metadata)
    print(f"Batch {status}: {summary}")
    return status != "passed"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--trial", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--sdf", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    sys.exit(trial(args.trial, args.sdf) if args.trial else batch(args.results.resolve()))
