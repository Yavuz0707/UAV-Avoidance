"""Compare the original CartPole experiment with a recorded repeat batch."""

import argparse
import csv
from hashlib import file_digest
from io import BytesIO
import json
from pathlib import Path
from statistics import mean, pstdev
from zipfile import ZipFile

import torch


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def read_checkpoint(directory: Path, expected: dict) -> bytes:
    path = directory / "model.zip"
    with path.open("rb") as stream:
        digest = file_digest(stream, "sha256").hexdigest()
    if path.stat().st_size != expected["bytes"] or digest != expected["sha256"]:
        raise ValueError(f"Checkpoint size or SHA-256 mismatch in {directory}")
    with ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise ValueError(f"Checkpoint ZIP integrity failure in {directory}")
        return archive.read("policy.pth")


def read_training(directory: Path) -> tuple[dict, list[dict], bytes]:
    summary = read_json(directory / "training-summary.json")
    with (directory / "training-progress.jsonl").open(encoding="utf-8") as stream:
        # Elapsed times cannot be reproduced exactly and are reported separately.
        events = [{key: value for key, value in json.loads(line).items() if key != "elapsed_seconds"}
                  for line in stream]
    episodes = [event["return"] for event in events if event["event"] == "episode"]
    if len(episodes) != summary["completed_episodes"] or events[-1]["timestep"] != summary["actual_timesteps"]:
        raise ValueError(f"Training progress does not match the summary in {directory}")
    summary["mean_training_episode_return"] = mean(episodes)
    summary["mean_last_100_training_episode_return"] = mean(episodes[-100:])
    return summary, events, read_checkpoint(directory, summary["checkpoint"])


def same_policy_tensors(original: bytes, candidate: bytes) -> bool:
    original_state = torch.load(BytesIO(original), map_location="cpu", weights_only=True)
    candidate_state = torch.load(BytesIO(candidate), map_location="cpu", weights_only=True)
    return original_state.keys() == candidate_state.keys() and all(
        tensor.dtype == candidate_state[name].dtype and torch.equal(tensor, candidate_state[name])
        for name, tensor in original_state.items()
    )


def evaluation_metrics(evaluation: dict) -> dict:
    return {policy: evaluation[policy]["return_statistics"] for policy in ("ppo", "random")}


def compare(original: Path, batch: Path) -> dict:
    original_config = read_json(original / "configuration.json")
    original_summary, original_events, original_policy = read_training(original)
    original_evaluation = read_json(original / "evaluation.json")
    seeds = original_evaluation["seeds"]

    with (batch / "status.tsv").open(encoding="utf-8", newline="") as stream:
        statuses = list(csv.DictReader(stream, delimiter="\t"))
    if [row["seed"] for row in statuses] != ["42", "43", "44"]:
        raise ValueError("Expected recorded outcomes for training seeds 42, 43, and 44")

    runs = []
    for status in statuses:
        seed = int(status["seed"])
        row = {"seed": seed, "training_exit": int(status["training_exit"]),
               "evaluation_exit": int(status["evaluation_exit"]) if status["evaluation_exit"] != "skipped" else None}
        runs.append(row)
        if row["training_exit"] != 0:
            continue

        directory = batch / f"seed-{seed}"
        config = read_json(directory / "configuration.json")
        if config != {**original_config, "ppo": {**original_config["ppo"], "seed": seed}}:
            raise ValueError(f"Training configuration differs from the original for seed {seed}")
        summary, events, policy = read_training(directory)
        row.update(
            training=summary,
            training_events_match_original=events == original_events,
            checkpoint_bytes_match_original=summary["checkpoint"]["sha256"] == original_summary["checkpoint"]["sha256"],
            policy_tensors_match_original=same_policy_tensors(original_policy, policy),
        )
        if row["evaluation_exit"] != 0:
            continue

        evaluation = read_json(directory / "evaluation.json")
        if (evaluation["seeds"] != seeds or evaluation["checkpoint"] != summary["checkpoint"]
                or evaluation["loaded_timesteps"] != summary["actual_timesteps"]):
            raise ValueError(f"Evaluation metadata does not match the saved run for seed {seed}")
        for name in ("ppo", "random"):
            if [episode["seed"] for episode in evaluation[name]["episodes"]] != seeds:
                raise ValueError(f"{name} evaluated a different seed set for training seed {seed}")
        row.update(
            evaluation=evaluation_metrics(evaluation),
            ppo_episode_records_match_original=evaluation["ppo"]["episodes"] == original_evaluation["ppo"]["episodes"],
            random_episode_records_match_original=evaluation["random"]["episodes"] == original_evaluation["random"]["episodes"],
        )

    means = [row["evaluation"]["ppo"]["mean_return"] for row in runs if "evaluation" in row]
    return {
        "evaluation_seeds": seeds,
        "reference": {"seed": original_config["ppo"]["seed"], "training": original_summary,
                      "evaluation": evaluation_metrics(original_evaluation)},
        "runs": runs,
        "ppo_means_across_repeat_runs": {
            "evaluated_run_count": len(means),
            "mean": mean(means), "population_stddev": pstdev(means),
            "min": min(means), "max": max(means),
        } if means else {"evaluated_run_count": 0},
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--batch", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(compare(args.original, args.batch), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
