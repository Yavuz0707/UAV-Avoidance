from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
import unittest

from gymnasium.utils.env_checker import check_env
import numpy as np

from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
from uav_avoidance.environment_contract import observation
from uav_avoidance.errors import DataUnavailableError
from uav_avoidance.functional_detectors import STEP_NS, Tick
from uav_avoidance.functional_scenarios import Volume
from uav_avoidance.functional_scenarios_v2 import catalog, generate

QUATERNION = (0., 0., 0., 1.)
ZERO = (0., 0., 0.)


def observe(layout, *, version="v2", velocity=ZERO):
    moving = (*layout.motion.at(0).center, *QUATERNION) if layout.motion else None
    tick = Tick(0, 0, 0, layout.start, QUATERNION, moving)
    return observation(layout, tick, velocity, horizon=10, eps=1e-12, margin=.15, version=version)


def move_face(wall, amount, *, upper_wall):
    x, y, z = wall.center
    a, b, h = wall.half
    return replace(wall, center=(x, y+amount/2, z),
                   half=(a, b + (-amount/2 if upper_wall else amount/2), h))


class ObservationV2Tests(unittest.TestCase):
    def test_gap_width_breaks_the_exact_task_13_15_alias(self):
        layout = generate("s2_narrow_passage", "validation", 200000).layout
        lower, upper = layout.solids
        changed = replace(layout, solids=(lower, move_face(upper, .05, upper_wall=True)))
        original, _, _ = observe(layout)
        altered, _, _ = observe(changed)
        np.testing.assert_array_equal(original[:39], altered[:39])
        np.testing.assert_allclose(altered[39:] - original[39:], [0., .025, .05], atol=1e-7)

    def test_gap_center_changes_independently_of_width(self):
        layout = generate("s2_narrow_passage", "validation", 200000).layout
        lower, upper = layout.solids
        shifted = replace(layout, solids=(move_face(lower, .05, upper_wall=False),
                                         move_face(upper, .05, upper_wall=True)))
        original, _, _ = observe(layout)
        altered, _, _ = observe(shifted)
        np.testing.assert_allclose(altered[39:] - original[39:], [0., .05, 0.], atol=1e-7)
        self.assertAlmostEqual(float(original[39]), lower.center[0]-layout.start[0], places=6)

    def test_zone_and_solid_have_distinct_type_at_identical_geometry(self):
        layout = generate("s5_multiple_threat", "validation", 200000).layout
        volume = layout.zones[0]
        solid = replace(layout, solids=(volume,), zones=(), motion=None)
        zone = replace(layout, solids=(), zones=(volume,), motion=None)
        physical, _, _ = observe(solid)
        virtual, _, _ = observe(zone)
        np.testing.assert_array_equal(physical[:36], virtual[:36])
        np.testing.assert_array_equal(physical[36:], [0, 0, 0, 0, 0, 0])
        np.testing.assert_array_equal(virtual[36:], [1, 0, 0, 0, 0, 0])

    def test_zone_flag_tracks_geometric_order_and_identifier_ties(self):
        layout = generate("s5_multiple_threat", "validation", 200000).layout
        position = (0., 0., .5)
        solid = Volume("b", "box", (2., 0., .5), (.5, .5, .5))
        zone = Volume("a", "box", (-2., 0., .5), (.5, .5, .5))
        tied = replace(layout, start=position, solids=(solid,), zones=(zone,), motion=None)
        first, _, _ = observe(tied)
        moved = replace(tied, solids=(replace(solid, center=(1., 0., .5)),))
        second, _, _ = observe(moved)
        np.testing.assert_array_equal(first[36:39], [1, 0, 0])
        np.testing.assert_array_equal(second[36:39], [0, 1, 0])
        self.assertLess(first[9], 0.)
        self.assertGreater(second[9], 0.)
        np.testing.assert_array_equal(second[27:36], np.zeros(9))

    def test_v1_prefix_and_outputs_match_on_all_families(self):
        for item in catalog()["families"]:
            family = item["id"]
            with self.subTest(family=family):
                layout = generate(family, "validation", 200000).layout
                old, old_clearance, old_yaw = observe(layout, version="v1", velocity=(.1, .2, .3))
                new, clearance, yaw = observe(layout, velocity=(.1, .2, .3))
                self.assertEqual(new.shape, (42,))
                self.assertEqual(new.dtype, np.float32)
                self.assertTrue(np.isfinite(new).all())
                np.testing.assert_array_equal(old, new[:36])
                self.assertEqual((old_clearance, old_yaw), (clearance, yaw))
                slots = new[9:36].reshape(3, 9)
                self.assertEqual(int(new[36:39].sum()), len(layout.zones))
                np.testing.assert_array_equal(new[36:39][slots[:, -1] == 0], 0)
                if family == "s2_narrow_passage":
                    self.assertGreater(new[41], 0.)
                else:
                    np.testing.assert_array_equal(new[39:], 0)

    def test_empty_layout_masks_all_threat_and_gap_fields(self):
        layout = generate("s1_static", "validation", 200000).layout
        empty = replace(layout, solids=())
        data, clearance, _ = observe(empty)
        np.testing.assert_array_equal(data[9:], 0)
        self.assertIsNone(clearance)

    def test_invalid_passage_and_nonfinite_samples_are_rejected(self):
        passage = generate("s2_narrow_passage", "validation", 200000).layout
        for solids in (passage.solids[:1],
                       (move_face(passage.solids[0], 3., upper_wall=False), passage.solids[1])):
            with self.subTest(solids=solids), self.assertRaisesRegex(DataUnavailableError, "S2 opening"):
                observe(replace(passage, solids=solids))
        with self.assertRaisesRegex(DataUnavailableError, "nonfinite"):
            observe(passage, velocity=(0., float("nan"), 0.))

    def test_default_and_invalid_config_versions(self):
        config = EnvironmentConfig(Path("/plugin.so"))
        self.assertEqual(config.observation_version, "v1")
        with UAVAvoidanceEnv(config) as env:
            self.assertEqual(env.observation_space.shape, (36,))
        with self.assertRaisesRegex(ValueError, "Unknown observation version"):
            replace(config, observation_version="v3")


class StationarySession:
    def __init__(self, spec, *_args, **_kwargs):
        self.hover = self.detector_hover = Tick(0, 0, 0, spec.layout.start, QUATERNION)
        self.hover_velocity = ZERO
        self.partition = "stationary-test"
        self.iteration = 0

    def step(self, _twist):
        ticks = tuple(replace(self.hover, iteration=i, time_ns=i*STEP_NS)
                      for i in range(self.iteration+1, self.iteration+26))
        self.iteration += 25
        return SimpleNamespace(ticks=ticks, tick=ticks[-1], wall_s=0.)

    def close(self):
        pass


class ObservationV2EnvironmentTests(unittest.TestCase):
    def test_gymnasium_env_checker_on_exact_tick_fixture(self):
        config = EnvironmentConfig(Path("/plugin.so"), families=("s2_narrow_passage",),
                                   observation_version="v2")
        with UAVAvoidanceEnv(config, session_factory=StationarySession) as env:
            self.assertEqual(env.observation_space.shape, (42,))
            self.assertTrue(env.metadata["threat_type_extension"])
            check_env(env, skip_render_check=True)
