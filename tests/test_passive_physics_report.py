import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from uav_avoidance.analysis.measurement_metrics import ContactEvent, Measurement, MeasurementReport, Tolerance
from uav_avoidance.analysis.passive_physics_report import build_report


class PassivePhysicsReportTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.physics, self.replay, self.contact = (root / name for name in ("physics", "metrics", "contact"))
        self.write(self.physics / "summary.json", {"schema_version": 1, "status": "passed",
                                                 "planned_trials": 1, "acceptance": {"fall_rmse_m": 0.002}})
        self.write(self.physics / "trial-1/trial.json",
                   {"run_id": "trial-1", "status": "passed", "marker": {"marker_angle_rad": 0.0}})
        self.write(self.contact / "summary.json", {
            "schema_version": 1, "status": "completed", "configuration": {"trials_per_step": 1, "steps_ns": [500]},
            "groups": {"500": {"status": "completed", "trials": [
                {"run_id": "contact-1", "path": "step-500/trial-1/trial.json"}]}},
        })
        self.write(self.contact / "step-500/trial-1/trial.json",
                   {"schema_version": 1, "run_id": "contact-1", "step_ns": 500, "status": "completed",
                    "messages_received": {"cube": 12, "control": 0}, "first_seen_ns": 2**53 + 1})

    @staticmethod
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")

    def test_consolidates_units_limits_sources_and_contact_semantics(self):
        self.replay.mkdir()
        (self.replay / "trial-1.json").write_text(MeasurementReport(
            "trial-1", "completed", (Measurement("cube.fall.height_error.rmse", "m", 0.001, "inferred"),),
            (Tolerance("cube.fall.height_error.rmse", "m", upper=0.002),),
        ).to_json(), encoding="utf-8")
        path = self.contact / "step-500/trial-1/measurements.json"
        path.write_text(MeasurementReport(
            "contact-1", "completed", (Measurement("cube.rest.max_abs", "m", 0.001, "inferred"),),
            contacts=(ContactEvent("observed", "cube", "plane", None, None, "measured"),),
        ).to_json(), encoding="utf-8")
        report = build_report(self.physics, self.replay, self.contact)
        self.assertEqual(report["schema_version"], 1)
        physics = report["physics_validation"]
        self.assertEqual(physics["summary"]["marker_angle_rad"]["min"], 0)
        self.assertEqual(physics["summary"]["cube.fall.height_error.rmse"]["unit"], "m")
        self.assertEqual(physics["summary"]["cube.fall.height_error.rmse"]["max"], 0.001)
        self.assertEqual(physics["acceptance"], {"fall_rmse_m": 0.002})
        group = report["contact_validation"]["groups_by_timestep_ns"]["500"]
        self.assertEqual(group["positive_contact_snapshots_total"], 12)
        event = group["trial_results"][0]
        self.assertIsNone(event["independent_contact_event_count"])
        self.assertIsNone(event["measurement_summary"]["contact_records"][0]["start_ns"])
        self.assertEqual(event["first_seen_ns"], 2**53 + 1)
        self.assertEqual(report["source_files"]["task8.4/step-500/trial-1/measurements.json"]["sha256"],
                         hashlib.sha256(path.read_bytes()).hexdigest())
        self.assertEqual(report, build_report(self.physics, self.replay, self.contact))

    def test_retains_missing_and_incomplete_trials(self):
        self.write(self.contact / "step-500/trial-1/trial.json",
                   {"run_id": "contact-1", "step_ns": 500, "status": "incomplete",
                    "messages_received": {"control": 0}, "missing_evidence": ["no cube data"]})
        self.replay.mkdir()
        (self.replay / "trial-1.json").write_text(MeasurementReport(
            "trial-1", "incomplete", (Measurement("clock.time.coverage", "1", None, "unavailable"),),
        ).to_json(), encoding="utf-8")
        report = build_report(self.physics, self.replay, self.contact)
        self.assertIsNone(report["synthetic_metric_validation"])
        self.assertIsNone(report["source_files"]["task8.3/synthetic.json"]["sha256"])
        coverage = report["physics_validation"]["summary"]["clock.time.coverage"]
        self.assertEqual(coverage, {"unit": "1", "trials_with_value": 0, "trials_expected": 1,
                                    "min": None, "max": None})
        group = report["contact_validation"]["groups_by_timestep_ns"]["500"]
        self.assertIsNone(group["positive_contact_snapshots_total"])
        self.assertEqual(group["trial_results"][0]["status"], "incomplete")
        self.assertEqual(group["trial_results"][0]["missing_evidence"], ["no cube data"])

    def test_rejects_mixed_run_identity(self):
        self.replay.mkdir()
        (self.replay / "trial-1.json").write_text(
            MeasurementReport("different-run", "completed", ()).to_json(), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "Expected measurement run"):
            build_report(self.physics, self.replay, self.contact)
