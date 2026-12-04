"""Headless factory and observation validation for standard CartPole-v1."""

import gymnasium as gym
import numpy as np


def make_cartpole(*, max_episode_steps: int | None = None) -> gym.Env:
    """Create a fresh CartPole with its standard time limit unless overridden."""
    if max_episode_steps is not None and (
        type(max_episode_steps) is not int or max_episode_steps < 1
    ):
        raise ValueError("max_episode_steps must be a positive integer")
    return gym.make("CartPole-v1", render_mode=None, max_episode_steps=max_episode_steps)


def validate_observation(observation: object, space: gym.spaces.Box) -> None:
    """Check the four float32 state components against CartPole's declared space."""
    if (
        not isinstance(observation, np.ndarray)
        or observation.shape != (4,)
        or observation.dtype != np.float32
        or not space.contains(observation)
    ):
        raise ValueError("Expected a float32 CartPole observation of shape (4,) within its space")
