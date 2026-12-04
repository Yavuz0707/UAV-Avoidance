"""Run untrained random actions in the standard headless CartPole benchmark."""

import argparse
from collections.abc import Callable, Iterable
from contextlib import closing
from dataclasses import asdict
import json

from numpy import ndarray

from .cartpole import make_cartpole, validate_observation
from .episode_stats import EpisodeAccumulator, EpisodeResult, ReturnStatistics, summarize_returns


def run_episode(
    seed: int, *, max_episode_steps: int | None = None,
    select_action: Callable[[ndarray], int] | None = None,
) -> EpisodeResult:
    """Run a bounded episode, sampling seeded actions when no policy is supplied."""
    accumulator = EpisodeAccumulator(seed)
    with closing(make_cartpole(max_episode_steps=max_episode_steps)) as env:
        observation, info = env.reset(seed=seed)
        validate_observation(observation, env.observation_space)
        if not isinstance(info, dict):
            raise ValueError("Expected CartPole reset info to be a dictionary")
        env.action_space.seed(seed)

        limit = env.spec.max_episode_steps
        for _ in range(limit):
            action = env.action_space.sample() if select_action is None else select_action(observation)
            if not env.action_space.contains(action):
                raise ValueError("CartPole action is outside its action space")

            observation, reward, terminated, truncated, info = env.step(action)
            validate_observation(observation, env.observation_space)
            if not isinstance(info, dict):
                raise ValueError("Expected CartPole step info to be a dictionary")
            result = accumulator.add_step(reward, terminated=terminated, truncated=truncated)
            if result is not None:
                return result

        raise RuntimeError(f"CartPole episode exceeded its {limit}-step time limit")


def evaluate_random_policy(seeds: Iterable[int]) -> tuple[tuple[EpisodeResult, ...], ReturnStatistics]:
    """Run a fresh environment per seed in the supplied order and summarize returns."""
    episodes = tuple(run_episode(seed) for seed in seeds)
    return episodes, summarize_returns(episodes)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seed", type=int, action="append", required=True, help="Repeat for multiple episodes")
    args = parser.parse_args()
    episodes, statistics = evaluate_random_policy(args.seed)
    print(json.dumps(
        {
            "environment": "CartPole-v1",
            "policy": "random",
            "episodes": [
                {**asdict(episode), "termination_reason": episode.termination_reason}
                for episode in episodes
            ],
            "return_statistics": asdict(statistics),
        },
        indent=2,
        allow_nan=False,
    ))


if __name__ == "__main__":
    main()
