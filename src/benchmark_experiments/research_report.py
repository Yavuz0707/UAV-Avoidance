"""Consolidate saved CartPole and scalar potential reports without rerunning either."""

import argparse
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from hashlib import sha256
import json
from pathlib import Path
import sys

from .evaluation import compare_paired, describe, summarize
from .records import ExperimentRun, JsonObject, _check_text, _finite


@dataclass(frozen=True, slots=True)
class Measurement:
    """A scalar with an explicit quantity, unit, and comparison scope."""

    quantity: str
    unit: str
    scope: str
    value: float | None

    def __post_init__(self) -> None:
        for name in ("quantity", "unit", "scope"):
            _check_text(name, getattr(self, name))
        if self.value is not None:
            object.__setattr__(self, "value", _finite(self.value))


def comparable(left: Measurement, right: Measurement) -> bool:
    """Return whether the measurements describe the same quantity in the same scope."""
    return (left.quantity, left.unit, left.scope) == (right.quantity, right.unit, right.scope)


_COST = {
    "training_seconds": ("wall_time", "seconds"),
    "actual_timesteps": ("training_steps", "environment steps"),
    "steps_per_second": ("training_throughput", "environment steps per second"),
    "completed_training_episodes": ("completed_training_episodes", "episodes"),
}
_REPRO_FLAGS = (
    "training_events_match_original", "policy_tensors_match_original",
    "checkpoint_bytes_match_original", "ppo_episode_records_match_original",
    "random_episode_records_match_original",
)


def _object(value: object, name: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be a JSON object")
    return value


def _stats(values: Iterable[float | None]) -> dict | None:
    statistics = describe(value for value in values if value is not None)
    return asdict(statistics) if statistics is not None else None


def _reproduction_index(source: dict | None) -> dict:
    """Index saved repeat evidence by checkpoint digest, when available."""
    entries = {}
    if source is not None:
        for row in source["runs"]:
            checkpoint = (row.get("training") or {}).get("checkpoint")
            if checkpoint is not None:
                entries[checkpoint["sha256"]] = row
    return entries


def _cartpole(source: dict, reproduction: dict | None) -> tuple[dict, list[dict[str, Measurement]], Measurement]:
    baseline_source = _object(source["random_baseline"], "random baseline")
    baseline = ExperimentRun.from_json(json.dumps(baseline_source["run"]))
    if baseline.configuration.algorithm_id != "random":
        raise ValueError("expected the saved random-policy baseline")
    baseline_summary = summarize(baseline)
    scope = f"{baseline.configuration.experiment_id}/{baseline.configuration.benchmark_id}/test"
    baseline_return = Measurement(
        "mean_episode_return", "return points", scope,
        baseline_summary.scores.mean if baseline_summary.scores is not None else None,
    )

    evidence = _reproduction_index(reproduction)
    runs, measurements = [], []
    for row in source["runs"]:
        run = ExperimentRun.from_json(json.dumps(row["run"]))
        if run.configuration.algorithm_id != "ppo":
            raise ValueError("expected a saved PPO run")
        role = row["role"]
        if role not in ("independent", "same_seed_repeat", "checkpoint_reuse"):
            raise ValueError(f"unknown training run role: {role!r}")

        summary, paired = summarize(run), compare_paired(run, baseline)
        metadata = run.reproducibility.to_dict()
        checkpoint = metadata.get("checkpoint")
        repeat = evidence.get(checkpoint["sha256"]) if checkpoint is not None else None
        if repeat is not None and run.configuration.seeds.training != (repeat["seed"],):
            raise ValueError("reproducibility metadata disagrees with the training seed")

        costs = {"training_seconds": run.execution_seconds, **{key: metadata.get(key) for key in _COST if key != "training_seconds"}}
        measures = {
            key: Measurement(quantity, unit, f"{scope}/training", costs[key])
            for key, (quantity, unit) in _COST.items()
        }
        measures["evaluation_return"] = Measurement(
            "mean_episode_return", "return points", scope,
            summary.scores.mean if summary.scores is not None else None,
        )
        measurements.append(measures)
        runs.append({
            "role": role, "record": json.loads(run.to_json()),
            "episode_records": row.get("episode_records"),
            "saved_random_matches_baseline": row.get("saved_random_matches_baseline"),
            "evaluation": asdict(summary), "paired_against_random": asdict(paired),
            "measurements": {name: asdict(value) for name, value in measures.items()},
            "repeat_evidence": {name: repeat.get(name) for name in _REPRO_FLAGS} if repeat is not None else None,
        })

    independent = [(row, values) for row, values in zip(runs, measurements, strict=True) if row["role"] == "independent"]
    return {
        "kind": "learned_policy_evaluation",
        "runs": runs,
        "random_baseline": {
            "record": json.loads(baseline.to_json()), "evaluation": asdict(baseline_summary),
            "episode_records": baseline_source.get("episode_records"), "measurement": asdict(baseline_return),
        },
        "independent_training": {
            "run_count": len(independent),
            "cost": {name: _stats(values[name].value for _, values in independent) for name in _COST},
            "evaluation_run_means": _stats(values["evaluation_return"].value for _, values in independent),
            "paired_difference_run_means": _stats(
                differences["mean"] if (differences := row["paired_against_random"]["differences"]) else None
                for row, _ in independent
            ),
        },
        "limitations": [
            "Stock CartPole return is capped at 500 by the evaluation horizon.",
            "Independent-run statistics are descriptive and conditional on the saved seeds.",
            "Success rates require explicit success labels.",
        ],
    }, measurements, baseline_return


def _without_timing(diagnostics: dict) -> dict:
    return {
        **diagnostics,
        "fields": {
            name: {key: value for key, value in field.items() if key != "execution_seconds"}
            for name, field in diagnostics["fields"].items()
        },
    }


def _diagnostics(source: dict, replay: dict | None) -> tuple[dict, list[dict[str, Measurement]]]:
    version = source.get("schema_version")
    if type(version) is not int or version != 1:
        raise ValueError("unsupported scalar diagnostics schema version")
    fields, measurements = {}, []
    for name, value in _object(source.get("fields"), "diagnostics fields").items():
        field = _object(value, f"field {name}")
        scope = f"scalar_interval/{name}"
        measures = {
            "execution_seconds": Measurement("wall_time", "seconds", scope, field.get("execution_seconds")),
            "max_gradient_error": Measurement(
                "maximum_absolute_derivative_error", "potential units per x unit", scope,
                field.get("max_gradient_error"),
            ),
        }
        fields[name] = {"diagnostics": field, "measurements": {key: asdict(m) for key, m in measures.items()}}
        measurements.append(measures)
    return {
        "kind": "mathematical_function_diagnostics", "runtime": source.get("runtime"), "fields": fields,
        "numerical_replay_matches": _without_timing(source) == _without_timing(replay) if replay is not None else None,
        "replay_excludes": ["execution_seconds"],
        "limitations": [
            "Finite grids can miss off-grid or narrow features.",
            "Stationarity and flat bands depend on numeric tolerances.",
            "Derivative errors refer to the named analytic functions and grid settings.",
        ],
    }, measurements


def _comparison(left: Measurement, right: Measurement) -> dict:
    return {"left": asdict(left), "right": asdict(right), "comparable": comparable(left, right)}


def build_report(
    cartpole: dict, diagnostics: dict, *, ppo_reproducibility: dict | None = None,
    diagnostics_replay: dict | None = None,
) -> dict:
    """Normalize existing evidence and attach a comparison scope to each scalar."""
    policy, training, baseline = _cartpole(cartpole, ppo_reproducibility)
    diagnostic_report, fields = _diagnostics(diagnostics, diagnostics_replay)
    comparisons = {"ppo_random_return": [_comparison(row["evaluation_return"], baseline) for row in training]}
    comparisons["cross_study"] = [
        item
        for row in training
        for field in fields
        for item in (
            _comparison(row["evaluation_return"], field["max_gradient_error"]),
            _comparison(row["training_seconds"], field["execution_seconds"]),
        )
    ]
    # Check the JSON representation and detach the report from mutable inputs.
    return JsonObject({
        "schema_version": 1, "cartpole": policy, "scalar_diagnostics": diagnostic_report,
        "comparability": comparisons,
        "interpretation": "Each study supports conclusions within its own task and measurement scope.",
    }).to_dict()


def _read(path: Path) -> tuple[dict, dict]:
    content = path.read_bytes()
    return _object(json.loads(content), path.name), {"file": path.name, "sha256": sha256(content).hexdigest()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cartpole", type=Path, required=True)
    parser.add_argument("--diagnostics", type=Path, required=True)
    parser.add_argument("--ppo-reproducibility", type=Path)
    parser.add_argument("--diagnostics-replay-stdin", action="store_true")
    args = parser.parse_args()
    cartpole, cartpole_source = _read(args.cartpole)
    diagnostics, diagnostics_source = _read(args.diagnostics)
    repetition, repeat_source = _read(args.ppo_reproducibility) if args.ppo_reproducibility else (None, None)
    replay = _object(json.load(sys.stdin), "diagnostics replay") if args.diagnostics_replay_stdin else None
    report = build_report(cartpole, diagnostics, ppo_reproducibility=repetition, diagnostics_replay=replay)
    report["sources"] = {"cartpole": cartpole_source, "diagnostics": diagnostics_source, "ppo_reproducibility": repeat_source}
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
