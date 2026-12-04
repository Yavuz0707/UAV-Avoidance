"""Offline tests for the educational benchmark, run in the CPU benchmark image."""

from contextlib import closing
import unittest

import gymnasium as gym
import numpy as np

from rl_benchmarks.cartpole import make_cartpole, validate_observation
from rl_benchmarks.random_policy import EpisodeResult, run_episode


class CartPoleInterfaceTests(unittest.TestCase):
    def setUp(self):
        self.env = self.enterContext(closing(make_cartpole()))

    def test_factory_returns_standard_headless_spaces(self):
        self.assertEqual(self.env.spec.id, "CartPole-v1")
        self.assertEqual(self.env.spec.max_episode_steps, 500)
        self.assertIsNone(self.env.render_mode)
        observation_space = self.env.observation_space
        self.assertIsInstance(observation_space, gym.spaces.Box)
        self.assertEqual(observation_space.shape, (4,))
        self.assertEqual(observation_space.dtype, np.float32)
        action_space = self.env.action_space
        self.assertIsInstance(action_space, gym.spaces.Discrete)
        self.assertEqual(action_space.n, 2)
        for action in (0, 1):
            with self.subTest(action=action):
                self.assertIn(action, action_space)
        for action in (-1, 2, 0.5):
            with self.subTest(action=action):
                self.assertNotIn(action, action_space)

    def test_reset_returns_observation_and_info(self):
        observation, info = self.env.reset(seed=123)
        validate_observation(observation, self.env.observation_space)
        self.assertIsInstance(info, dict)

    def test_observation_validation_rejects_shape_dtype_and_out_of_range(self):
        for observation in (
            np.zeros(3, dtype=np.float32),
            np.zeros(4, dtype=np.float64),
            np.array([10, 0, 0, 0], dtype=np.float32),
        ):
            with self.subTest(observation=observation):
                with self.assertRaises(ValueError):
                    validate_observation(observation, self.env.observation_space)

    def test_step_returns_observation_reward_both_flags_and_info(self):
        self.env.reset(seed=123)
        observation, reward, terminated, truncated, info = self.env.step(0)
        validate_observation(observation, self.env.observation_space)
        self.assertEqual(reward, 1.0)
        self.assertIs(terminated, False)
        self.assertIs(truncated, False)
        self.assertIsInstance(info, dict)

    def test_seeded_action_and_observation_sequences_repeat(self):
        with closing(make_cartpole()) as other:
            for env in (self.env, other):
                env.action_space.seed(123)
            first, _ = self.env.reset(seed=123)
            second, _ = other.reset(seed=123)
            np.testing.assert_array_equal(first, second)

            for _ in range(16):
                action = self.env.action_space.sample()
                self.assertEqual(action, other.action_space.sample())
                observation, reward, terminated, truncated, info = self.env.step(action)
                expected, *fields = other.step(action)
                np.testing.assert_array_equal(observation, expected)
                self.assertEqual([reward, terminated, truncated, info], fields)
                if terminated or truncated:
                    break


class RandomPolicyTests(unittest.TestCase):
    def test_natural_termination_and_repeatable_summary(self):
        result = run_episode(123)
        self.assertEqual(result, run_episode(123))
        self.assertGreater(result.episode_length, 1)
        self.assertLess(result.episode_length, 500)
        self.assertEqual(result.episode_return, result.episode_length)
        self.assertIs(result.terminated, True)
        self.assertIs(result.truncated, False)
        self.assertEqual(result.termination_reason, "state_threshold")

    def test_truncation_is_separate_from_natural_termination(self):
        result = run_episode(123, max_episode_steps=1)
        self.assertEqual(result, EpisodeResult(123, 1.0, 1, False, True))
        self.assertEqual(result.termination_reason, "time_limit")

    def test_both_flags_are_preserved_at_the_time_limit(self):
        natural = run_episode(123)
        result = run_episode(123, max_episode_steps=natural.episode_length)
        self.assertEqual(result.episode_length, natural.episode_length)
        self.assertIs(result.terminated, True)
        self.assertIs(result.truncated, True)
        self.assertEqual(result.termination_reason, "state_threshold_and_time_limit")


if __name__ == "__main__":
    unittest.main()
