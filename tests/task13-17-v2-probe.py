"""Run the four fresh-initialized observation v2 probe replicas in environment v2 or v3."""

import argparse
from collections import Counter
from pathlib import Path
import runpy
import subprocess
import sys

from task13_9_checkpoint import append_row, checkpoints, read_rows, write_json
from task13_10_schedule import schedule
from uav_avoidance.environment_contract import RewardWeights

FAMILIES = {"S2": "s2_narrow_passage", "S5": "s5_multiple_threat"}
SEEDS = (0, 1)
LAYOUTS = tuple(range(200000, 200050))
STOPS = (0, 50_000, 100_000)
WORKERS = 8
OUTPUT = Path("/evidence")
ESTIMATE_SECONDS = 3 * 3600
HISTORICAL = {("S2", 0): (11, 39), ("S2", 1): (33, 17),
              ("S5", 0): (3, 45), ("S5", 1): (0, 49)}
PPO = {"learning_rate": .0003, "n_epochs": 10, "gamma": .99, "gae_lambda": .95,
       "clip_range": .2, "ent_coef": 0., "vf_coef": .5, "max_grad_norm": .5}


def score(stats, stage, seed, stop):
    counts = stats["counts"]
    violations = {kind: counts.get(kind, 0) for kind in
                  ("physical_collision", "restricted_zone", "flight_boundary")}
    successes = stats["strict_success"]
    timeouts = counts.get("timeout", 0)
    valid = stats["valid"]
    complete = valid == len(LAYOUTS)
    baseline_successes, baseline_violations = HISTORICAL[stage, seed]
    final = stop == STOPS[-1]
    gate_components = {
        "absolute_success_floor": successes >= 25,
        "historical_success_floor": successes >= baseline_successes,
        "violation_ceiling": sum(violations.values()) <= baseline_violations,
    } if complete and final else None
    return {
        "complete_evaluation": complete,
        "violations": violations,
        "total_violations": sum(violations.values()),
        "timeouts": timeouts,
        "lower_boundary_share": stats["lower_boundary"] / valid if valid else None,
        "lower_boundary_share_of_boundary": (stats["lower_boundary"] / violations["flight_boundary"]
                                             if violations["flight_boundary"] else None),
        "collapse": 5 * successes <= valid if complete else None,
        "non_solving": 2 * timeouts >= valid if complete and final else None,
        "gate_components": gate_components,
        "gate_pass": all(gate_components.values()) if gate_components is not None else None,
    }


def run_replica(stage, seed, environment_version):
    folder = OUTPUT / stage / f"seed-{seed}"
    family = FAMILIES[stage]
    metadata = {"stage": stage, "training_seed": seed, "families": [family], "weights": [1.0],
                "stage_budget": STOPS[-1], "observation_version": "v2", "initialization": "fresh",
                "algorithm": PPO}
    runner = runpy.run_path(str(Path(__file__).with_name("task13-9-ppo-smoke.py")))
    log = folder / "validation.jsonl"
    fault_log = folder / "worker-faults.jsonl"
    frozen = {"families": (family,), "reward": RewardWeights(progress=2.0), "slew_delta": .5,
              "retry_startup": True, "observation_version": "v2",
              "startup_telemetry": folder / "startup-telemetry.jsonl"}
    if environment_version == "v3":
        metadata["environment_version"] = environment_version
        frozen["environment_version"] = environment_version
    for stop in STOPS:
        saved = checkpoints(folder)
        if not saved or saved[-1]["decisions"] < stop:
            phase = "initialize" if stop == 0 else "train"
            write_json(OUTPUT / "phase.json", {"stage": stage, "seed": seed, "phase": phase, "target": stop})
            print(f"{phase} {stage} seed {seed}, target {stop}", flush=True)
            runner["train"](argparse.Namespace(
                output=folder, workers=WORKERS, decisions=STOPS[-1], checkpoint_every=5000,
                segment_end=stop, scale=.25, validation_workers=0, curriculum=metadata,
                algorithm_options=PPO, evaluation_seeds=LAYOUTS,
                environment_options=frozen | {"family_weights": (1.0,)},
            ))
        target, = (row for row in checkpoints(folder) if row["decisions"] == stop)
        if any(row["decisions"] == stop and row["complete_evaluation"]
               and row["model_sha256"] == target["ppo"]["sha256"] for row in read_rows(log)):
            continue
        write_json(OUTPUT / "phase.json", {"stage": stage, "seed": seed, "phase": "evaluate", "target": stop})
        print(f"evaluate {stage} seed {seed}, checkpoint {stop}", flush=True)
        stats = runner["evaluate_group"](
            folder, target, WORKERS, family=family, scale=.25, seeds=LAYOUTS, diagnostics_band=2.0,
            environment_options=frozen | {"fault_log": fault_log},
        )
        if tuple(trial["seed"] for trial in stats["trials"]) != LAYOUTS:
            raise RuntimeError("Evaluation layout list does not match the protocol")
        assessed = score(stats, stage, seed, stop)
        append_row(log, stats | assessed | {"family": family, "stage": stage, "training_seed": seed,
                                           "subset": "TUNING", "model_sha256": target["ppo"]["sha256"],
                                           "environment_version": environment_version,
                                           "mode": "untrained_ppo" if stop == 0 else "ppo"})
        if not assessed["complete_evaluation"]:
            raise RuntimeError("A non-scored infrastructure fault left this evaluation incomplete")
    write_json(folder / "complete.json", metadata)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--environment-version", choices=("v2", "v3"), default="v2")
    parser.add_argument("--stage", choices=FAMILIES)
    parser.add_argument("--seed", choices=SEEDS, type=int)
    args = parser.parse_args()
    task = "13.20" if args.environment_version == "v3" else "13.17"
    if args.stage is not None:
        if args.seed is None:
            parser.error("--stage requires --seed")
        run_replica(args.stage, args.seed, args.environment_version)
        return
    if args.seed is not None:
        parser.error("--seed requires --stage")

    plan = {"configs": list(FAMILIES), "seeds": list(SEEDS), "estimate_s": ESTIMATE_SECONDS,
            "decisions_per_replica": STOPS[-1], "evaluation_checkpoints": list(STOPS),
            "validation_seeds": list(LAYOUTS), "workers": WORKERS, "observation_version": "v2",
            "fresh_initialization": True, "training_mix": "100% current family"}
    if args.environment_version == "v3":
        plan.update(environment_version="v3", nominal_start_altitude_m=.55, goal_altitude_m=.55,
                    planned_replicas=4, planned_training_decisions=400_000, planned_validation_episodes=600)
    print(f"Task {task} scheduler started", flush=True)

    def invoke(stage, seed, folder):
        with (folder / "replica.log").open("ab") as log:
            return subprocess.run([sys.executable, "-Bu", str(Path(__file__)), "--stage", stage,
                                   "--seed", str(seed), "--environment-version", args.environment_version],
                                  stdout=log, stderr=subprocess.STDOUT,
                                  check=False).returncode

    schedule(OUTPUT, plan, invoke)
    final_rows = []
    for stage in FAMILIES:
        for seed in SEEDS:
            folder = OUTPUT / stage / f"seed-{seed}"
            final = [row for row in read_rows(folder / "validation.jsonl")
                     if row["decisions"] == STOPS[-1] and row["complete_evaluation"]]
            last = {k: v for k, v in final[-1].items() if k != "trials"} if final else None
            status = "complete" if (folder / "complete.json").is_file() else "failed_twice"
            report = {"stage": stage, "seed": seed, "status": status, "final": last}
            if args.environment_version == "v3":
                curve = {row["decisions"]: {k: v for k, v in row.items() if k != "trials"}
                         for row in read_rows(folder / "validation.jsonl") if row["complete_evaluation"]}
                midpoint = curve.get(50_000)
                final_point = curve.get(100_000)
                delta = (final_point["strict_success"] - midpoint["strict_success"]
                         if midpoint is not None and final_point is not None else None)
                shapes = {-1: "decreased", 0: "flat", 1: "increased"}
                sign = (delta > 0) - (delta < 0) if delta is not None else None
                saved = checkpoints(folder)
                report.update(checkpoints=curve, strict_success_delta_50k_to_100k=delta,
                              curve_50k_to_100k=shapes.get(sign),
                              latest_checkpoint_decisions=saved[-1]["decisions"] if saved else 0,
                              logged_rollout_decisions=sum(row["rollout_decisions"]
                                                           for row in read_rows(folder / "rollouts.jsonl")))
            final_rows.append(report)
    summary = {"replicas": final_rows, "status": dict(Counter(row["status"] for row in final_rows))}
    if args.environment_version == "v3":
        summary["effort"] = {
            "planned_training_decisions": plan["planned_training_decisions"],
            "planned_validation_episodes": plan["planned_validation_episodes"],
            "checkpointed_decisions": sum(row["latest_checkpoint_decisions"] for row in final_rows),
            "logged_rollout_decisions_including_retries": sum(row["logged_rollout_decisions"] for row in final_rows),
            "scored_reference_and_validation_episodes": sum(
                point["valid"] for row in final_rows for point in row["checkpoints"].values()),
        }
    write_json(OUTPUT / "summary.json", summary)
    write_json(OUTPUT / "phase.json", {"phase": "finished"})
    print(f"Task {task} scheduling finished", flush=True)


if __name__ == "__main__":
    main()
