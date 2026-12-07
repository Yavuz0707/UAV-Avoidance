from contextlib import closing
import unittest

import gymnasium as gym
from gymnasium.utils.env_checker import check_env
import numpy as np

from rl_benchmarks.grid_world import GridLayout, GridWorldEnv, make_grid_world

FIXTURE = GridLayout("fixture", ("S.G", "#X."))


class GridWorldTests(unittest.TestCase):
    def fixture(self, **kwargs):
        return self.enterContext(closing(GridWorldEnv((FIXTURE,), **kwargs)))

    def test_reset_returns_four_flat_binary_masks(self):
        env = self.fixture()
        obs, info = env.reset(seed=42)
        self.assertEqual(info, {"layout_id": "fixture", "position": (0, 0), "steps": 0, "event": "reset"})
        self.assertEqual(obs.dtype, np.float32)
        self.assertEqual(obs.shape, (24,))
        self.assertIn(obs, env.observation_space)
        self.assertEqual(env.action_space.n, 4)

        masks = obs.reshape((4, 2, 3))
        for channel, cell in enumerate(((0, 0), (1, 0), (1, 1), (0, 2))):
            self.assertEqual(np.count_nonzero(masks[channel]), 1)
            self.assertEqual(masks[channel][cell], 1)

    def test_boundary_and_solid_blocks_preserve_position(self):
        env = self.fixture()
        env.reset(seed=42)
        for action in (0, 2):
            obs, reward, terminated, truncated, info = env.step(action)
            self.assertIn(obs, env.observation_space)
            self.assertEqual((reward, terminated, truncated), (-0.05, False, False))
            self.assertEqual((info["position"], info["event"]), ((0, 0), "blocked"))

    def test_goal_terminates_even_on_last_allowed_step(self):
        env = self.fixture(max_episode_steps=2)
        env.reset(seed=42)
        _, reward, terminated, truncated, info = env.step(np.int64(1))
        self.assertEqual((reward, terminated, truncated), (-0.01, False, False))
        self.assertEqual((info["position"], info["event"]), ((0, 1), "move"))
        _, reward, terminated, truncated, info = env.step(1)
        self.assertEqual((reward, terminated, truncated), (1.0, True, False))
        self.assertEqual((info["position"], info["event"]), ((0, 2), "goal"))
        with self.assertRaises(gym.error.ResetNeeded):
            env.step(1)

    def test_restricted_entry_records_failure_and_terminal_position(self):
        env = self.fixture()
        env.reset(seed=42)
        env.step(1)
        obs, reward, terminated, truncated, info = env.step(2)
        self.assertEqual((reward, terminated, truncated), (-1.0, True, False))
        self.assertEqual((info["position"], info["event"]), ((1, 1), "restricted"))
        masks = obs.reshape((4, 2, 3))
        self.assertEqual((masks[0, 1, 1], masks[2, 1, 1]), (1, 1))

    def test_timeout_is_truncation_and_reset_starts_a_new_episode(self):
        env = self.fixture(max_episode_steps=1)
        with self.assertRaises(gym.error.ResetNeeded):
            env.step(1)
        env.reset(seed=42)
        _, reward, terminated, truncated, info = env.step(1)
        self.assertEqual((reward, terminated, truncated), (-0.01, False, True))
        self.assertEqual(info["steps"], 1)
        with self.assertRaises(gym.error.ResetNeeded):
            env.step(1)
        _, info = env.reset()
        self.assertEqual((info["position"], info["steps"]), ((0, 0), 0))

    def test_invalid_actions_leave_the_episode_unchanged(self):
        env = self.fixture()
        env.reset(seed=42)
        for action in (-1, 4, 0.5, True, "east"):
            with self.subTest(action=action), self.assertRaises(ValueError):
                env.step(action)
        _, _, _, _, info = env.step(1)
        self.assertEqual((info["position"], info["steps"]), ((0, 1), 1))

    def test_returned_observations_have_independent_storage(self):
        env = self.fixture()
        first, _ = env.reset(seed=42)
        initial = first.copy()
        second, *_ = env.step(1)
        np.testing.assert_array_equal(first, initial)
        second[:] = 0
        third, *_ = env.step(3)
        np.testing.assert_array_equal(third, initial)

    def test_seed_reproduces_layouts_starts_and_transitions(self):
        first = self.enterContext(closing(make_grid_world()))
        second = self.enterContext(closing(make_grid_world()))
        resets = set()
        for episode in range(12):
            seed = 42 if episode == 0 else None
            obs, info = first.reset(seed=seed)
            expected, expected_info = second.reset(seed=seed)
            np.testing.assert_array_equal(obs, expected)
            self.assertEqual(info, expected_info)
            resets.add((info["layout_id"], info["position"]))
            for action in (1, 2, 3, 0, 0, 1):
                obs, *outcome = first.step(action)
                expected, *expected_outcome = second.step(action)
                np.testing.assert_array_equal(obs, expected)
                self.assertEqual(outcome, expected_outcome)
                if outcome[1] or outcome[2]:
                    break
        self.assertGreater(len(resets), 1)

    def test_held_out_layouts_are_disjoint_with_compatible_spaces(self):
        train = self.enterContext(closing(make_grid_world("train")))
        test = self.enterContext(closing(make_grid_world("held_out")))
        self.assertEqual(train.observation_space, test.observation_space)
        self.assertEqual(train.action_space, test.action_space)
        self.assertTrue({layout.rows for layout in train.layouts}.isdisjoint(layout.rows for layout in test.layouts))
        self.assertTrue(
            {layout.identifier for layout in train.layouts}.isdisjoint(layout.identifier for layout in test.layouts)
        )
        for env in (train, test):
            observed = {env.reset(seed=seed)[1]["layout_id"] for seed in range(16)}
            self.assertEqual(observed, {layout.identifier for layout in env.layouts})

    def test_text_rendering_tracks_the_agent(self):
        env = self.fixture(render_mode="ansi")
        with self.assertRaises(gym.error.ResetNeeded):
            env.render()
        env.reset(seed=42)
        self.assertEqual(env.render(), "A.G\n#X.")
        env.step(1)
        self.assertEqual(env.render(), ".AG\n#X.")
        self.assertIsNone(self.fixture().render())

    def test_invalid_configs_are_rejected(self):
        for rows in (("SG", "."), ("S?G",), ("S..",), ("SXG",)):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                GridLayout("invalid", rows)
        for kwargs in ({"split": "test"}, {"render_mode": "human"}, {"max_episode_steps": 0}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                make_grid_world(**kwargs)

    def test_gymnasium_checker(self):
        for split in ("train", "held_out"):
            with self.subTest(split=split), closing(make_grid_world(split)) as env:
                check_env(env, skip_render_check=True)
