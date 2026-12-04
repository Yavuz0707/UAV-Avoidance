"""Verify generic experiment evaluation against existing CartPole files."""

import argparse
from dataclasses import asdict
import json
from pathlib import Path

from benchmark_experiments.evaluation import compare_paired, summarize
from benchmark_experiments.records import EvaluationResult, ExperimentConfig, ExperimentRun, JsonObject, SeedManifest


def replay(directory: Path) -> dict:
    configuration, training, evaluation = (
        json.loads((directory / file).read_text(encoding="utf-8"))
        for file in ("configuration.json", "training-summary.json", "evaluation.json")
    )
    experiment_id = "cartpole-saved-comparison"
    trained_manifest = SeedManifest(training=(configuration["ppo"]["seed"],), test=tuple(evaluation["seeds"]))
    random_manifest = SeedManifest(test=tuple(evaluation["seeds"]))
    trained = ExperimentRun(
        "saved-ppo", ExperimentConfig(
            experiment_id=experiment_id, algorithm_id="ppo", benchmark_id=evaluation["environment"],
            seeds=trained_manifest, parameters=JsonObject(configuration["ppo"]),
        ),
        "completed", execution_seconds=training["training_seconds"],
        reproducibility=JsonObject({"runtime": configuration["runtime"], "checkpoint": evaluation["checkpoint"],
                                    "timing_scope": "training", "evaluation_device": evaluation["device"]}),
        evaluations=tuple(EvaluationResult("test", row["seed"], "completed", score=row["episode_return"])
                          for row in evaluation["ppo"]["episodes"]),
    )
    random = ExperimentRun(
        "saved-random", ExperimentConfig(
            experiment_id=experiment_id, algorithm_id="random", benchmark_id=evaluation["environment"],
            seeds=random_manifest,
        ),
        "completed", reproducibility=JsonObject({"evaluation_device": evaluation["device"]}),
        evaluations=tuple(EvaluationResult("test", row["seed"], "completed", score=row["episode_return"])
                          for row in evaluation["random"]["episodes"]),
    )
    runs = {"ppo": trained, "random": random}
    summaries = {name: summarize(run) for name, run in runs.items()}
    for name, run in runs.items():
        if ExperimentRun.from_json(run.to_json()) != run:
            raise ValueError(f"{name} did not round-trip")
        recorded = evaluation[name]["return_statistics"]
        scores = summaries[name].scores
        if scores is None or (scores.count, scores.mean, scores.population_stddev, scores.minimum, scores.maximum) != (
            recorded["episode_count"], recorded["mean_return"], recorded["stddev_return"],
            recorded["min_return"], recorded["max_return"],
        ):
            raise ValueError(f"{name} statistics differ from the saved CartPole evaluation")

    return {
        "runs": {name: json.loads(run.to_json()) for name, run in runs.items()},
        "summaries": {name: asdict(summary) for name, summary in summaries.items()},
        "paired": asdict(compare_paired(trained, random)),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("artifact_dir", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay(args.artifact_dir), indent=2, allow_nan=False))
