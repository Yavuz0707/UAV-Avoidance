from importlib import import_module
from pathlib import Path
import unittest

from gymnasium.utils.env_checker import check_env
import numpy as np
from stable_baselines3.common.env_checker import check_env as check_sb3

from test_apf import observation, threat
from test_observation_v2 import StationarySession
from uav_avoidance.apf import APFConfig, APFPolicy
from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
from uav_avoidance.safety_environment import SafetyEnvironment
from uav_avoidance.safety_layer import SafetyConfig, action_filter


class SafetyFilterTests(unittest.TestCase):
    def test_identity_ignores_masked_slots_and_leaves_input_unchanged(self):
        obs = observation()
        obs[9:17] = 999.
        before = obs.copy()
        proposed = np.array([.6, -.9, .3])
        decision = action_filter(obs, proposed)
        self.assertFalse(decision.intervened)
        np.testing.assert_array_equal(decision.action, proposed)
        np.testing.assert_array_equal(obs, before)

    def test_shrinks_near_a_surface_and_is_deterministic(self):
        obs = observation(altitude=1.)
        threat(obs, 0, (.45, 0., .4))
        decision = action_filter(obs, [1., 0., 0.])
        self.assertEqual(decision, action_filter(obs.copy(), [1., 0., 0.]))
        self.assertEqual((decision.reason, decision.correction, decision.action),
                         ("obstacle", "shrink", (.5, 0., 0.)))

    def test_rotates_with_goal_aligned_tangent_and_stays_bounded(self):
        obs = observation((2., 1., 0.), altitude=1.)
        threat(obs, 0, (.45, 0., 0.))
        decision = action_filter(obs, [1., 0., 0.])
        self.assertEqual((decision.correction, decision.action), ("rotate", (0., 1., 0.)))
        obs[1] = -1.
        reflected = action_filter(obs, [1., 0., 0.])
        self.assertEqual(reflected.action, (0., -1., 0.))
        for x in (-1., 1.):
            for y in (-1., 1.):
                self.assertLessEqual(max(map(abs, action_filter(obs, [x, y, 1.]).action)), 1.)

    def test_adds_vertical_escape_at_lower_and_upper_limits(self):
        lower = observation(altitude=.45)
        lower[5] = -.04
        upper = observation(altitude=3.-.45)
        upper[5] = .04
        for obs, direction, reason in ((lower, 1., "lower_altitude"), (upper, -1., "upper_altitude")):
            with self.subTest(reason=reason):
                decision = action_filter(obs, [0., 0., -direction])
                self.assertEqual((decision.correction, decision.reason, decision.action),
                                 ("vertical", reason, (0., 0., direction)))

    def test_hold_fallback_when_inertia_leaves_no_feasible_candidate(self):
        obs = observation(altitude=1.)
        obs[3] = .2
        threat(obs, 0, (.45, 0., 0.), (-.2, 0., 0.))
        result = action_filter(obs, [1., 0., 0.])
        self.assertEqual((result.action, result.reason, result.correction, result.fallback),
                         ((0., 0., 0.), "obstacle", "hold", True))

    def test_distinguishes_closing_mover_from_static_surface_and_zone(self):
        obs = observation(altitude=1.)
        threat(obs, 0, (1., 0., 0.))
        self.assertFalse(action_filter(obs, [1., 0., 0.]).intervened)
        threat(obs, 0, (1., 0., 0.), (-.5, 0., 0.))
        self.assertEqual(action_filter(obs, [1., 0., 0.]).reason, "mover")
        obs[36] = 1.
        self.assertEqual(action_filter(obs, [1., 0., 0.]).reason, "zone")

    def test_rejects_invalid_observations_actions_and_settings(self):
        for obs, action in ((np.zeros(36), [0, 0, 0]), (np.ones(42)*np.nan, [0, 0, 0]),
                            (observation(), [0, 0]), (observation(), [0, 0, 1.1])):
            with self.assertRaises(ValueError):
                action_filter(obs, action)
        with self.assertRaises(ValueError):
            SafetyConfig(horizon_s=float("inf"))


class SafetyEnvironmentTests(unittest.TestCase):
    def test_env_checkers_and_common_hook_for_apf_and_normalized_policy(self):
        config = EnvironmentConfig(Path("/plugin.so"), split="validation", families=("s2_narrow_passage",),
                                   observation_version="v2", environment_version="v3", z_action_scale=.25)
        raw = UAVAvoidanceEnv(config, session_factory=StationarySession)
        with SafetyEnvironment(raw) as env:
            check_env(env, skip_render_check=True)
            check_sb3(env, skip_render_check=True)
            options = {"layout_seed": 200000}
            obs, _ = env.reset(seed=0, options=options)
            action = APFPolicy(APFConfig(attraction_limit=1.)).action(obs)
            obs[:] = np.nan  # Consumers may normalize their own copies.
            _, _, _, _, info = env.step(action)
            self.assertIn("safety_layer", info)
            self.assertGreater(env.last_compute_ns, 0)
            env.reset(seed=0, options=options)
            learned_action = np.array([.75, 0., .75], dtype=np.float32)
            _, _, _, _, info = env.step(learned_action)
            self.assertEqual(info["proposed_action"], learned_action.tolist())
            safe = np.array(info["safety_layer"]["filtered_action"])
            expected = np.clip(safe * [1., 1., .25], -.5, .5)
            np.testing.assert_allclose(info["applied_action"], expected)

    def test_wrapper_rejects_unfrozen_contract_or_existing_filter(self):
        wrong = EnvironmentConfig(Path("/plugin.so"))
        with UAVAvoidanceEnv(wrong, session_factory=StationarySession) as env:
            with self.assertRaises(ValueError):
                SafetyEnvironment(env)
        config = EnvironmentConfig(Path("/plugin.so"), observation_version="v2",
                                   environment_version="v3", z_action_scale=.25)
        with UAVAvoidanceEnv(config, session_factory=StationarySession, action_filter=lambda x: x) as env:
            with self.assertRaises(ValueError):
                SafetyEnvironment(env)


class SafetySweepTests(unittest.TestCase):
    def test_registered_budget_and_no_held_out_cases(self):
        runner = import_module("task14-7-safety-sweep")
        cases = runner.registered_cases()
        self.assertEqual(len(cases), len(set(cases)))
        self.assertEqual(len(cases), 360)
        self.assertEqual(runner.CAP, 1080)
        self.assertEqual({case[1] for case in cases}, set(range(200000, 200010)))
        self.assertEqual(len(runner.registered_cases(("apf-c04", "ppo-0"))), 120)

    def test_pauses_on_tie_cycle_and_incomplete_inputs(self):
        runner = import_module("task14-7-safety-sweep")
        def row(values, spreads):
            return {"complete": True, "eligible": True, "metrics": {
                key: {"mean": value, "spread": spread}
                for key, value, spread in zip(runner.METRICS, values, spreads, strict=True)}}
        a = row((.30, .35, 48.), (.08, .06, 0.))
        b = row((.22, .28, 39.), (.08, .05, 0.))
        c = row((.15, .24, 42.), (.08, .05, 0.))
        for expected, outcomes in (
            ("paused_tie", {"a": a, "b": a}),
            ("paused_cycle", {"a": a, "b": b, "c": c}),
            ("paused_incomplete", {"a": a, "b": {"complete": False}}),
            ("finished_no_eligible", {"a": a | {"eligible": False}}),
            ("selected_confirmation_pending", {"a": a}),
        ):
            with self.subTest(phase=expected):
                self.assertEqual(runner.select(outcomes)["phase"], expected)
