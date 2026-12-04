"""Consolidate saved passive physics results without running a simulator."""

import argparse
import hashlib
import json
from dataclasses import asdict
from functools import partial
from pathlib import Path, PurePosixPath

from .measurement_metrics import MeasurementReport, SCHEMA_VERSION as MEASUREMENT_VERSION

SCHEMA_VERSION = 1
REPLAY_METRICS = {
    "marker.displacement.max": "m",
    "clock.time.coverage": "1",
    "cube.time.coverage": "1",
    "cube.time.timestamp_completeness": "1",
    "cube.time.duplicate_observations": "count",
    "cube.fall.height_error.rmse": "m",
    "cube.fall.height_error.max_abs": "m",
    "cube.rest.height_error.max_abs": "m",
    "contact.observed.events": "count",
}
CONTACT_METRICS = (
    "cube.first_seen", "cube.last_seen", "cube.first_seen_abs_error", "cube.rest.max_abs",
    "control.max", "control.received_contact_messages", "clock.coverage", "contact.observed.duration_sum",
)


def _pick(source, *keys):
    return {key: source.get(key) for key in keys}


def _load(manifest, role, root, relative, *, required=False, measurements=False):
    relative = PurePosixPath(relative)
    if relative.is_absolute() or ".." in relative.parts or not relative.parts:
        raise ValueError(f"Expected a batch-relative artifact path: {relative}")
    path = root.joinpath(*relative.parts)
    if not path.resolve().is_relative_to(root.resolve()):
        raise ValueError(f"Artifact resolves outside its batch: {relative}")
    identity = f"{role}/{relative}"
    try:
        payload = path.read_bytes()
    except FileNotFoundError:
        if required:
            raise
        manifest[identity] = {"path": f"{root.name}/{relative}", "sha256": None}
        return None
    manifest[identity] = {"path": f"{root.name}/{relative}",
                          "sha256": hashlib.sha256(payload).hexdigest()}
    if measurements:
        return MeasurementReport.from_json(payload)
    data = json.loads(payload)
    if not isinstance(data, dict):
        raise ValueError(f"Expected an object in {path}")
    if required or "schema_version" in data:
        version = data.get("schema_version")
        if type(version) is not int or version != 1:
            raise ValueError(f"Unsupported source schema in {path}")
    return data


def _measurement_view(report, names, run_id):
    if report is None:
        return None
    if report.run_id != run_id:
        raise ValueError(f"Expected measurement run {run_id}, found {report.run_id}")
    available = {record.name: record for record in report.measurements}
    return {
        "measurement_schema_version": MEASUREMENT_VERSION,
        "source_outcome": report.source_outcome,
        "metrics": {name: asdict(available[name]) if name in available else None for name in names},
        "tolerances": [asdict(rule) for rule in report.tolerances],
        "checks": report.checks(),
        "contact_records": (None if report.contacts is None else
                            [asdict(event) for event in report.contacts]),
    }


def _metric(view, name, unit):
    row = (view or {}).get("metrics", {}).get(name)
    if row is None:
        return None
    if row["unit"] != unit:
        raise ValueError(f"Unexpected unit for {name}: {row['unit']}")
    return row["value"]


def _range(values, unit):
    recorded = [value for value in values if value is not None]
    return {"unit": unit, "trials_with_value": len(recorded), "trials_expected": len(values),
            "min": min(recorded, default=None), "max": max(recorded, default=None)}


def _physics(read, replay):
    batch = read("summary.json", required=True)
    runs = []
    for number in range(1, batch["planned_trials"] + 1):
        run_id = f"trial-{number}"
        source = read(f"{run_id}/trial.json")
        if source is not None and source["run_id"] != run_id:
            raise ValueError(f"Physics run identity mismatch for {run_id}")
        metrics = _measurement_view(replay(f"{run_id}.json", measurements=True), REPLAY_METRICS, run_id)
        runs.append({
            "run_id": run_id, "status": (source or {}).get("status", "missing"),
            **_pick(source or {}, "marker", "timestamps", "exact_alignment", "trajectory",
                    "missing_fixture_positions", "iteration_metadata", "issues"),
            "measurement_replay": metrics,
        })
    summary = {
        key: _range([(run["marker"] or {}).get(key) for run in runs], unit)
        for key, unit in (("marker_translation_m", "m"), ("marker_angle_rad", "rad"), ("marker_axis_m", "m"))
    }
    for window, metric, unit in (
        ("fall", "fitted_gravity_m_s2", "m/s^2"), ("rest", "mean_height_m", "m"),
    ):
        summary[metric] = _range([(run["trajectory"] or {}).get(window, {}).get(metric)
                                  for run in runs], unit)
    for name, unit in REPLAY_METRICS.items():
        summary[name] = _range([_metric(run["measurement_replay"], name, unit) for run in runs], unit)
    return {
        **_pick(batch, "status", "world", "planned_trials", "settings", "acceptance", "packages",
                "source_sdf_sha256", "measurement_sdf_sha256", "limitations",
                "repeatability", "exact_repeatability", "repeatability_passed"),
        "summary": summary, "trial_results": runs,
    }


def _contact(read):
    batch = read("summary.json", required=True)
    groups = {}
    planned = batch["configuration"]["trials_per_step"]
    for step in sorted(batch["configuration"]["steps_ns"]):
        group = batch["groups"].get(str(step), {})
        runs = []
        for slot in group.get("trials", []):
            path = PurePosixPath(slot["path"])
            source = read(path)
            if source is not None and (source["run_id"], source["step_ns"]) != (slot["run_id"], step):
                raise ValueError(f"Contact run or timestep identity mismatch for {path}")
            report = read(path.with_name("measurements.json"), measurements=True)
            metrics = _measurement_view(report, CONTACT_METRICS, slot["run_id"])
            runs.append({
                "run_id": slot["run_id"], "status": (source or {}).get("status", "missing"),
                **_pick(source or {}, "first_seen_ns", "last_seen_ns", "signed_first_seen_error_ns",
                        "contact_cadence", "median_positive_spacing_ns", "rest_mean_height_m", "control_event_count",
                        "tolerance_checks", "missing_evidence", "failures"),
                "positive_contact_snapshots": ((source or {}).get("messages_received") or {}).get("cube"),
                "expected_pair_samples": ((source or {}).get("contact_trace") or {}).get("expected_pair_samples"),
                "independent_contact_event_count": None,
                "measurement_summary": metrics,
            })
        snapshots = [run["positive_contact_snapshots"] for run in runs]
        groups[str(step)] = {
            "timestep_ns": step, "declared_trials": planned, "trials_with_reports": sum(
                run["status"] != "missing" for run in runs),
            "status": group.get("status", "missing"),
            **_pick(group, "sdf_sha256", "sdf_validation", "first_seen_span_ns", "rest_mean_span_m",
                    "median_first_seen_ns", "mean_rest_height_m"),
            "positive_contact_snapshots_total": (sum(snapshots) if len(snapshots) == planned
                                                  and None not in snapshots else None),
            "rest_height_max_abs_error_m": _range([_metric(run["measurement_summary"], "cube.rest.max_abs", "m")
                                                  for run in runs] + [None] * max(0, planned - len(runs)), "m"),
            "trial_results": runs,
        }
    return {
        **_pick(batch, "status", "world", "fixture", "fixture_sha256", "configuration",
                "acceptance", "repeatability_limits", "packages"),
        "groups_by_timestep_ns": groups,
    }


def build_report(physics_dir: Path, measurement_dir: Path, contact_dir: Path) -> dict:
    sources = {}
    read_physics = partial(_load, sources, "task8.2", physics_dir)
    read_measurement = partial(_load, sources, "task8.3", measurement_dir)
    read_contact = partial(_load, sources, "task8.4", contact_dir)
    physics = _physics(read_physics, read_measurement)
    synthetic = read_measurement("synthetic.json", measurements=True)
    return {
        "schema_version": SCHEMA_VERSION,
        "source_files": sources,
        "physics_validation": physics,
        "synthetic_metric_validation": _measurement_view(
            synthetic, [row.name for row in synthetic.measurements] if synthetic else (), "synthetic"),
        "contact_validation": _contact(read_contact),
        "scientific_limits": [
            "This report reuses saved summaries. Replay observations from Task 8.3 are derived from "
            "Task 8.2 trials and do not add independent trials.",
            "Coverage is relative to the declared sampling grid and does not establish transport loss.",
            "Positive contact snapshots establish pair observations. Independent event count, exact onset, "
            "separation, and duration are unavailable.",
            "The three timestep settings characterize only this passive fixture and observation window. "
            "They establish neither universal optimality nor numerical convergence.",
        ],
        "remaining_research_gaps": [
            "Independent bench measurements with uncertainty for contact timing and mechanical response.",
            "Contact instrumentation that observes both transitions and quantifies measurement uncertainty.",
            "Cross-host replication and a broader, predeclared numerical convergence study.",
            "A traceable claim-to-evidence table covering validation scope and unsupported safety claims.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--physics", type=Path, required=True)
    parser.add_argument("--measurements", type=Path, required=True)
    parser.add_argument("--contact", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(build_report(args.physics, args.measurements, args.contact),
                     allow_nan=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
