from dataclasses import replace
from pathlib import Path
import unittest

from gymnasium.utils.env_checker import check_env
import numpy as np

from test_observation_v2 import StationarySession
from uav_avoidance.apf import APFConfig, APFPolicy
from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv


ISOLATED = APFConfig(attraction_gain=0., velocity_damping=0., repulsion_gain=0.,
                     altitude_gain=0., gap_gain=0.)


def observation(goal=(0., 0., 0.), altitude=.55):
    obs = np.zeros(42, dtype=np.float32)
    obs[:3] = goal
    obs[6] = altitude
    return obs


def threat(obs, slot, position, speed=(0., 0., 0.), cpa_time=0., cpa_clearance=0., *, zone=False):
    start = 9 + 9*slot
    obs[start:start+9] = (*position, *speed, cpa_time, cpa_clearance, 1.)
    obs[36+slot] = int(zone)


class APFTests(unittest.TestCase):
    def test_attraction_saturates_and_damping_opposes_velocity(self):
        obs = observation((3., 4., 0.))
        action = APFPolicy(replace(ISOLATED, attraction_gain=2., attraction_limit=.5)).action(obs)
        np.testing.assert_allclose(action, [.3, .4, 0.], atol=1e-7)
        obs[3:6] = [.2, -.4, .1]
        action = APFPolicy(replace(ISOLATED, velocity_damping=.5)).action(obs)
        np.testing.assert_allclose(action, [-.1, .2, -.05], atol=1e-7)

    def test_repulsion_and_zone_multiplier_respect_mask(self):
        obs = observation()
        threat(obs, 0, (.9, 0., 0.))
        threat(obs, 1, (-.6, 0., 0.), zone=True)
        obs[26] = 0.
        policy = APFPolicy(replace(ISOLATED, repulsion_gain=.5))
        self.assertLess(policy.action(obs)[0], 0.)
        obs[36] = 1.
        self.assertLess(policy.action(obs)[0], APFPolicy(
            replace(ISOLATED, repulsion_gain=.5, zone_multiplier=1.)).action(obs)[0])
        obs[17] = 0.
        np.testing.assert_array_equal(policy.action(obs), np.zeros(3))

    def test_only_closing_cpa_expands_margin(self):
        obs = observation()
        policy = APFPolicy(replace(ISOLATED, repulsion_gain=.6))
        threat(obs, 0, (1.1, 0., 0.), (-.5, 0., 0.), 2., .1)
        closing = policy.action(obs)[0]
        threat(obs, 0, (1.1, 0., 0.), (.5, 0., 0.), 2., .1)
        self.assertLess(closing, policy.action(obs)[0])
        static = policy.action(obs)[0]
        threat(obs, 0, (1.1, 0., 0.), (-.5, 0., 0.), 2., 1.1)
        self.assertEqual(policy.action(obs)[0], static)

    def test_altitude_boundaries_and_gap_are_separate_terms(self):
        policy = APFPolicy(replace(ISOLATED, altitude_gain=1.))
        self.assertGreater(policy.action(observation(altitude=.4))[2], 0.)
        self.assertLess(policy.action(observation(altitude=2.6))[2], 0.)
        np.testing.assert_array_equal(policy.action(observation(altitude=1.)), np.zeros(3))
        policy = APFPolicy(replace(ISOLATED, gap_gain=1.))
        obs = observation((3., 0., 0.))
        obs[39:] = [1., .1, 1.8]
        toward = policy.action(obs)
        obs[41] = 2.5
        self.assertGreater(toward[1], policy.action(obs)[1])
        obs[39] = -1.
        np.testing.assert_array_equal(policy.action(obs), np.zeros(3))

    def test_symmetric_repulsion_and_zero_surface_direction(self):
        obs = observation()
        threat(obs, 0, (.7, 0., 0.))
        threat(obs, 1, (-.7, 0., 0.))
        threat(obs, 2, (0., 0., 0.))
        np.testing.assert_array_equal(APFPolicy(replace(ISOLATED, repulsion_gain=1.)).action(obs),
                                      np.zeros(3))

    def test_escape_modes_and_deterministic_seed(self):
        obs = observation((1., 0., 0.))
        threat(obs, 0, (.3, 0., 0.))
        cfg = replace(ISOLATED, attraction_gain=1., attraction_limit=.8, repulsion_gain=.8)
        np.testing.assert_allclose(APFPolicy(cfg).action(obs), 0.)
        tangent = APFPolicy(replace(cfg, escape_mode="tangent")).action(obs)
        np.testing.assert_allclose(tangent, [0., cfg.escape_gain, 0.], atol=1e-7)
        seeded = APFPolicy(replace(cfg, escape_mode="seeded"))
        a = seeded.action(obs, episode_seed=12)
        np.testing.assert_array_equal(a, seeded.action(obs, episode_seed=12))
        self.assertFalse(np.array_equal(a, seeded.action(obs, episode_seed=13)))

    def test_observation_only_and_action_bounds(self):
        obs = observation((30., -10., 8.), altitude=.39)
        for slot in range(3):
            threat(obs, slot, (.2, -.3, .1), zone=True)
        before = obs.copy()
        policy = APFPolicy(APFConfig(repulsion_gain=3., zone_multiplier=3.))
        action = policy.action(obs)
        self.assertEqual((action.shape, action.dtype), ((3,), np.dtype("float32")))
        self.assertTrue(np.all(np.abs(action) <= 1.))
        np.testing.assert_array_equal(obs, before)
        for invalid in (np.zeros(36), np.full(42, np.nan)):
            with self.assertRaises(ValueError):
                policy.action(invalid)
        with self.assertRaises(ValueError):
            APFConfig(altitude_gain=-1.)


class APFEnvironmentTests(unittest.TestCase):
    def test_env_checker_and_shared_action_filter(self):
        cfg = EnvironmentConfig(Path("/plugin.so"), families=("s2_narrow_passage",),
                                observation_version="v2", environment_version="v3",
                                z_action_scale=.25)
        with UAVAvoidanceEnv(cfg, session_factory=StationarySession) as env:
            check_env(env, skip_render_check=True)
            obs, _ = env.reset(seed=0, options={"layout_seed":100000})
            action = APFPolicy().action(obs)
            self.assertTrue(env.action_space.contains(action))
        captured = []
        def filter_action(proposed):
            captured.append(proposed)
            return np.zeros(3, dtype=np.float32)

        with UAVAvoidanceEnv(cfg, session_factory=StationarySession, action_filter=filter_action) as env:
            obs, _ = env.reset(seed=0, options={"layout_seed":100000})
            action = APFPolicy().action(obs)
            _, _, _, _, info = env.step(action)
            np.testing.assert_array_equal(captured[0], action)
            np.testing.assert_array_equal(info["applied_action"], np.zeros(3))
