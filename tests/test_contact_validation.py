import unittest

from uav_avoidance.analysis.contact_validation import (
    ContactObservation, ideal_drop_time_ns, observed_span, positive_contact_trace,
)
from uav_avoidance.errors import InvalidRecordError


class ContactValidationTests(unittest.TestCase):
    def test_pair_order_does_not_change_identity(self):
        trace = positive_contact_trace(
            [ContactObservation("cube", "plane", 10), ContactObservation("plane", "cube", 30),
             ContactObservation("cube", "plane", 10)],
            "plane", "cube",
        )
        self.assertEqual(trace.expected_pair_samples, 3)
        self.assertEqual(trace.timestamps_ns, (10, 30, 10))
        self.assertEqual(trace.first_seen_ns, 10)
        self.assertEqual(trace.last_seen_ns, 30)
        self.assertIsNotNone(trace.occurrence)
        self.assertIsNone(trace.occurrence.start_ns)
        self.assertIsNone(trace.occurrence.end_ns)
        self.assertIsNone(trace.occurrence.duration_ns)

    def test_silence_never_fabricates_an_event(self):
        trace = positive_contact_trace([], "cube", "plane")
        self.assertEqual(trace.expected_pair_samples, 0)
        self.assertIsNone(trace.occurrence)
        self.assertIsNone(trace.first_seen_ns)
        self.assertIsNone(trace.last_seen_ns)

    def test_missing_stamp_and_unresolved_or_wrong_pairs_remain_explicit(self):
        trace = positive_contact_trace(
            [ContactObservation("cube", "plane", None), ContactObservation(None, "plane", 20),
             ContactObservation("cube", "cube", 25), ContactObservation("cube", "wall", 30)],
            "cube", "plane",
        )
        self.assertEqual(trace.expected_pair_samples, 1)
        self.assertEqual(trace.other_pair_samples, 1)
        self.assertEqual(trace.missing_pair_samples, 2)
        self.assertEqual(trace.missing_timestamp_samples, 1)
        self.assertIsNotNone(trace.occurrence)
        self.assertIsNone(trace.first_seen_ns)

    def test_zero_and_invalid_timestamps(self):
        trace = positive_contact_trace([ContactObservation("cube", "plane", 0)], "cube", "plane")
        self.assertEqual(trace.first_seen_ns, 0)
        for value in (False, -1, 0.5):
            with self.subTest(value=value), self.assertRaises(InvalidRecordError):
                ContactObservation("cube", "plane", value)
        with self.assertRaises(InvalidRecordError):
            positive_contact_trace([object()], "cube", "plane")
        with self.assertRaises(InvalidRecordError):
            positive_contact_trace([], "cube", "cube")

    def test_analytic_drop_and_invalid_clearance(self):
        self.assertEqual(ideal_drop_time_ns(1.2, 0.3, 9.81), 428_352_937)
        self.assertEqual(ideal_drop_time_ns(5, 0, 10), 1_000_000_000)
        for data in ((0.3, 1.2, 9.81), (1.2, 0.3, 0), (1.2, 0.3, float("nan"))):
            with self.subTest(data=data), self.assertRaises(InvalidRecordError):
                ideal_drop_time_ns(*data)

    def test_repeatability_requires_every_trial(self):
        self.assertEqual(observed_span([427_000_000, 428_000_000, 427_000_000]), 1_000_000)
        self.assertEqual(observed_span([0.3, 0.3, 0.3]), 0)
        self.assertIsNone(observed_span([427_000_000, None, 428_000_000]))
        self.assertIsNone(observed_span([0]))
