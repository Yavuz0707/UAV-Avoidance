"""Reload a saved CartPole PPO model and compare it with seeded random actions."""

import argparse
from collections.abc import Iterable
from dataclasses import asdict
import json
from pathlib import Path
from zipfile import ZipFile

from numpy import ndarray
from stable_baselines3 import PPO
import torch

from .episode_stats import EpisodeResult, ReturnStatistics, summarize_returns
from .random_policy import evaluate_random_policy, run_episode
from .train_ppo import checkpoint_info, write_json


def _policy_report(episodes: tuple[EpisodeResult, ...], statistics: ReturnStatistics) -> dict:
    return {
        "episodes": [
            {**asdict(episode), "termination_reason": episode.termination_reason}
            for episode in episodes
        ],
        "return_statistics": asdict(statistics),
    }


def evaluate_saved_model(run_dir: Path, seeds: Iterable[int]) -> dict:
    """Verify a locally trained checkpoint and evaluate both policies on the same seeds."""
    held_out = tuple(seeds)
    if not held_out or any(type(seed) is not int or seed < 0 for seed in held_out):
        raise ValueError("evaluation requires nonnegative integer seeds")
    if len(set(held_out)) != len(held_out):
        raise ValueError("evaluation seeds must be unique")
    config = json.loads((run_dir / "configuration.json").read_text(encoding="utf-8"))
    if config["ppo"]["seed"] in held_out:
        raise ValueError("evaluation seeds must exclude the training seed")

    summary = json.loads((run_dir / "training-summary.json").read_text(encoding="utf-8"))
    checkpoint = run_dir / "model.zip"
    verified = checkpoint_info(checkpoint)
    if verified != summary["checkpoint"]:
        raise ValueError("saved checkpoint does not match its recorded size and SHA-256")
    with ZipFile(checkpoint) as archive:
        if archive.testzip() is not None:
            raise ValueError("saved checkpoint failed its ZIP integrity check")

    torch.set_num_threads(1)
    model = PPO.load(checkpoint, device="cpu")
    if model.num_timesteps != summary["actual_timesteps"]:
        raise ValueError("loaded checkpoint timestep count does not match the training summary")

    def select_action(observation: ndarray) -> int:
        action, _ = model.predict(observation, deterministic=True)
        return int(action.item())

    trained = tuple(run_episode(seed, select_action=select_action) for seed in held_out)
    random, random_statistics = evaluate_random_policy(held_out)
    return {
        "environment": "CartPole-v1", "seeds": list(held_out), "device": "cpu",
        "checkpoint": verified, "loaded_timesteps": model.num_timesteps,
        "ppo": _policy_report(trained, summarize_returns(trained)),
        "random": _policy_report(random, random_statistics),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True)
    parser.add_argument("--first-seed", type=int, default=10_000)
    parser.add_argument("--episodes", type=int, default=20)
    args = parser.parse_args()
    seeds = range(args.first_seed, args.first_seed + args.episodes)
    report = evaluate_saved_model(args.run_dir, seeds)
    write_json(args.run_dir / "evaluation.json", report)
    for name in ("ppo", "random"):
        print(f"{name}: {json.dumps(report[name]['return_statistics'])}")


if __name__ == "__main__":
    main()
