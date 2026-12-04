import math
import unittest

from uav_avoidance.analysis import physics_validation as validation
from uav_avoidance.state import QuaternionOrientation


class PhysicsValidationTests(unittest.TestCase):
    def test_audit_preserves_duplicates_order_and_gaps(self):
        report = validation.timestamp_audit([0, 4, 4, 2, 9], 2)
        self.assertEqual(report["duplicate_observations"], 1)
        self.assertEqual(report["backward_transitions"], 1)
        self.assertEqual(report["off_step_grid"], 1)
        self.assertEqual(report["unobserved_step_slots"], 1)
        self.assertIsNone(validation.timestamp_audit([], 2)["max_gap_ns"])

    def test_alignment_does_not_guess_or_reuse_duplicate_stamps(self):
        report = validation.alignment_audit([1, 1, 2, 3], [1, 2, 4], [2, 3, 3])
        self.assertEqual(report["pose_all_three_exact"], 1)
        self.assertEqual(report["pose_frames_without_unique_statistics"], 3)
        self.assertEqual(report["pose_frames_without_unique_clock"], 3)

    def test_rotated_probe_axes_and_quaternion_sign(self):
        origin = validation.ORIGIN
        probes = {name: tuple(a + b for a, b in zip(origin, offset, strict=True))
                  for name, offset in validation.WORLD_PROBES.items()}
        for sign in (-1, 1):
            orientation = QuaternionOrientation(*(sign * value for value in validation.MARKER_Q_XYZW))
            errors = validation.marker_errors(origin, orientation, probes)
            for error in errors:
                self.assertAlmostEqual(error, 0)
        wrong = QuaternionOrientation(0, 0, 0, 1)
        self.assertAlmostEqual(validation.marker_errors(origin, wrong, probes)[1],
                               2 * math.acos(validation.MARKER_Q.w))
        self.assertGreater(validation.marker_errors(origin, wrong, probes)[2], 0.5)
        x, y, z, w = validation.MARKER_Q_XYZW
        permuted = QuaternionOrientation(w, x, y, z)
        self.assertGreater(validation.marker_errors(origin, permuted, probes)[1], 1)

    def test_analytic_fall_and_rest(self):
        heights = {150_000_000: validation.expected_z(150_000_000),
                   350_000_000: validation.expected_z(350_000_000),
                   1_100_000_000: 0.3005, 1_900_000_000: 0.2995}
        report = validation.trajectory_metrics(heights)
        self.assertEqual(report["fall"]["max_abs_m"], 0)
        self.assertAlmostEqual(report["fall"]["fitted_gravity_m_s2"], 9.81)
        self.assertAlmostEqual(report["rest"]["mean_height_m"], 0.3)
        self.assertAlmostEqual(report["rest"]["span_m"], 0.001)
        self.assertNotIn("rmse_m", validation.trajectory_metrics({})["fall"])

    def test_references_refuse_extrapolation_and_large_gaps(self):
        refs = validation.reference_heights({180_000_000: 1.04, 220_000_000: 1.0,
                                             1_110_000_000: 0.3, 1_290_000_000: 0.3})
        self.assertEqual(refs, {"200000000": 1.02})
        results = validation.repeatability([refs, {"200000000": 1.023}, {}])
        self.assertEqual(results["200000000"]["trials"], 2)
        self.assertAlmostEqual(results["200000000"]["span_m"], 0.003)
        self.assertIsNone(results["1200000000"]["span_m"])


    def test_direct_repeatability_uses_only_shared_timestamps(self):
        report = validation.exact_repeatability([
            {200_000_000: 1.0, 300_000_000: 0.8},
            {200_000_000: 1.001, 1_500_000_000: 0.3},
            {200_000_000: 1.002, 300_000_000: 0.9},
        ])
        self.assertEqual(report["fall"]["shared_timestamps"], 1)
        self.assertAlmostEqual(report["fall"]["max_span_m"], 0.002)
        self.assertIsNone(report["rest"]["max_span_m"])
