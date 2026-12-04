import json
import math
import unittest
from dataclasses import FrozenInstanceError

from uav_avoidance.analysis import measurement_metrics as metrics
from uav_avoidance.errors import InvalidRecordError
from uav_avoidance.state import (
    CartesianPosition, CoordinateFrame, ModelIdentity, PoseSample,
    QuaternionOrientation, SimulationTimestamp,
)


def values(rows):
    return {row.name: row.value for row in rows}


class MeasurementMetricTests(unittest.TestCase):
    def test_number_provenance_and_units_are_validated(self):
        point = metrics.Measurement("volume.zero", "1", 0, "measured")
        self.assertEqual(point.value, 0)
        with self.assertRaises(FrozenInstanceError):
            point.value = 2
        for unit, value, provenance in (("kg", 1, "measured"), ("m", math.inf, "measured"),
                                        ("m", True, "measured"), ("ns", 0.5, "inferred"),
                                        ("count", -1, "measured"), ("m", 0, "unavailable"),
                                        ("m", None, "measured")):
            with self.subTest(unit=unit, value=value, provenance=provenance):
                with self.assertRaises(InvalidRecordError):
                    metrics.Measurement("metric", unit, value, provenance)

    def test_contact_counts_and_durations_separate_sources(self):
        contacts = [
            metrics.ContactEvent("a", "cube", "floor", 0, 3, "measured"),
            metrics.ContactEvent("b", "cube", "wall", 2, 4, "measured"),
            metrics.ContactEvent("c", "cube", "floor", None, 10, "measured"),
            metrics.ContactEvent("d", "cube", "floor", 4, 4, "inferred"),
        ]
        result = values(metrics.contact_metrics(contacts))
        self.assertEqual(result["contact.observed.events"], 3)
        self.assertEqual(result["contact.observed.bounded_events"], 2)
        self.assertEqual(result["contact.observed.unbounded_events"], 1)
        self.assertEqual(result["contact.observed.duration_sum"], 5)
        self.assertEqual(result["contact.observed.duration_max"], 3)
        self.assertEqual(result["contact.inferred.duration_sum"], 0)
        self.assertEqual(result["contact.inferred.events"], 1)

    def test_empty_unavailable_and_unbounded_contacts(self):
        count, duration = "contact.observed.events", "contact.observed.duration_sum"
        self.assertEqual(values(metrics.contact_metrics([]))[count], 0)
        self.assertIsNone(values(metrics.contact_metrics(None))[count])
        unknown = metrics.ContactEvent("id", "box", "floor", None, None, "measured")
        report = values(metrics.contact_metrics([unknown]))
        self.assertEqual(report[count], 1)
        self.assertIsNone(report[duration])

    def test_invalid_contact_records(self):
        for a, b, start, end in (("a", "a", 0, 1), ("a", "b", 2, 1), ("a", "b", True, None)):
            with self.subTest(start=start, end=end):
                with self.assertRaises(InvalidRecordError):
                    metrics.ContactEvent("same", a, b, start, end, "inferred")
        row = metrics.ContactEvent("id", "a", "b", 0, 0, "measured")
        with self.assertRaises(InvalidRecordError):
            metrics.contact_metrics([row, row])

    def test_timing_counts_window_edges_duplicates_and_off_grid(self):
        report = values(metrics.timing_metrics(
            [10, 14, 14, None, 13, 22], metrics.SamplingWindow(10, 20, 2), "pose"))
        self.assertEqual(report, {
            "pose.expected_slots": 6, "pose.observations": 6, "pose.missing_timestamps": 1,
            "pose.timestamp_completeness": 5 / 6, "pose.duplicate_observations": 1,
            "pose.backward_transitions": 1,
            "pose.off_grid_observations": 1, "pose.outside_window": 1, "pose.observed_slots": 2,
            "pose.missing_slots": 4, "pose.coverage": 2 / 6, "pose.max_observed_gap": 8,
        })

    def test_unavailable_timing_differs_from_empty_and_rejects_invalid_input(self):
        grid = metrics.SamplingWindow(1, 7, 2)
        self.assertEqual(values(metrics.timing_metrics([], grid, "p"))["p.coverage"], 0)
        unknown = values(metrics.timing_metrics(None, grid, "p"))
        self.assertIsNone(unknown["p.coverage"])
        self.assertIsNone(unknown["p.timestamp_completeness"])
        self.assertIsNone(values(metrics.timing_metrics([], grid, "p"))["p.timestamp_completeness"])
        self.assertEqual(unknown["p.expected_slots"], 4)
        with self.assertRaises(InvalidRecordError):
            metrics.SamplingWindow(0, 5, 2)
        with self.assertRaises(InvalidRecordError):
            metrics.timing_metrics([False], grid, "p")

    def test_stationary_displacement_preserves_missing_positions(self):
        model = ModelIdentity("run", "world", 1, "marker")
        frame = CoordinateFrame("world", "marker")
        origin = CartesianPosition(1, 1, 1)
        rows = [
            PoseSample(model, SimulationTimestamp(0), frame, origin),
            PoseSample(model, SimulationTimestamp(1), frame, CartesianPosition(4, 5, 1)),
            PoseSample(model, SimulationTimestamp(2), frame,
                       orientation=QuaternionOrientation(0, 0, 0, 1)),
        ]
        result = values(metrics.stationary_metrics(rows, origin, "d"))
        self.assertEqual(result["d.positions"], 2)
        self.assertEqual(result["d.missing_positions"], 1)
        self.assertEqual(result["d.mean"], 2.5)
        self.assertEqual(result["d.population_sd"], 2.5)
        self.assertEqual(result["d.max"], 5)
        different = PoseSample(model, SimulationTimestamp(2), CoordinateFrame("other", "marker"), origin)
        with self.assertRaises(InvalidRecordError):
            metrics.stationary_metrics([rows[0], different], origin, "d")

    def test_reference_error_preserves_sign_and_partial_data(self):
        result = values(metrics.error_metrics([(2, 1), (0, 2), (None, 0), (0, None)], "m", "e"))
        self.assertEqual(result["e.mean"], -0.5)
        self.assertEqual(result["e.mae"], 1.5)
        self.assertEqual(result["e.population_sd"], 1.5)
        self.assertAlmostEqual(result["e.rmse"], math.sqrt(2.5))
        self.assertEqual(result["e.max_abs"], 2)
        self.assertEqual(result["e.missing_pairs"], 2)
        self.assertEqual(result["e.pairs"], 2)
        self.assertIsNone(values(metrics.error_metrics([], "rad", "e"))["e.rmse"])
        self.assertIsNone(values(metrics.error_metrics(None, "rad", "e"))["e.pairs"])
        with self.assertRaises(InvalidRecordError):
            metrics.error_metrics([(math.nan, None)], "m", "e")
        with self.assertRaises(InvalidRecordError):
            metrics.error_metrics([(0,)], "m", "e")

    def test_tolerance_checks_keep_source_outcome_and_inclusive_bounds(self):
        report = metrics.MeasurementReport(
            "run", "failed", [
                metrics.Measurement("a", "m", 0, "measured"),
                metrics.Measurement("b", "m", None, "unavailable"),
            ],
            [metrics.Tolerance("a", "m", 0, 0), metrics.Tolerance("b", "m", upper=1),
             metrics.Tolerance("c", "m", lower=0)],
        )
        self.assertIsInstance(report.measurements, tuple)
        self.assertEqual(report.source_outcome, "failed")
        self.assertEqual(report.checks(), {"a": "passed", "b": "unavailable", "c": "unavailable"})
        self.assertEqual(metrics.Tolerance("a", "m", lower=1).evaluate(report.measurements[0]), "failed")
        with self.assertRaises(InvalidRecordError):
            metrics.MeasurementReport("run", "completed", report.measurements, [metrics.Tolerance("a", "ns", 0)])
        with self.assertRaises(InvalidRecordError):
            metrics.Tolerance("a", "m", 2, 1)

    def test_serialization_preserves_zero_missing_and_large_integer_times(self):
        n = 2**53 + 1
        event = metrics.ContactEvent("c", "block", "floor", n, None, "measured")
        report = metrics.MeasurementReport(
            "run", "incomplete",
            (metrics.Measurement("time", "ns", n, "measured"),
             metrics.Measurement("zero", "count", 0, "measured"),
             metrics.Measurement("known", "ns", None, "unavailable")),
            (metrics.Tolerance("time", "ns", lower=n),), (event,),
        )
        self.assertEqual(metrics.MeasurementReport.from_json(report.to_json()), report)
        data = json.loads(report.to_json())
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(data["contacts"][0]["start_ns"], n)
        self.assertIsNone(data["contacts"][0]["end_ns"])
        self.assertIsNone(data["measurements"][-1]["value"])
        self.assertIsNone(metrics.MeasurementReport.from_json(
            metrics.MeasurementReport("run", "incomplete", ()).to_json()).contacts)

    def test_reject_unknown_schema_and_tampered_checks(self):
        report = metrics.MeasurementReport("id", "completed",
                                           (metrics.Measurement("d", "m", 3.0, "measured"),),
                                           (metrics.Tolerance("d", "m", upper=2),))
        for patch in ({"schema_version": 2}, {"schema_version": True}, {"checks": {"d": "passed"}},
                      {"measurements": {}}, {"contacts": False}):
            with self.subTest(patch=patch), self.assertRaises(InvalidRecordError):
                metrics.MeasurementReport.from_json(json.dumps(json.loads(report.to_json()) | patch))
