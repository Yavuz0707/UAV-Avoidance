from pathlib import Path
import runpy
import tempfile
import unittest
from xml.etree import ElementTree as ET

PROFILE = runpy.run_path(str(Path(__file__).with_name("x3-throughput-profile.py")))
WORLD = """<sdf version="1.6"><world name="multicopter">
  <physics><max_step_size>0.004</max_step_size><real_time_factor>1.0</real_time_factor></physics>
  <plugin filename="gz-sim-sensors-system" name="Sensors"/>
  <plugin filename="gz-sim-user-commands-system" name="UserCommands"/>
  <plugin filename="gz-sim-scene-broadcaster-system" name="SceneBroadcaster"/>
  <include>
    <uri>local/model.sdf</uri>
    <plugin filename="gz-sim-multicopter-control-system" name="MulticopterVelocityControl">
      <velocityGain>2.7 2.7 2.7</velocityGain>
    </plugin>
    <plugin filename="gz-sim-odometry-publisher-system" name="OdometryPublisher"/>
  </include>
</world></sdf>"""


class ThroughputProfileTests(unittest.TestCase):
    def edited_world(self, variant, step_ns=4_000_000):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        file = Path(directory) / "world.sdf"
        file.write_text(WORLD, encoding="utf-8")
        PROFILE["edit_copy"](file, variant, step_ns)
        return ET.parse(file).find("world")

    def test_lean_removes_only_unused_systems(self):
        world = self.edited_world("lean")
        self.assertEqual([p.get("name") for p in world.findall(".//plugin")],
                         ["SceneBroadcaster", "MulticopterVelocityControl"])
        self.assertEqual(world.findtext(".//velocityGain"), "2.7 2.7 2.7")
        self.assertEqual(float(world.findtext("physics/real_time_factor")), 1)
        self.assertEqual(float(world.findtext("physics/max_step_size")), 0.004)

    def test_uncapped_keeps_all_plugins_and_controller_settings(self):
        world = self.edited_world("uncapped")
        self.assertEqual(len(world.findall(".//plugin")), 5)
        self.assertEqual(world.findtext(".//velocityGain"), "2.7 2.7 2.7")
        self.assertEqual(float(world.findtext("physics/real_time_factor")), 0)
        self.assertEqual(float(world.findtext("physics/max_step_size")), 0.004)

    def test_experimental_step_sizes_are_applied_to_copies(self):
        for step_ms in (8, 12):
            with self.subTest(step_ms=step_ms):
                world = self.edited_world("stock", step_ms * 1_000_000)
                self.assertEqual(float(world.findtext("physics/max_step_size")), step_ms / 1000)
                self.assertEqual(float(world.findtext("physics/real_time_factor")), 1)

    def test_distribution_uses_nearest_rank_percentile(self):
        self.assertEqual(PROFILE["summarize"](range(1, 21)), {"mean": 10.5, "median": 10.5, "p95": 19})
        with self.assertRaises(ValueError):
            PROFILE["summarize"]([])

    def test_reference_comparison_detects_nonzero_deviation(self):
        first = [{"time_ns": 0, "position_m": (0, 0, 0)}, {"time_ns": 1, "position_m": (1, 0, 0)}]
        second = [first[0], {"time_ns": 1, "position_m": (1, 3, 4)}]
        self.assertTrue(PROFILE["compare_positions"](first, first)["exact"])
        self.assertEqual(PROFILE["compare_positions"](first, second),
                         {"samples": 2, "max_m": 5, "mean_m": 2.5, "exact": False})

    def test_reference_comparison_rejects_missing_or_misaligned_samples(self):
        sample = {"time_ns": 0, "position_m": (0, 0, 0)}
        for bad in ([], [sample | {"time_ns": 1}]):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                PROFILE["compare_positions"]([sample], bad)

    def test_projection_uses_aggregate_rate_and_fixed_decision_interval(self):
        budget = PROFILE["project_budget"](2.0)
        self.assertEqual(budget["steps_per_hour"], 72_000)
        self.assertAlmostEqual(budget["training_hours"]["100000"], 100_000 / 72_000)
        self.assertAlmostEqual(budget["evaluation_hours"], 75_000 / 7200)
        for invalid in (0, -1, float("inf"), float("nan")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                PROFILE["project_budget"](invalid)
