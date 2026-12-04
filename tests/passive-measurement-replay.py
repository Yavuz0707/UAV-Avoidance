#!/usr/bin/env python3
"""Verify passive measurement metrics without launching a simulator."""

import argparse
import json
from math import isclose
from pathlib import Path
import tempfile

from uav_avoidance.analysis.export import read_ndjson
from uav_avoidance.analysis.measurement_metrics import (
    ContactEvent, MeasurementReport, SamplingWindow, Tolerance,
    contact_metrics, error_metrics, stationary_metrics, timing_metrics,
)
from uav_avoidance.analysis.physics_validation import ORIGIN, REST_Z_M, expected_z
from uav_avoidance.state import (
    CartesianPosition, CoordinateFrame, ModelIdentity, PoseSample, SimulationTimestamp,
)

WORLD = "civilian_demo"


def require(condition, description):
    if not condition:
        raise ValueError(description)


def metric_values(report):
    return {row.name: row.value for row in report.measurements}


def synthetic():
    contacts = (
        ContactEvent("touch-1", "block", "ground", 0, 12_000_000, "measured"),
        ContactEvent("touch-2", "block", "ground", 20_000_000, None, "measured"),
        ContactEvent("touch-3", "block", "stop", 22_000_000, 27_000_000, "inferred"),
    )
    origin = CartesianPosition(0, 0, 0)
    model = ModelIdentity("synthetic", "fixture", 1, "block")
    frame = CoordinateFrame("fixture", "block")
    poses = (
        PoseSample(model, SimulationTimestamp(0), frame, origin),
        PoseSample(model, SimulationTimestamp(2_000_000), frame, CartesianPosition(0.003, 0.004, 0)),
    )
    report = MeasurementReport(
        "synthetic", "incomplete",
        (*contact_metrics(contacts),
         *stationary_metrics(poses, origin, "marker.displacement"),
         *timing_metrics([0, 2_000_000, None, 2_000_000, 4_000_000],
                         SamplingWindow(0, 4_000_000, 1_000_000), "sample.time"),
         *error_metrics([(1.25, 1.0), (0.5, 1.0), (None, 0.0)], "m", "reference.error")),
        (Tolerance("marker.displacement.max", "m", upper=0.004),
         Tolerance("sample.time.coverage", "1", lower=0.6),
         Tolerance("unknown.contact.duration", "ns", upper=0)), contacts,
    )
    values = metric_values(report)
    expected = {
        "contact.observed.events": 2, "contact.observed.duration_sum": 12_000_000,
        "contact.observed.unbounded_events": 1,
        "contact.inferred.events": 1, "contact.inferred.duration_sum": 5_000_000,
        "marker.displacement.max": 0.005, "sample.time.coverage": 0.6,
        "sample.time.missing_timestamps": 1, "sample.time.duplicate_observations": 1,
        "sample.time.timestamp_completeness": 0.8,
        "reference.error.missing_pairs": 1, "reference.error.mean": -0.125, "reference.error.mae": 0.375,
    }
    require(all(values[name] == expected_value for name, expected_value in expected.items()),
            "Synthetic values differ from their known references")
    require(report.checks() == {"marker.displacement.max": "failed", "sample.time.coverage": "passed",
                                "unknown.contact.duration": "unavailable"}, "Synthetic tolerance results changed")
    return report


def replay(directory, configuration, trial_name):
    trial = directory / trial_name
    original = json.loads((trial / "trial.json").read_text(encoding="utf-8"))
    run_id = original["run_id"]
    outcome = {"passed": "completed", "failed": "failed", "incomplete": "incomplete"}[original["status"]]
    records = read_ndjson(trial / "observations.ndjson") if original.get("exported_records") is not None else None
    if records is not None:
        require(len(records) == original["exported_records"], f"{trial_name} source record count changed")
        require(all(row.run_id == run_id and row.world_name == WORLD for row in records),
                f"{trial_name} has mixed run or world identity")

    def poses_for(name):
        if records is None:
            return None
        return [row.observation for row in records if isinstance(row.observation, PoseSample)
                and row.observation.model.name == name]

    cube, marker = poses_for("drop_cube"), poses_for("frame_marker")
    settings, acceptance = configuration["settings"], configuration["acceptance"]
    step = settings["timestep_ns"]
    schedule = SamplingWindow(step, step * settings["requested_iterations"], step)
    clock = None if records is None else [row.observation.nanoseconds for row in records
                                          if isinstance(row.observation, SimulationTimestamp)]
    pose_stamps = None if cube is None else [pose.timestamp.nanoseconds for pose in cube]
    metrics = [*contact_metrics(None),
               *timing_metrics(clock, schedule, "clock.time"),
               *timing_metrics(pose_stamps, schedule, "cube.time"),
               *stationary_metrics(marker, CartesianPosition(*ORIGIN), "marker.displacement")]
    limits = [Tolerance("marker.displacement.max", "m", upper=acceptance["marker_translation_m"]),
              Tolerance("cube.time.duplicate_observations", "count", upper=0)]

    for window, analytic in (("fall", expected_z), ("rest", lambda _: REST_Z_M)):
        start, end = settings[f"{window}_window_ns"]
        samples = None
        if cube is not None:
            in_window = [pose for pose in cube if start <= pose.timestamp.nanoseconds <= end]
            if outcome == "completed":
                require(len({pose.timestamp for pose in in_window}) == len(in_window),
                        f"{trial_name} completed source has ambiguous {window} timestamps")
            samples = [(pose.position.z if pose.position is not None else None,
                        analytic(pose.timestamp.nanoseconds)) for pose in in_window]
        prefix = f"cube.{window}.height_error"
        metrics.extend(error_metrics(samples, "m", prefix))
        limits.extend((Tolerance(f"{prefix}.max_abs", "m", upper=acceptance[f"{window}_max_m"]),
                       Tolerance(f"{prefix}.pairs", "count", lower=acceptance[f"min_{window}_samples"])))
        if window == "fall":
            limits.append(Tolerance(f"{prefix}.rmse", "m", upper=acceptance["fall_rmse_m"]))

    report = MeasurementReport(run_id, outcome, tuple(metrics), tuple(limits))
    values = metric_values(report)
    if outcome == "completed":
        require(all(check == "passed" for check in report.checks().values()),
                f"{trial_name} failed the replay tolerances")
        require(values["marker.displacement.max"] == original["marker"]["marker_translation_m"],
                f"{trial_name} marker displacement differs from Task 8.2")
        for window, keys in (("fall", ("rmse", "max_abs")), ("rest", ("max_abs",))):
            old = original["trajectory"][window]
            prefix = f"cube.{window}.height_error"
            require(values[f"{prefix}.pairs"] == old["samples"], f"{trial_name} sample count differs")
            require(all(isclose(values[f"{prefix}.{key}"], old[f"{key}_m"], rel_tol=0, abs_tol=1e-12)
                        for key in keys), f"{trial_name} numerical errors differ from Task 8.2")
        require(values["contact.observed.events"] is None, "Cube replay has no contact observations")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="Saved Task 8.2 batch directory")
    parser.add_argument("--results", type=Path, default=Path("results"))
    args = parser.parse_args()
    source = args.source
    config = json.loads((source / "summary.json").read_text(encoding="utf-8"))
    require(config["schema_version"] == 1 and config["world"] == WORLD, "Unexpected Task 8.2 input schema")
    trial_names = [f"trial-{index}" for index in range(1, config["planned_trials"] + 1)]
    reports = {"synthetic": synthetic()}
    for name in trial_names:
        reports[name] = replay(source, config, name)
    output = Path(tempfile.mkdtemp(prefix="task8-3-", dir=args.results))
    for name, report in reports.items():
        payload = report.to_json()
        require(MeasurementReport.from_json(payload) == report, f"{name} JSON round trip failed")
        (output / f"{name}.json").write_text(payload, encoding="utf-8")
        if name == "synthetic":
            print("PASS synthetic contact, displacement, timing, error, tolerance, and missing-data fixtures")
        else:
            values = metric_values(report)
            if report.source_outcome == "completed":
                print(f"PASS {name} replay: fall RMSE {values['cube.fall.height_error.rmse']:.9f} m; "
                      f"rest max error {values['cube.rest.height_error.max_abs']:.9f} m; "
                      f"pose coverage {values['cube.time.coverage']:.3%}; contact unavailable")
            else:
                print(f"RETAINED {name} source outcome: {report.source_outcome}")
    print(f"Versioned JSON reports: {output}")


if __name__ == "__main__":
    main()
