"""Verify reusable accounting and compare it with raw CartPole step results."""

from contextlib import closing
from math import sqrt
import unittest

from rl_benchmarks.cartpole import make_cartpole
from rl_benchmarks.episode_stats import (
    EpisodeAccumulator,
    EpisodeResult,
    ReturnStatistics,
    summarize_returns,
)
from rl_benchmarks.random_policy import evaluate_random_policy, run_episode


class EpisodeAccountingTests(unittest.TestCase):
    def test_accumulation_includes_terminal_reward_and_zero_reward_steps(self):
        episode = EpisodeAccumulator(seed=0)
        self.assertIsNone(episode.add_step(2.5, terminated=False, truncated=False))
        self.assertIsNone(episode.add_step(0, terminated=False, truncated=False))
        self.assertIsNone(episode.add_step(-1, terminated=False, truncated=False))
        result = episode.add_step(0.5, terminated=True, truncated=False)
        self.assertEqual(result, EpisodeResult(0, 2.0, 4, True, False))

    def test_end_flags_are_independent_and_closed_episode_rejects_steps(self):
        for terminated, truncated in ((True, False), (False, True), (True, True)):
            with self.subTest(terminated=terminated, truncated=truncated):
                episode = EpisodeAccumulator(seed=123)
                result = episode.add_step(1.0, terminated=terminated, truncated=truncated)
                self.assertEqual(result, EpisodeResult(123, 1.0, 1, terminated, truncated))
                with self.assertRaises(RuntimeError):
                    episode.add_step(1.0, terminated=False, truncated=False)

    def test_invalid_step_does_not_advance_episode(self):
        episode = EpisodeAccumulator(seed=7)
        for reward in (float("nan"), float("inf"), True, "1"):
            with self.subTest(reward=reward), self.assertRaises(ValueError):
                episode.add_step(reward, terminated=True, truncated=False)
        with self.assertRaises(ValueError):
            episode.add_step(1.0, terminated=1, truncated=False)
        result = episode.add_step(2.0, terminated=False, truncated=True)
        self.assertEqual(result, EpisodeResult(7, 2.0, 1, False, True))

    def test_rejects_invalid_episode_records(self):
        valid = dict(seed=0, episode_return=0.0, episode_length=1, terminated=False, truncated=True)
        for changes in (
            {"seed": -1}, {"seed": True}, {"episode_return": float("-inf")},
            {"episode_length": 0}, {"episode_length": True},
            {"terminated": 1}, {"truncated": 0}, {"truncated": False},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                EpisodeResult(**(valid | changes))


class ReturnStatisticsTests(unittest.TestCase):
    def test_population_statistics_consumes_an_iterable(self):
        episodes = (EpisodeResult(i, reward, 1, True, False) for i, reward in enumerate((-2, 0, 2)))
        statistics = summarize_returns(episodes)
        self.assertEqual(statistics.episode_count, 3)
        self.assertEqual(statistics.mean_return, 0.0)
        self.assertAlmostEqual(statistics.stddev_return, sqrt(8 / 3))
        self.assertEqual(statistics.min_return, -2.0)
        self.assertEqual(statistics.max_return, 2.0)

    def test_single_episode_has_zero_stddev(self):
        self.assertEqual(
            summarize_returns([EpisodeResult(0, 4.0, 4, True, False)]),
            ReturnStatistics(1, 4.0, 0.0, 4.0, 4.0),
        )

    def test_empty_or_invalid_input_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "at least one"):
            summarize_returns(iter(()))
        with self.assertRaisesRegex(ValueError, "at least one"):
            evaluate_random_policy([])
        with self.assertRaisesRegex(ValueError, "EpisodeResult"):
            summarize_returns([{"episode_return": 4.0}])


class CartPoleEvaluationTests(unittest.TestCase):
    def test_batch_preserves_seed_order_and_replays_completed_episodes(self):
        seeds = (456, 123, 789, 456)
        episodes, statistics = evaluate_random_policy(iter(seeds))
        self.assertEqual(tuple(episode.seed for episode in episodes), seeds)
        self.assertEqual(episodes[0], episodes[-1])
        self.assertEqual((episodes, statistics), evaluate_random_policy(seeds))
        self.assertEqual(statistics, summarize_returns(episodes))

    def test_stock_reward_is_one_at_each_step_including_both_end_cases(self):
        for time_limit, expected_flags in ((None, (True, False)), (1, (False, True))):
            with self.subTest(time_limit=time_limit):
                with closing(make_cartpole(max_episode_steps=time_limit)) as env:
                    env.reset(seed=123)
                    env.action_space.seed(123)
                    rewards = []
                    for _ in range(env.spec.max_episode_steps):
                        _, reward, terminated, truncated, _ = env.step(env.action_space.sample())
                        self.assertEqual(reward, 1.0)
                        rewards.append(reward)
                        if terminated or truncated:
                            break
                    self.assertEqual((terminated, truncated), expected_flags)
                self.assertEqual(
                    run_episode(123, max_episode_steps=time_limit),
                    EpisodeResult(123, sum(rewards), len(rewards), *expected_flags),
                )


if __name__ == "__main__":
    unittest.main()
