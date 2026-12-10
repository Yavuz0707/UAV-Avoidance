#!/usr/bin/env python3
"""Saved checkpoint diagnostics and the pre-registered S1 round-one runner."""

import argparse
import csv
from functools import partial
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time

from task13_9_checkpoint import append_row, checkpoints, read_rows, sync_directory, write_json
from task13_10_protocol import (
    DECISIONS, DIAGNOSTIC_CHECKPOINTS,
    TUNING_CHECKPOINTS, TUNING_SEEDS, WORKERS, configuration, round_plan, validation_seeds,
)

from task13_10_schedule import schedule


def smoke_runner():
    return runpy.run_path(str(Path(__file__).with_name("task13-9-ppo-smoke.py")))


def environment_options(config):
    from uav_avoidance.environment_contract import RewardWeights

    return {"reward": RewardWeights(**config["reward"]), "slew_delta": config["slew_delta"]}


def replay(source, output, scope, scale, steps, band, *, settings=None):
    output.mkdir(parents=True, exist_ok=True)
    seeds = validation_seeds(scope)
    evaluate = smoke_runner()["evaluate_group"]
    saved = {entry["decisions"]: entry for entry in checkpoints(source)}
    log = output / "validation.jsonl"
    existing = {row["decisions"]: row for row in read_rows(log)}
    for step in steps:
        trace = output / f"trace-{step:06d}.jsonl"
        if step in existing:
            row = existing[step]
            if (row["subset"] != scope or row["seeds"] != list(seeds)
                    or row["near_goal_multiplier"] != band or not trace.is_file()):
                raise ValueError("Saved evaluation does not match the selected protocol")
            continue
        if step not in saved:
            raise ValueError(f"Missing required checkpoint {step}")
        with tempfile.NamedTemporaryFile(dir=output, prefix=f".trace-{step:06d}-", delete=False) as handle:
            pending = Path(handle.name)
        row = evaluate(source, saved[step], WORKERS, scale=scale, seeds=seeds,
                       diagnostics_band=band,
                       environment_options=(settings or {}) | {"fault_log": output / "worker-faults.jsonl"},
                       trace_sink=partial(append_row, pending))
        trials = row["trials"]
        latency_count = sum(trial["diagnostics"]["latency_samples"] for trial in trials)
        latency = sum(trial["diagnostics"]["latency_sum_s"] for trial in trials)
        counts = row["counts"]
        row.update(
            subset=scope, seeds=list(seeds), near_goal_multiplier=band,
            mean_decision_latency_s=latency / latency_count if latency_count else None,
            violation_count=sum(counts.get(key, 0) for key in
                                ("physical_collision", "flight_boundary", "restricted_zone")),
        )
        pending.replace(trace)
        sync_directory(output)
        append_row(log, row)
        print(f"{scope} checkpoint={step} strict={row['strict_success']}/{len(seeds)} "
              f"violations={row['violation_count']} faults={row['faults']}", flush=True)


def run_one(args):
    config = configuration(args.config, args.round_number)
    if args.seed not in round_plan(args.round_number)["seeds"]:
        raise ValueError("Training seed is outside the registered round")
    settings = environment_options(config)
    source = args.output
    print(f"Opening replica {args.config}, seed {args.seed}", flush=True)
    source.mkdir(parents=True, exist_ok=True)
    train_config = argparse.Namespace(
        output=source, workers=WORKERS, decisions=DECISIONS, checkpoint_every=5000,
        scale=config["z_action_scale"], validation_workers=0,
        tuning={"configuration": config, "seed": args.seed},
        environment_options=settings,
        algorithm_options={"ent_coef": config["ent_coef"], "learning_rate": config["learning_rate"]},
        evaluation_seeds=TUNING_SEEDS,
    )
    log = source / "training-summary.json"
    summary = json.loads(log.read_text()) if log.is_file() else {}
    if not summary.get("complete") or summary["actual_decisions"] != DECISIONS:
        smoke_runner()["train"](train_config)
    replay(source, source, "tuning", config["z_action_scale"], TUNING_CHECKPOINTS, 2.0, settings=settings)
    write_json(source / "complete.json", {"configuration": args.config, "seed": args.seed,
                                          "completed_epoch_s": time.time()})


def export(args):
    output = args.output
    header = ("config", "seed", "checkpoint", "episodes", "faults", "violations", "strict_success",
              "mean_decision_latency_s", "replica_status", "training_infrastructure_faults",
              "validation_infrastructure_faults", "startup_retries", "startup_not_retried")
    rows = []
    plan = round_plan(args.round_number)
    for config in plan["configs"]:
        for seed in plan["seeds"]:
            source = output / config / f"seed-{seed}"
            journal = read_rows(source / "worker-faults.jsonl")
            state = next((name for name in ("complete", "failed_twice")
                          if (source / f"{name}.json").is_file()), "incomplete")
            training_faults = sum(row["stage"].startswith("vector_") and
                                  row.get("split") == "train"
                                  for row in journal)
            retry = sum(row["stage"] == "startup_retry" for row in journal)
            unused = sum(row["stage"] == "startup_not_retried" for row in journal)
            entries = read_rows(source / "validation.jsonl") or [{}]
            for entry in entries:
                rows.append((config, seed, entry.get("decisions"), entry.get("episodes"),
                             entry.get("faults"), entry.get("violation_count"), entry.get("strict_success"),
                             entry.get("mean_decision_latency_s"), state, training_faults,
                             entry.get("infrastructure_faults"), retry, unused))
    with (output / "tuning-observations.csv").open("w", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
    with (output / "tuning-observations.txt").open("w") as handle:
        print(" ".join(header), file=handle)
        for row in rows:
            print(" ".join(map(str, row)), file=handle)
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError as error:
        print(f"PNG unavailable ({error}). CSV and text tables were written.")
        return
    chart, axes = plt.subplots(2, 1, figsize=(9, 6), layout="constrained")
    for config in plan["configs"]:
        for seed in plan["seeds"]:
            points = [row for row in rows if row[:2] == (config, seed) and row[3]]
            label = f"{config} seed {seed}"
            for axis, index in zip(axes, (5, 6), strict=True):
                axis.plot([row[2] for row in points], [row[index] / row[3] for row in points],
                          marker="o", label=label)
    for axis, label in zip(axes, ("Violation fraction", "Strict success fraction"), strict=True):
        axis.set(ylabel=label, xlabel="Training decisions")
        axis.legend(ncol=3, fontsize=7)
    chart.savefig(output / "tuning-observations.png", dpi=150)


def run_schedule(args):
    def invoke(config, seed, output):
        with (output / "replica.log").open("ab") as log:
            return subprocess.run(
                [sys.executable, "-Bu", str(Path(__file__).resolve()), "one",
                 "--round", str(args.round_number), "--config", config, "--seed", str(seed),
                 "--output", str(output)], stdout=log, stderr=subprocess.STDOUT, check=False,
            ).returncode

    schedule(args.output, round_plan(args.round_number), invoke)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="phase", required=True)
    diagnostic = sub.add_parser("diagnose")
    diagnostic.add_argument("--saved", type=Path, required=True)
    diagnostic.add_argument("--output", type=Path, required=True)
    diagnostic.add_argument("--near-goal-multiplier", type=float, default=2.0)
    run = sub.add_parser("one")
    run.add_argument("--config", required=True)
    run.add_argument("--seed", type=int, required=True)
    run.add_argument("--output", type=Path, required=True)
    report = sub.add_parser("export")
    report.add_argument("--output", type=Path, required=True)
    launcher = sub.add_parser("schedule")
    launcher.add_argument("--output", type=Path, required=True)
    plan = sub.add_parser("plan")
    for command in (run, report, launcher, plan):
        command.add_argument("--round", dest="round_number", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    if args.phase == "diagnose":
        for option, scale in (("a", 1.0), ("b", 0.25)):
            replay(args.saved / f"ppo-{option}", args.output / option, "diagnostics",
                   scale, DIAGNOSTIC_CHECKPOINTS, args.near_goal_multiplier)
    elif args.phase == "one":
        run_one(args)
    elif args.phase == "export":
        export(args)
    elif args.phase == "schedule":
        run_schedule(args)
    else:
        print(json.dumps(round_plan(args.round_number)))


if __name__ == "__main__":
    main()
