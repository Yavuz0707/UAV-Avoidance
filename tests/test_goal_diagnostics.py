import unittest

from uav_avoidance.functional_detectors import EpisodeTracker, Tick
from uav_avoidance.functional_scenarios import Layout
from uav_avoidance.goal_diagnostics import GoalDiagnostics, segment_metrics

Q = (0.0, 0.0, 0.0, 1.0)


def tick(iteration, x, z=0.45):
    return Tick(0, iteration, iteration * 4_000_000, (x, 0.0, z), Q)


class GoalGeometryTests(unittest.TestCase):
    def test_pass_through_detects_unsampled_dwell(self):
        closest, share = segment_metrics((-1, 0, 0), (1, 0, 0), (0, 0, 0), .3)
        self.assertEqual(closest, 0)
        self.assertAlmostEqual(share, .3)

    def test_stationary_inside_and_outside_are_distinct(self):
        self.assertEqual(segment_metrics((0, 0, 0), (0, 0, 0), (0, 0, 0), .3), (0, 1))
        self.assertEqual(segment_metrics((1, 0, 0), (1, 0, 0), (0, 0, 0), .3), (1, 0))

    def test_dwell_and_minimum_stop_at_first_goal_entry(self):
        layout = Layout("probe", "probe", 0, (-1, 0, .45), (0, 0, .45))
        ordinary = EpisodeTracker(layout, tick(0, -1))
        measured = EpisodeTracker(layout, tick(0, -1), goal_band=2)
        self.assertIsNone(ordinary.goal_diagnostics)
        batch = [tick(1, 0), tick(2, .5)]
        ordinary.consume(batch, wall_s=.01)
        measured.consume(batch, wall_s=.01)
        self.assertEqual(ordinary.outcome(), measured.outcome())
        result = measured.goal_diagnostics.snapshot()
        self.assertEqual(result["elapsed_sim_ns"], 2_800_000)
        self.assertAlmostEqual(result["minimum_goal_distance_m"], .3)
        self.assertAlmostEqual(result["near_goal_s"], .0012)
        self.assertAlmostEqual(result["inside_goal_s"], 0)

    def test_initial_zero_duration_remains_unavailable_fraction(self):
        record = GoalDiagnostics((0, 0, 0), .3, .6, (0, 0, 0), 5)
        initial = record.snapshot()
        self.assertIsNone(initial["near_goal_fraction"])
        self.assertEqual(initial["inside_goal_s"], 0)
        record.consume((0, 0, 0), 1_000_000_005)
        self.assertEqual(record.snapshot()["inside_goal_fraction"], 1)

    def test_band_dwell_and_altitude_extrema_from_multiple_segments(self):
        record = GoalDiagnostics((0, 0, .45), .3, .6, (-1, 0, .45), 0)
        record.consume((-.5, 0, .45), 1_000_000_000)
        record.consume((-.5, 0, .55), 2_000_000_000)
        result = record.snapshot()
        self.assertAlmostEqual(result["near_goal_s"], 1.2)
        self.assertEqual(result["inside_goal_s"], 0)
        self.assertEqual(result["minimum_altitude_m"], .45)
        self.assertEqual(result["maximum_altitude_m"], .55)
