"""Reward accounting and descriptive statistics for CartPole episodes."""

from collections.abc import Iterable
from dataclasses import dataclass
from math import isfinite
from numbers import Real

from benchmark_experiments.evaluation import describe


def _validate_seed(seed: int) -> None:
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a nonnegative integer")


def _validate_flags(terminated: bool, truncated: bool) -> None:
    if type(terminated) is not bool or type(truncated) is not bool:
        raise ValueError("terminated and truncated must be booleans")


def _finite_reward(value: float) -> float:
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("reward must be a finite real number")
    try:
        reward = float(value)
    except OverflowError as error:
        raise ValueError("reward must be a finite real number") from error
    if not isfinite(reward):
        raise ValueError("reward must be a finite real number")
    return reward


@dataclass(frozen=True)
class EpisodeResult:
    """Summary of a completed CartPole episode, including both end flags."""

    seed: int
    episode_return: float
    episode_length: int
    terminated: bool
    truncated: bool

    def __post_init__(self) -> None:
        _validate_seed(self.seed)
        if type(self.episode_length) is not int or self.episode_length < 1:
            raise ValueError("episode_length must be a positive integer")
        _validate_flags(self.terminated, self.truncated)
        if not (self.terminated or self.truncated):
            raise ValueError("a completed episode must be terminated or truncated")
        object.__setattr__(self, "episode_return", _finite_reward(self.episode_return))

    @property
    def termination_reason(self) -> str:
        if self.terminated and self.truncated:
            return "state_threshold_and_time_limit"
        return "state_threshold" if self.terminated else "time_limit"


class EpisodeAccumulator:
    """Count every valid step and sum its undiscounted reward once."""

    def __init__(self, seed: int) -> None:
        _validate_seed(seed)
        self._seed = seed
        self._length = 0
        self._return = 0.0
        self._finished = False

    def add_step(self, reward: float, *, terminated: bool, truncated: bool) -> EpisodeResult | None:
        """Record a step and return a result when either end flag is set."""
        if self._finished:
            raise RuntimeError("cannot add a step after the episode has ended")
        _validate_flags(terminated, truncated)
        self._return = _finite_reward(self._return + _finite_reward(reward))
        self._length += 1
        if terminated or truncated:
            self._finished = True
            return EpisodeResult(self._seed, self._return, self._length, terminated, truncated)
        return None


@dataclass(frozen=True)
class ReturnStatistics:
    """Descriptive statistics of the supplied episode returns."""

    episode_count: int
    mean_return: float
    stddev_return: float
    min_return: float
    max_return: float


def summarize_returns(episodes: Iterable[EpisodeResult]) -> ReturnStatistics:
    """Compute return statistics with population standard deviation."""
    returns = []
    for episode in episodes:
        if not isinstance(episode, EpisodeResult):
            raise ValueError("expected completed EpisodeResult records")
        returns.append(episode.episode_return)
    statistics = describe(returns)
    if statistics is None:
        raise ValueError("at least one completed episode is required")
    return ReturnStatistics(
        statistics.count, statistics.mean, statistics.population_stddev,
        statistics.minimum, statistics.maximum,
    )
