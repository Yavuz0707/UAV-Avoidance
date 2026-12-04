"""Train one CPU PPO model on standard, headless CartPole-v1."""

import argparse
from contextlib import closing
from dataclasses import dataclass
from hashlib import file_digest
from importlib.metadata import version
import json
from pathlib import Path
from platform import machine, python_version
from statistics import mean
from time import perf_counter
from typing import TextIO

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback
from stable_baselines3.common.monitor import Monitor
import torch

from .cartpole import make_cartpole


@dataclass(frozen=True)
class TrainingConfig:
    """Requested budget and PPO rollout and optimization settings."""

    timesteps: int = 50_000
    seed: int = 42
    n_steps: int = 2048
    batch_size: int = 64
    n_epochs: int = 10

    def __post_init__(self) -> None:
        if type(self.seed) is not int or not 0 <= self.seed < 2**32:
            raise ValueError("seed must be an unsigned 32-bit integer")
        for name in ("timesteps", "n_steps", "batch_size", "n_epochs"):
            value = getattr(self, name)
            if type(value) is not int or value < 1:
                raise ValueError(f"{name} must be a positive integer")
        if self.batch_size < 2 or self.n_steps % self.batch_size != 0:
            raise ValueError("batch_size must be at least 2 and divide n_steps")

    def ppo_kwargs(self) -> dict:
        return {
            "seed": self.seed, "n_steps": self.n_steps, "batch_size": self.batch_size,
            "n_epochs": self.n_epochs, "learning_rate": 3e-4, "gamma": 0.99,
            "gae_lambda": 0.95, "clip_range": 0.2, "clip_range_vf": None,
            "normalize_advantage": True, "ent_coef": 0.0, "vf_coef": 0.5,
            "max_grad_norm": 0.5, "target_kl": None, "use_sde": False,
        }


def write_json(path: Path, data: dict) -> None:
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, allow_nan=False)
        stream.write("\n")


def checkpoint_info(path: Path) -> dict:
    with path.open("rb") as stream:
        return {"file": path.name, "bytes": path.stat().st_size, "sha256": file_digest(stream, "sha256").hexdigest()}


class TrainingProgress(BaseCallback):
    """Record every completed episode and per-rollout reward progression."""

    def __init__(self, stream: TextIO) -> None:
        super().__init__()
        self.stream = stream
        self.completed_episodes = 0
        self.rollout_returns: list[float] = []
        self.started = perf_counter()

    def _record(self, event: dict) -> None:
        self.stream.write(json.dumps(event, allow_nan=False) + "\n")
        self.stream.flush()

    def _on_step(self) -> bool:
        episode = self.locals["infos"][0].get("episode")
        if episode is not None:
            self.completed_episodes += 1
            self.rollout_returns.append(episode["r"])
            self._record({
                "event": "episode", "timestep": self.num_timesteps,
                "episode": self.completed_episodes,
                "return": episode["r"], "length": episode["l"],
            })
        return True

    def _on_rollout_end(self) -> None:
        event = {
            "event": "rollout", "timestep": self.num_timesteps,
            "elapsed_seconds": perf_counter() - self.started,
            "completed_episodes": self.completed_episodes,
            "rollout_episode_count": len(self.rollout_returns),
            "rollout_mean_return": mean(self.rollout_returns) if self.rollout_returns else None,
        }
        self._record(event)
        print(json.dumps(event), flush=True)
        self.rollout_returns.clear()


def train(config: TrainingConfig, output_dir: Path) -> dict:
    """Train and save telemetry, metadata, and the final checkpoint in a new directory."""
    output_dir.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(1)
    ppo_kwargs = config.ppo_kwargs()
    network = {"pi": [64, 64], "vf": [64, 64]}
    write_json(output_dir / "configuration.json", {
        "environment": "CartPole-v1", "max_episode_steps": 500, "render_mode": None,
        "algorithm": "PPO", "policy": "MlpPolicy", "device": "cpu", "num_envs": 1,
        "requested_timesteps": config.timesteps, "ppo": ppo_kwargs,
        "policy_kwargs": {"net_arch": network, "activation_fn": "Tanh", "ortho_init": True},
        "runtime": {
            "python": python_version(), "architecture": machine(), "torch_threads": torch.get_num_threads(),
            "packages": {
                name: version(name) for name in ("gymnasium", "stable-baselines3", "torch", "numpy")
            },
        },
    })

    checkpoint = output_dir / "model.zip"
    with (
        closing(Monitor(make_cartpole())) as env,
        (output_dir / "training-progress.jsonl").open("x", encoding="utf-8") as stream,
    ):
        model = PPO(
            "MlpPolicy", env, device="cpu", **ppo_kwargs,
            policy_kwargs={"net_arch": network, "activation_fn": torch.nn.Tanh, "ortho_init": True},
        )
        progress = TrainingProgress(stream)
        started = perf_counter()
        model.learn(total_timesteps=config.timesteps, callback=progress)
        seconds = perf_counter() - started
        model.save(checkpoint)

    summary = {
        "actual_timesteps": model.num_timesteps, "training_seconds": seconds,
        "steps_per_second": model.num_timesteps / seconds,
        "completed_episodes": progress.completed_episodes,
        "checkpoint": checkpoint_info(checkpoint),
    }
    write_json(output_dir / "training-summary.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for this run")
    parser.add_argument("--timesteps", type=int, default=50_000)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    print(json.dumps(train(TrainingConfig(timesteps=args.timesteps, seed=args.seed), args.output_dir), indent=2))


if __name__ == "__main__":
    main()
