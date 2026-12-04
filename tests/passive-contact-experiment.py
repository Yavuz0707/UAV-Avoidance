#!/usr/bin/env python3
"""Run nine bounded, headless contact trials in the existing Gazebo CPU image."""

import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import re
import signal
from statistics import median
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
from xml.etree import ElementTree as ET

from uav_avoidance.adapters.gazebo_transport import (
    _clock_timestamp, _pose_sample, _simulation_statistics, _time_ns,
)
from uav_avoidance.analysis.contact_validation import (
    ContactObservation, ideal_drop_time_ns, observed_span, positive_contact_trace,
)
from uav_avoidance.analysis.export import ExportRecord, write_ndjson
from uav_avoidance.analysis.measurement_metrics import (
    Measurement, MeasurementReport, SamplingWindow, Tolerance, contact_metrics, error_metrics,
    stationary_metrics, timing_metrics,
)
from uav_avoidance.analysis.physics_validation import GRAVITY_M_S2, REST_NS, REST_Z_M, START_Z_M, timestamp_audit
from uav_avoidance.errors import DataUnavailableError, InvalidRecordError
from uav_avoidance.state import CartesianPosition, ModelIdentity

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = ROOT / "scenarios/contact_validation.sdf"
WORLD = "contact_validation"
CUBE, CONTROL = "drop_cube", "stationary_control"
CONTROL_ORIGIN = CartesianPosition(3, -2, 1)
PAIR = ("drop_cube::body::cube_collision", "ground_plane::ground::plane_collision")
TOPICS = {
    "cube": "/passive_contact/cube", "control": "/passive_contact/control",
    "poses": f"/world/{WORLD}/pose/info", "clock": f"/world/{WORLD}/clock",
    "stats": f"/world/{WORLD}/stats",
}
ENGINE = "gz-physics-dartsim-plugin"
END_NS = 2_000_000_000
STEPS_NS = (500_000, 1_000_000, 2_000_000)
TRIALS_PER_STEP = 3
CLOCK_COVERAGE = 0.95
REST_SAMPLES = 20
REST_MAX_GAP_NS = 65_000_000
REST_REPEAT_SPAN_M = 0.001
CONTROL_MAX_M = 1e-6
FIRST_REFERENCE_NS = ideal_drop_time_ns(START_Z_M, REST_Z_M, GRAVITY_M_S2)
ANSI = re.compile(r"\x1b\[[0-9;]*m")


def rules(step_ns):
    return (
        Tolerance("cube.first_seen_abs_error", "ns", upper=2 * step_ns + 1_000_000),
        Tolerance("cube.rest.pairs", "count", lower=REST_SAMPLES),
        Tolerance("cube.rest.max_gap", "ns", upper=REST_MAX_GAP_NS),
        Tolerance("cube.rest.max_abs", "m", upper=0.003),
        Tolerance("control.positions", "count", lower=REST_SAMPLES),
        Tolerance("control.max", "m", upper=CONTROL_MAX_M),
        Tolerance("control.received_contact_messages", "count", upper=0),
        Tolerance("clock.coverage", "1", lower=CLOCK_COVERAGE),
    )


def save_json(path, data):
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps(data, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    temporary.replace(path)


def validate_sdf(fixture):
    with subprocess.Popen(["gz", "sdf", "-k", str(fixture)], text=True,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
        try:
            output, _ = process.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            output, _ = process.communicate()
            return {"passed": False, "output": ANSI.sub("", output).strip(), "timed_out": True}
    output = ANSI.sub("", output).strip()
    return {"passed": process.returncode == 0 and output == "Valid.", "output": output}


def collect(fixture, directory, step_ns, trial):
    from gz.msgs10.clock_pb2 import Clock
    from gz.msgs10.contacts_pb2 import Contacts
    from gz.msgs10.pose_v_pb2 import Pose_V
    from gz.msgs10.world_stats_pb2 import WorldStatistics
    from gz.transport13 import Node

    os.environ.update(GZ_PARTITION=f"passive-contact-{uuid4().hex}", GZ_IP="127.0.0.1")
    for variable in ("DISPLAY", "WAYLAND_DISPLAY"):
        os.environ.pop(variable, None)

    messages = {name: [] for name in TOPICS}
    types = (Contacts, Contacts, Pose_V, Clock, WorldStatistics)
    command = ["gz", "sim", "-s", "-r", "-v", "4", "--iterations", str(END_NS // step_ns), str(fixture)]
    trial.update(server_command=command, partition=os.environ["GZ_PARTITION"], server_exit_code=None)
    node = Node()
    subscribed = []
    try:
        for (name, topic), cls in zip(TOPICS.items(), types, strict=True):
            if not node.subscribe(cls, topic, messages[name].append):
                trial["missing_evidence"].append(f"Subscription rejected for {topic}")
                return messages
            subscribed.append(topic)
        with (directory / "gazebo.log").open("w", encoding="utf-8") as log:
            with subprocess.Popen(command, stdout=log, stderr=subprocess.STDOUT,
                                  start_new_session=True) as server:
                try:
                    server.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    trial["missing_evidence"].append("Server exceeded 15-second wall deadline")
                    os.killpg(server.pid, signal.SIGKILL)
                    server.wait(timeout=3)
                finally:
                    trial["server_exit_code"] = server.returncode
    except (OSError, subprocess.TimeoutExpired) as error:
        trial["missing_evidence"].append(str(error))
    finally:
        for topic in subscribed:
            node.unsubscribe(topic)
        trial["subscribed_topics"] = subscribed
    return messages


def contact_records(messages, directory, trial):
    from google.protobuf.json_format import MessageToDict

    samples = []
    with (directory / "contacts.ndjson").open("w", encoding="utf-8") as output:
        for name in ("cube", "control"):
            for message in messages[name]:
                raw = {"topic": TOPICS[name],
                       "message": MessageToDict(message, preserving_proto_field_name=True)}
                output.write(json.dumps(raw, allow_nan=False, separators=(",", ":")) + "\n")
                if not message.contact:
                    trial["missing_evidence"].append(f"Empty batch on {TOPICS[name]}")
                try:
                    envelope = contact_stamp(message)
                except InvalidRecordError as error:
                    trial["missing_evidence"].append(str(error))
                    envelope = None
                if envelope is None:
                    trial["missing_evidence"].append(f"Missing contact batch timestamp on {TOPICS[name]}")
                for entry in message.contact:
                    try:
                        stamp = contact_stamp(entry)
                    except InvalidRecordError as error:
                        trial["missing_evidence"].append(str(error))
                        stamp = None
                    if stamp is not None and envelope is not None and stamp != envelope:
                        trial["failures"].append(f"Inconsistent contact timestamps on {TOPICS[name]}")
                    if name == "cube":
                        samples.append(ContactObservation(entry.collision1.name or None,
                                                          entry.collision2.name or None, stamp))
    return samples


def contact_stamp(message):
    if message.HasField("header") and message.header.HasField("stamp"):
        return _time_ns(message.header.stamp)
    return None


def observations(messages, trial):
    run_id = trial["run_id"]
    records, clocks, statistics = [], [], []
    for name, convert, values in (("clock", _clock_timestamp, clocks),
                                  ("stats", _simulation_statistics, statistics)):
        for message in messages[name]:
            try:
                row = convert(message)
            except (InvalidRecordError, DataUnavailableError) as error:
                trial["missing_evidence"].append(f"{name}: {error}")
                continue
            records.append(ExportRecord(run_id, WORLD, row))
            values.append(row)

    poses = {CUBE: [], CONTROL: []}
    identities = {}
    for message in messages["poses"]:
        matching = {entry.name: entry for entry in message.pose if entry.name in poses}
        for name in poses:
            if name not in matching:
                trial["missing_evidence"].append(f"{name} missing from a pose frame")
                continue
            entry = matching[name]
            identity = identities.setdefault(name, ModelIdentity(run_id, WORLD, entry.id, name))
            try:
                pose = _pose_sample(message, identity)
            except (InvalidRecordError, DataUnavailableError) as error:
                trial["missing_evidence"].append(f"{name}: {error}")
                continue
            records.append(ExportRecord(run_id, WORLD, pose))
            poses[name].append(pose)
    return records, clocks, statistics, poses


def metric(name, unit, value, provenance="inferred"):
    return Measurement(name, unit, value, provenance if value is not None else "unavailable")


def evaluate(messages, directory, step_ns, trial):
    contact = positive_contact_trace(contact_records(messages, directory, trial), *PAIR)
    records, clocks, stats, poses = observations(messages, trial)
    write_ndjson(directory / "observations.ndjson", records)
    trial["messages_received"] = {name: len(rows) for name, rows in messages.items()}
    trial["contact_trace"] = {key: value for key, value in asdict(contact).items() if key != "timestamps_ns"}
    first = contact.first_seen_ns
    signed_error = None if first is None else first - FIRST_REFERENCE_NS
    contact_cadence = timestamp_audit(contact.timestamps_ns, step_ns)
    times = sorted(set(contact.timestamps_ns))
    intervals = [b - a for a, b in zip(times, times[1:])]
    trial.update(first_seen_ns=first, last_seen_ns=contact.last_seen_ns, signed_first_seen_error_ns=signed_error,
                 contact_cadence=contact_cadence, median_positive_spacing_ns=median(intervals) if intervals else None)

    start, end = REST_NS
    rest = [pose for pose in poses[CUBE] if start <= pose.timestamp.nanoseconds <= end]
    heights = [pose.position.z for pose in rest if pose.position is not None]
    rest_times = [start, *sorted({pose.timestamp.nanoseconds for pose in rest if pose.position is not None}), end]
    max_gap = max(b - a for a, b in zip(rest_times, rest_times[1:])) if heights else None
    trial["rest_mean_height_m"] = sum(heights) / len(heights) if heights else None
    clock_ns = [stamp.nanoseconds for stamp in clocks]
    stats_steps = sorted({row.step_size_ns for row in stats if row.step_size_ns is not None})
    trial["reported_step_sizes_ns"] = stats_steps

    log_path = directory / "gazebo.log"
    log = ANSI.sub("", log_path.read_text(encoding="utf-8", errors="replace")) if log_path.exists() else ""
    generators = {name: f"Contact system publishing on {TOPICS[name]}" in log for name in ("cube", "control")}
    trial["contact_publishers_logged"] = generators
    trial["physics_engine_log"] = next((line for line in log.splitlines() if ENGINE in line and "Loaded" in line), None)
    if not trial["physics_engine_log"] or not all(generators.values()):
        trial["missing_evidence"].append("Missing engine or contact publisher initialization evidence")
    if trial["server_exit_code"] not in (None, 0) or re.search(r"\[(?:Err|Error|Fatal)\]", log):
        trial["failures"].append("Simulator returned an error")
    if (first is None or not clocks or not stats or not heights or not poses[CONTROL]
            or contact.missing_pair_samples or contact.missing_timestamp_samples):
        trial["missing_evidence"].append("Required contact, clock, statistics, or pose evidence is incomplete")
    if contact.other_pair_samples or contact_cadence["off_step_grid"] or contact_cadence["backward_transitions"]:
        trial["failures"].append("Unexpected collision pair or positive timestamp ordering")
    if (stats and (stats_steps != [step_ns] or any(row.step_size_ns != step_ns for row in stats))):
        trial["failures"].append("Runtime statistics do not confirm the declared timestep")

    occurrence = (contact.occurrence,) if contact.occurrence is not None else None
    envelope_count = len(messages["control"]) if generators["control"] else None
    measurements = (
        *contact_metrics(occurrence),
        metric("cube.first_seen", "ns", first, "measured"),
        metric("cube.last_seen", "ns", contact.last_seen_ns, "measured"),
        metric("cube.first_seen_abs_error", "ns", abs(signed_error) if signed_error is not None else None),
        metric("cube.rest.max_gap", "ns", max_gap),
        *error_metrics(((pose.position.z if pose.position is not None else None, REST_Z_M)
                        for pose in rest) if poses[CUBE] else None, "m", "cube.rest"),
        *stationary_metrics(poses[CONTROL] or None, CONTROL_ORIGIN, "control"),
        metric("control.received_contact_messages", "count", envelope_count, "measured"),
        *timing_metrics(clock_ns or None, SamplingWindow(step_ns, END_NS, step_ns), "clock"),
    )
    report = MeasurementReport(trial["run_id"], "incomplete", measurements, rules(step_ns), occurrence)
    checks = report.checks()
    trial["tolerance_checks"] = checks
    trial["failures"].extend(name for name, status in checks.items() if status == "failed")
    trial["missing_evidence"].extend(name for name, status in checks.items() if status == "unavailable")
    control_qualified = generators["control"] and bool(clocks) and bool(poses[CONTROL])
    trial["control_event_count"] = None  # The topic never emits explicit negative frames.
    trial["control_displacement_max_m"] = next(row.value for row in measurements if row.name == "control.max")
    trial["control_capture_qualified"] = control_qualified
    trial["status"] = ("failed" if trial["failures"] else "incomplete" if trial["missing_evidence"] else "completed")
    report = MeasurementReport(trial["run_id"], trial["status"], measurements, rules(step_ns), occurrence)
    payload = report.to_json()
    if MeasurementReport.from_json(payload) != report:
        raise InvalidRecordError("Versioned measurement report failed its round trip")
    (directory / "measurements.json").write_text(payload, encoding="utf-8")


def run_trial(directory, fixture, step_ns):
    path = directory / "trial.json"
    trial = json.loads(path.read_text(encoding="utf-8"))
    started = time.monotonic()
    try:
        evaluate(collect(fixture, directory, step_ns, trial), directory, step_ns, trial)
    except Exception as error:
        trial["status"] = "incomplete"
        trial["missing_evidence"].append(f"{type(error).__name__}: {error}")
    finally:
        trial["wall_time_s"] = time.monotonic() - started
        save_json(path, trial)
    print(f"{trial['run_id']}: {trial['status']}, first seen {trial.get('first_seen_ns')} ns", flush=True)
    return trial["status"] != "completed"


def batch(results):
    directory = Path(tempfile.mkdtemp(prefix="task8-4-", dir=results))
    print(f"Contact experiment output: {directory}", flush=True)
    started = time.monotonic()
    source = FIXTURE.read_bytes()
    summary = directory / "summary.json"
    payload = {
        "schema_version": 1, "status": "incomplete", "world": WORLD,
        "fixture": str(FIXTURE.relative_to(ROOT)), "fixture_sha256": hashlib.sha256(source).hexdigest(),
        "configuration": {
            "steps_ns": STEPS_NS, "trials_per_step": TRIALS_PER_STEP, "simulated_time_ns": END_NS,
            "target_real_time_factor": 1, "engine": ENGINE, "solver": "runtime default",
            "collision_detector": "runtime default", "gravity_m_s2": GRAVITY_M_S2,
            "cube_mass_kg": 1, "cube_edge_m": 0.6, "cube_initial_height_m": START_Z_M,
            "cube_rest_reference_m": REST_Z_M, "control_position_m": asdict(CONTROL_ORIGIN),
            "pair": PAIR, "topics": TOPICS, "rest_window_ns": REST_NS,
            "ideal_first_touch_ns": FIRST_REFERENCE_NS,
            "contact_topic_semantics": "Positive-only snapshots; episode boundaries and durations unavailable.",
            "pose_topic": "SceneBroadcaster pose/info, capped at 60 messages per wall second",
        },
        "acceptance": {str(step): [asdict(rule) for rule in rules(step)] for step in STEPS_NS},
        "repeatability_limits": {"first_seen_span_ns": "at most one timestep", "rest_mean_span_m": REST_REPEAT_SPAN_M},
        "groups": {},
    }
    save_json(summary, payload)
    packages = subprocess.check_output(
        ["dpkg-query", "-W", "libgz-sim8", "libgz-physics7-dartsim", "libdart-core+collisions+odelcpsolver6.13",
         "libsdformat14", "python3-gz-transport13", "python3-gz-msgs10"], text=True, timeout=10)
    payload["packages"] = dict(line.split("\t") for line in packages.splitlines())
    for step in STEPS_NS:
        group_dir = directory / f"step-{step}-ns"
        group_dir.mkdir()
        tree = ET.fromstring(source)
        tree.find(".//max_step_size").text = f"{step / 1e9:.9f}"
        fixture = group_dir / "world.sdf"
        fixture.write_bytes(ET.tostring(tree, encoding="utf-8", xml_declaration=True))
        sdf_check = validate_sdf(fixture)
        group = {"sdf_validation": sdf_check, "sdf_sha256": hashlib.sha256(fixture.read_bytes()).hexdigest(),
                 "status": "incomplete", "trials": []}
        payload["groups"][str(step)] = group
        save_json(summary, payload)
        trials = []
        for index in range(1, TRIALS_PER_STEP + 1):
            run_id = f"step-{step}-trial-{index}"
            run = group_dir / f"trial-{index}"
            run.mkdir()
            path = run / "trial.json"
            report = {"schema_version": 1, "run_id": run_id, "step_ns": step, "status": "incomplete",
                      "missing_evidence": [], "failures": []}
            if sdf_check["passed"]:
                save_json(path, report)
                result = subprocess.run(
                    ["timeout", "--kill-after=3s", "28s", sys.executable, "-B", __file__,
                     "--trial", str(run), "--world", str(fixture), "--step", str(step)], check=False)
                report = json.loads(path.read_text(encoding="utf-8"))
                if result.returncode not in (0, 1) or "wall_time_s" not in report:
                    report["status"] = "incomplete"
                    report["missing_evidence"].append(f"Trial worker exited with {result.returncode}")
            else:
                report["missing_evidence"].append("SDF validation failed")
            save_json(path, report)
            trials.append(report)
            group["trials"].append({"run_id": run_id, "status": report["status"],
                                    "path": str(path.relative_to(directory))})
            save_json(summary, payload)
        first = [trial.get("first_seen_ns") for trial in trials]
        rest = [trial.get("rest_mean_height_m") for trial in trials]
        first_span, rest_span = observed_span(first), observed_span(rest)
        statuses = {trial["status"] for trial in trials}
        if "failed" in statuses:
            status = "failed"
        elif "incomplete" in statuses or first_span is None or rest_span is None:
            status = "incomplete"
        else:
            status = "completed" if first_span <= step and rest_span <= REST_REPEAT_SPAN_M else "failed"
        group.update(status=status, first_seen_span_ns=first_span, rest_mean_span_m=rest_span,
                     median_first_seen_ns=median(first) if first_span is not None else None,
                     mean_rest_height_m=sum(rest) / len(rest) if rest_span is not None else None)
        save_json(summary, payload)
    statuses = {group["status"] for group in payload["groups"].values()}
    payload["status"] = ("failed" if "failed" in statuses else "incomplete" if "incomplete" in statuses else "completed")
    payload["wall_time_s"] = time.monotonic() - started
    save_json(summary, payload)
    print(f"Batch {payload['status']}: {summary}")
    return payload["status"] != "completed"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, default=ROOT / "results")
    parser.add_argument("--trial", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--world", type=Path, help=argparse.SUPPRESS)
    parser.add_argument("--step", type=int, choices=STEPS_NS, help=argparse.SUPPRESS)
    args = parser.parse_args()
    sys.exit(run_trial(args.trial, args.world, args.step) if args.trial else batch(args.results.resolve()))
