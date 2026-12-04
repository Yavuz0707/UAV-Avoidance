"""Import and compare saved CartPole runs without loading policies or environments."""

import argparse
import csv
from dataclasses import asdict, dataclass
from hashlib import file_digest
import json
from pathlib import Path
import re

from benchmark_experiments.evaluation import compare_paired, describe, summarize
from benchmark_experiments.records import EvaluationResult, ExperimentConfig, ExperimentRun, JsonObject, SeedManifest


_EXPERIMENT = "cartpole-saved-comparison"
_BENCHMARK = "CartPole-v1"


def _object(value: object, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be a JSON object")
    return value


def _read(directory: Path, filename: str) -> dict | None:
    try:
        return _object(json.loads((directory / filename).read_text(encoding="utf-8")), filename)
    except FileNotFoundError:
        return None


def _integer(value: object, label: str, minimum: int = 0) -> int:
    if type(value) is not int or value < minimum:
        raise ValueError(f"{label} must be an integer of at least {minimum}")
    return value


def _configuration_seed(configuration: dict) -> int:
    if configuration.get("environment") != _BENCHMARK or configuration.get("algorithm") != "PPO":
        raise ValueError("expected a CartPole-v1 PPO configuration")
    if configuration.get("device") != "cpu" or configuration.get("policy") != "MlpPolicy":
        raise ValueError("expected CPU MlpPolicy configuration")
    _integer(configuration.get("requested_timesteps"), "requested_timesteps", 1)
    _integer(configuration.get("max_episode_steps"), "max_episode_steps", 1)
    ppo = _object(configuration.get("ppo"), "PPO settings")
    n_steps = _integer(ppo.get("n_steps"), "n_steps", 2)
    batch_size = _integer(ppo.get("batch_size"), "batch_size", 2)
    _integer(ppo.get("n_epochs"), "n_epochs", 1)
    if n_steps % batch_size:
        raise ValueError("batch_size must divide n_steps")
    return _integer(ppo.get("seed"), "training seed")


def _checkpoint(directory: Path, training: dict, evaluation: dict) -> tuple[dict | None, bool | None]:
    declarations = []
    for source in (training, evaluation):
        if source.get("checkpoint") is None:
            continue
        record = _object(source["checkpoint"], "checkpoint")
        digest = record.get("sha256")
        if record.get("file") != "model.zip" or not isinstance(digest, str) or not re.fullmatch("[0-9a-f]{64}", digest):
            raise ValueError("invalid checkpoint filename or SHA-256")
        _integer(record.get("bytes"), "checkpoint bytes", 1)
        declarations.append(record)
    if not declarations:
        return None, None
    metadata = declarations[0]
    if any(record != metadata for record in declarations[1:]):
        raise ValueError("training and evaluation checkpoint metadata disagree")
    path = directory / "model.zip"
    try:
        with path.open("rb") as stream:
            digest = file_digest(stream, "sha256").hexdigest()
    except FileNotFoundError:
        return metadata, None
    if digest != metadata["sha256"] or path.stat().st_size != metadata["bytes"]:
        raise ValueError("checkpoint bytes do not match saved metadata")
    return metadata, True


def _outcomes(evaluation: dict, policy: str, max_steps: int | None) -> tuple[tuple[EvaluationResult, ...], list[dict]]:
    raw = _object(evaluation.get(policy, {}), policy).get("episodes", [])
    if not isinstance(raw, list):
        raise ValueError(f"{policy} episodes must be a list")
    results = []
    for item in raw:
        row = _object(item, "episode")
        length = row.get("episode_length")
        if length is not None:
            _integer(length, "episode_length", 1)
            if max_steps is not None and length > max_steps:
                raise ValueError("episode_length exceeds the configured limit")
        for flag in ("terminated", "truncated"):
            if row.get(flag) is not None and type(row[flag]) is not bool:
                raise ValueError(f"{flag} must be a boolean or null")
        status = row.get("status", "completed")
        if status == "completed" and row.get("terminated") is False and row.get("truncated") is False:
            raise ValueError("completed episode has neither end flag set")
        results.append(EvaluationResult(
            "test", _integer(row.get("seed"), "evaluation seed"), status,
            score=row.get("episode_return"), success=row.get("success"),
            execution_seconds=row.get("execution_seconds"), detail=row.get("termination_reason"),
        ))
    return tuple(results), raw


@dataclass(frozen=True, slots=True)
class ImportedRun:
    training_seed: int
    ppo: ExperimentRun
    random: ExperimentRun
    episode_records: JsonObject


def import_run(
    directory: Path, run_id: str, *, expected_seed: int | None = None,
    expected_test: tuple[int, ...] | None = None, training_exit: int = 0, evaluation_exit: int | None = 0,
) -> ImportedRun:
    """Convert saved reports. Missing files and measurements remain explicit."""
    config_file = _read(directory, "configuration.json")
    training_file = _read(directory, "training-summary.json")
    evaluation_file = _read(directory, "evaluation.json")
    configuration, training, evaluation = config_file or {}, training_file or {}, evaluation_file or {}
    seed = _configuration_seed(configuration) if config_file is not None else _integer(expected_seed, "training seed")
    if expected_seed is not None and seed != expected_seed:
        raise ValueError("training seed does not match the batch manifest")

    declared = evaluation.get("seeds")
    if declared is not None and not isinstance(declared, list):
        raise ValueError("evaluation seeds must be a list")
    test = tuple(declared) if declared is not None else expected_test or ()
    manifest = SeedManifest(training=(seed,), test=test)
    if expected_test is not None and set(test) != set(expected_test):
        raise ValueError("evaluation seed set does not match the original run")
    if evaluation_file is not None and (evaluation.get("environment"), evaluation.get("device")) != (_BENCHMARK, "cpu"):
        raise ValueError("evaluation must use CartPole-v1 on CPU")

    steps, loaded = training.get("actual_timesteps"), evaluation.get("loaded_timesteps")
    if steps is not None:
        _integer(steps, "actual_timesteps", 0 if training_exit else 1)
        requested = configuration.get("requested_timesteps")
        if training_exit == 0 and requested is not None and steps < requested:
            raise ValueError("actual_timesteps is below the requested training budget")
    if loaded is not None:
        _integer(loaded, "loaded_timesteps", 0 if training_exit else 1)
        if steps is not None and steps != loaded:
            raise ValueError("evaluation timestep count does not match training")
    throughput = training.get("steps_per_second")
    if throughput is not None and describe([throughput]).minimum <= 0:
        raise ValueError("steps_per_second must be positive")
    completed_episodes = training.get("completed_episodes")
    if completed_episodes is not None:
        _integer(completed_episodes, "completed_episodes")

    checkpoint, verified = _checkpoint(directory, training, evaluation)
    missing = [name for name, value in (
        ("configuration", config_file), ("training summary", training_file), ("evaluation", evaluation_file),
        ("actual timesteps", steps), ("loaded timesteps", loaded), ("recorded evaluation seeds", declared),
        ("checkpoint verification", verified),
    ) if value is None]
    maximum_steps = configuration.get("max_episode_steps")
    ppo_rows, raw_ppo = _outcomes(evaluation, "ppo", maximum_steps)
    random_rows, raw_random = _outcomes(evaluation, "random", maximum_steps)
    if len(ppo_rows) != len(test) or any(row.status != "completed" for row in ppo_rows):
        missing.append("complete PPO episode coverage")
    if training_exit != 0 or evaluation_exit not in (0, None):
        status, detail = "failed", f"training exit {training_exit}, evaluation exit {evaluation_exit}"
    elif missing or evaluation_exit is None:
        status, detail = "incomplete", ", ".join(missing) or "evaluation was skipped"
    else:
        status, detail = "completed", None

    ppo = ExperimentRun(
        run_id, ExperimentConfig(
            experiment_id=_EXPERIMENT, benchmark_id=_BENCHMARK, algorithm_id="ppo",
            seeds=manifest, parameters=JsonObject({k: v for k, v in configuration.items() if k != "runtime"}),
        ),
        status, execution_seconds=training.get("training_seconds"), evaluations=ppo_rows, detail=detail,
        reproducibility=JsonObject({
            "runtime": configuration.get("runtime"), "timing_scope": "training",
            "actual_timesteps": steps, "loaded_timesteps": loaded, "steps_per_second": throughput,
            "completed_training_episodes": completed_episodes,
            "checkpoint": checkpoint, "checkpoint_verified": verified,
            "training_exit": training_exit, "evaluation_exit": evaluation_exit,
        }),
    )
    random = ExperimentRun(
        f"{run_id}-random", ExperimentConfig(
            experiment_id=_EXPERIMENT, benchmark_id=_BENCHMARK, algorithm_id="random", seeds=SeedManifest(test=test),
        ),
        "completed" if random_rows and len(random_rows) == len(test)
        and all(row.status == "completed" for row in random_rows) else "incomplete",
        evaluations=random_rows,
        reproducibility=JsonObject({"evaluation_device": evaluation.get("device")}),
    )
    return ImportedRun(seed, ppo, random, JsonObject({"ppo": raw_ppo, "random": raw_random}))


def compare_runs(original: ImportedRun, repeats: list[ImportedRun]) -> dict:
    """Report all imports, counting each training seed and verified checkpoint once."""
    baseline = original.random
    baseline_records = original.episode_records.to_dict()["random"]
    reference_settings = original.ppo.configuration.parameters.to_dict()
    seen_run_ids, seen_seeds, seen_checkpoints = set(), set(), set()
    rows, costs, scores, paired_means = [], [], [], []
    for imported in (original, *repeats):
        run = imported.ppo
        if run.run_id in seen_run_ids:
            raise ValueError(f"duplicate run ID: {run.run_id}")
        seen_run_ids.add(run.run_id)
        seed = imported.training_seed
        settings = run.configuration.parameters.to_dict()
        if settings and reference_settings:
            expected = {**reference_settings, "ppo": {**reference_settings["ppo"], "seed": seed}}
            if settings != expected:
                raise ValueError(f"training configuration differs from the original for {run.run_id}")
        metadata = run.reproducibility.to_dict()
        checkpoint = metadata["checkpoint"]
        digest = checkpoint["sha256"] if checkpoint is not None and metadata["checkpoint_verified"] else None
        if digest is not None and digest in seen_checkpoints:
            role = "checkpoint_reuse"
        elif seed in seen_seeds:
            role = "same_seed_repeat"
        else:
            role = "independent"
            seen_seeds.add(seed)
        if digest is not None:
            seen_checkpoints.add(digest)

        summary = summarize(run)
        paired = compare_paired(run, baseline)
        raw = imported.episode_records.to_dict()
        rows.append({
            "role": role, "run": json.loads(run.to_json()), "summary": asdict(summary),
            "paired_against_original_random": asdict(paired),
            "saved_random_matches_baseline": (
                raw["random"] == baseline_records if raw["random"] else None
            ),
            "episode_records": raw,
        })
        if role == "independent":
            costs.append({
                "actual_timesteps": metadata["actual_timesteps"], "training_seconds": run.execution_seconds,
                "steps_per_second": metadata["steps_per_second"],
                "completed_training_episodes": metadata["completed_training_episodes"],
            })
            if summary.scores is not None:
                scores.append(summary.scores.mean)
            if paired.differences is not None:
                paired_means.append(paired.differences.mean)

    return {
        "runs": rows,
        "random_baseline": {"run": json.loads(baseline.to_json()), "summary": asdict(summarize(baseline)),
                            "episode_records": original.episode_records.to_dict()["random"]},
        "independent_training": {
            "run_count": len(costs), "evaluation_run_means": asdict(describe(scores)) if scores else None,
            "paired_difference_run_means": asdict(describe(paired_means)) if paired_means else None,
            "cost": {
                name: asdict(stats) if (stats := describe(row[name] for row in costs if row[name] is not None)) else None
                for name in ("actual_timesteps", "training_seconds", "steps_per_second", "completed_training_episodes")
            },
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--original", type=Path, required=True)
    parser.add_argument("--batch", type=Path, required=True)
    args = parser.parse_args()
    original = import_run(args.original, "original")
    manifest = original.ppo.configuration.seeds.test
    repeats = []
    with (args.batch / "status.tsv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            seed = _integer(int(row["seed"]), "batch seed")
            repeats.append(import_run(
                args.batch / f"seed-{seed}", f"batch-seed-{seed}", expected_seed=seed, expected_test=manifest,
                training_exit=int(row["training_exit"]),
                evaluation_exit=None if row["evaluation_exit"] == "skipped" else int(row["evaluation_exit"]),
            ))
    print(json.dumps(compare_runs(original, repeats), indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
