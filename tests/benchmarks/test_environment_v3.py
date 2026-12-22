from dataclasses import replace
from pathlib import Path
import unittest

from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
from uav_avoidance.environment_profile import apply_environment_profile, environment_profile
from uav_avoidance.functional_detectors import STEP_NS, Tick, tick_events
from uav_avoidance.functional_scenarios import BODY_RADIUS
from uav_avoidance.functional_scenarios_v2 import canonical, catalog, generate


class EnvironmentV3Tests(unittest.TestCase):
    def test_default_geometry_manifest_and_observation_are_unchanged(self):
        base = generate("s2_narrow_passage", "validation", 200000)
        config = EnvironmentConfig(Path("/plugin.so"))
        with UAVAvoidanceEnv(config) as env:
            self.assertEqual(config.environment_version, "v2")
            self.assertEqual(config.observation_version, "v1")
            self.assertEqual(canonical(env._make_spec(("s2_narrow_passage", "validation", 200000))),
                             canonical(base))
        self.assertIs(apply_environment_profile(base, "v2"), base)
        self.assertEqual(environment_profile("v2").climb_speed_m_s, .10)

    def test_profile_changes_start_goal_and_waypoint_z_only(self):
        for family in (item["id"] for item in catalog()["families"]):
            with self.subTest(family=family):
                base = generate(family, "validation", 200000)
                updated = apply_environment_profile(base, "v3")
                expected = replace(base.layout, start=(*base.layout.start[:2], .55),
                                   goal=(*base.layout.goal[:2], .55))
                self.assertEqual(updated.layout, expected)
                self.assertEqual(updated.route, tuple((*p[:2], .55) for p in base.route))
                self.assertEqual(environment_profile("v3").climb_speed_m_s, .124)
                self.assertEqual(updated.layout.goal_radius, .30)

    def test_lower_boundary_is_unchanged_by_v3(self):
        base = generate("s2_narrow_passage", "validation", 200000)
        updated = apply_environment_profile(base, "v3")
        previous = Tick(0, 0, 0, (*base.layout.start[:2], BODY_RADIUS + .01), (0., 0., 0., 1.))
        current = replace(previous, iteration=1, time_ns=STEP_NS,
                          position=(*previous.position[:2], BODY_RADIUS - .01))
        old = tuple(tick_events(base.layout, previous, current, 0))
        new = tuple(tick_events(updated.layout, previous, current, 0))
        self.assertEqual(new, old)
        self.assertEqual([(item.identifier, item.time_ns) for item in new], [("z_min", STEP_NS // 2)])

    def test_goal_detector_uses_raised_center_with_original_radius(self):
        base = generate("s2_narrow_passage", "validation", 200000)
        updated = apply_environment_profile(base, "v3")
        previous = Tick(0, 0, 0, (*base.layout.goal[:2], .86), (0., 0., 0., 1.))
        current = replace(previous, iteration=1, time_ns=STEP_NS,
                          position=(*previous.position[:2], .84))
        self.assertEqual(tuple(tick_events(base.layout, previous, current, 0)), ())
        goals = tuple(tick_events(updated.layout, previous, current, 0))
        self.assertEqual([(item.kind, item.identifier, item.time_ns) for item in goals],
                         [("goal", "destination", STEP_NS // 2)])

    def test_environment_and_observation_versions_are_independent(self):
        default = EnvironmentConfig(Path("/plugin.so"), environment_version="v3")
        with UAVAvoidanceEnv(default) as legacy_obs, UAVAvoidanceEnv(
            replace(default, observation_version="v2")
        ) as updated_obs:
            self.assertEqual(legacy_obs.observation_space.shape, (36,))
            self.assertEqual(updated_obs.observation_space.shape, (42,))
        for invalid in ("v4", None):
            with self.subTest(invalid=invalid), self.assertRaisesRegex(ValueError, "Unknown environment version"):
                replace(default, environment_version=invalid)
