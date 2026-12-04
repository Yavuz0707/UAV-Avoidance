"""Run a bounded, headless CartPole and PyTorch CPU smoke test."""

from contextlib import closing
from math import isfinite

import gymnasium as gym
import numpy as np
import stable_baselines3 as sb3
import torch


def _check_cpu_tensor() -> None:
    if torch.backends.cuda.is_built() or torch.version.cuda is not None or torch.cuda.is_available():
        raise RuntimeError("The benchmark requires the CPU-only PyTorch wheel")
    left = torch.tensor([[1.0, 2.0], [3.0, 4.0]], device="cpu")
    right = torch.tensor([[2.0], [1.0]], device="cpu")
    result = left @ right
    torch.testing.assert_close(result, torch.tensor([[4.0], [10.0]], device="cpu"))
    print(f"PASS PyTorch CPU matmul: {result.tolist()}, device={result.device}, CUDA build=False")


def _check_cartpole() -> None:
    with (
        closing(gym.make("CartPole-v1", render_mode=None)) as env,
        closing(gym.make("CartPole-v1", render_mode=None)) as replay,
    ):
        space = env.observation_space
        if not isinstance(space, gym.spaces.Box) or space.shape != (4,) or space.dtype != np.float32:
            raise AssertionError(f"Unexpected observation space: {space}")
        actions = env.action_space
        if not isinstance(actions, gym.spaces.Discrete) or actions.n != 2 or actions.start != 0:
            raise AssertionError(f"Unexpected action space: {actions}")

        seed = 123
        initial, info = env.reset(seed=seed)
        repeated, _ = replay.reset(seed=seed)
        np.testing.assert_array_equal(initial, repeated)
        if not space.contains(initial) or not isinstance(info, dict):
            raise AssertionError(f"Invalid reset result: {initial}, {info}")
        print(f"PASS CartPole-v1 reset: seed={seed}, shape={initial.shape}, dtype={initial.dtype}, actions={actions}")

        total_reward = 0.0
        for step, action in enumerate((0, 1) * 8, start=1):
            observation, reward, terminated, truncated, info = env.step(action)
            repeated, *replay_outcome = replay.step(action)
            np.testing.assert_array_equal(observation, repeated)
            if (reward, terminated, truncated) != tuple(replay_outcome[:3]):
                raise AssertionError(f"Seeded replay diverged at step {step}")
            if (not space.contains(observation) or not isfinite(reward)
                    or type(terminated) is not bool or type(truncated) is not bool
                    or not isinstance(info, dict)):
                raise AssertionError(f"Invalid step result at step {step}")
            total_reward += reward
            if terminated or truncated:
                break
        print(f"PASS seeded rollout: steps={step}, reward={total_reward}, "
              f"terminated={terminated}, truncated={truncated}")


def main() -> None:
    print(f"Gymnasium {gym.__version__}, Stable-Baselines3 {sb3.__version__}, "
          f"PyTorch {torch.__version__}, NumPy {np.__version__}")
    _check_cpu_tensor()
    _check_cartpole()


if __name__ == "__main__":
    main()
