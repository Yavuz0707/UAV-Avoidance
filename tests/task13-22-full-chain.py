"""Run the approved fixed-budget v3 PPO chain and its separate X1 branch."""

import argparse
from functools import partial
from pathlib import Path
import runpy
import subprocess
import sys
from uuid import uuid4

from task13_9_checkpoint import append_row, checkpoints, read_rows, write_json
from task13_10_schedule import schedule
from uav_avoidance.environment_contract import RewardWeights

HISTORY = ("s1_static", "s2_narrow_passage", "s3_encounter", "s4_side_crossing", "s5_multiple_threat")
CHAIN = ("S1", "S2", "S3", "S4", "S5")
SEEDS = tuple(range(5))
LAYOUTS = tuple(range(200000, 200020))
OUTPUT = Path("/evidence")
BUDGETS = {"S1": 150_000, "S2": 100_000, "S3": 100_000, "S4": 100_000, "S5": 150_000, "X1": 50_000}
PPO = {"learning_rate": .0003, "n_epochs": 10, "gamma": .99, "gae_lambda": .95,
       "clip_range": .2, "ent_coef": 0., "vf_coef": .5, "max_grad_norm": .5}
PLANNING_SECONDS = 22 * 3600
P02_BUDGETS = BUDGETS | {"S2": 150_000}
P02_PLANNING_SECONDS = 23 * 3600
FROZEN_SOLVES = {"S1": 5, "S2": 1, "S3": 5, "S4": 5, "S5": 0}


def families(stage):
    return (HISTORY[0], "x1_restricted_zone") if stage == "X1" else HISTORY[:CHAIN.index(stage)+1]


def weights(names):
    if len(names) == 1:
        return [1.0]
    return [.5/(len(names)-1)]*(len(names)-1)+[.5]


def predecessor(stage):
    if stage == "X1":
        return "S1"
    return CHAIN[CHAIN.index(stage)-1] if stage != "S1" else None


def stops(stage, *, p02=False):
    if p02:
        return sorted({50_000, P02_BUDGETS[stage]})
    return list(range(50_000, BUDGETS[stage]+1, 50_000))


def entry_at(folder, step):
    entry, = (row for row in checkpoints(folder) if row["decisions"] == step)
    return entry


def run_stage(stage, seed, *, p02=False):
    budgets = P02_BUDGETS if p02 else BUDGETS
    evaluation_steps = stops(stage, p02=p02)
    folder = OUTPUT / stage / f"seed-{seed}"
    names = families(stage)
    prior = predecessor(stage)
    source = OUTPUT / prior / f"seed-{seed}" if prior is not None else None
    initial = (source, entry_at(source, budgets[prior])) if source is not None else None
    metadata = {"stage": stage, "training_seed": seed, "families": list(names), "weights": weights(names),
                "stage_budget": budgets[stage], "observation_version": "v2", "environment_version": "v3",
                "initialization": "fresh" if initial is None else "continuation",
                "source_sha256": initial[1]["ppo"]["sha256"] if initial else None,
                "evaluation_checkpoints": evaluation_steps, "algorithm": PPO}
    if p02:
        metadata["chain"] = "P02 chain"
    runner = runpy.run_path(str(Path(__file__).with_name("task13-9-ppo-smoke.py")))
    fault_log = folder / "worker-faults.jsonl"
    validation = folder / "validation.jsonl"
    frozen = {"reward": RewardWeights(progress=2.0), "slew_delta": .5, "retry_startup": True,
              "observation_version": "v2", "environment_version": "v3",
              "startup_telemetry": folder / "startup-telemetry.jsonl"}
    for stop in evaluation_steps:
        saved = checkpoints(folder)
        if not saved or saved[-1]["decisions"] < stop:
            phase = {"stage": stage, "seed": seed, "phase": "train", "target": stop}
            write_json(OUTPUT / "phase.json", phase)
            print(f"train {stage} seed {seed} to {stop}, weights={metadata['weights']}", flush=True)
            runner["train"](argparse.Namespace(
                output=folder, workers=8, decisions=budgets[stage], checkpoint_every=5000,
                segment_end=stop, scale=.25, validation_workers=0, curriculum=metadata,
                algorithm_options=PPO, initial_checkpoint=initial, evaluation_seeds=LAYOUTS,
                environment_options=frozen | {"families": names, "family_weights": tuple(metadata["weights"])},
            ))
        target = entry_at(folder, stop)
        for family in names:
            if any(row["decisions"] == stop and row["family"] == family and row["complete_evaluation"]
                   and row["model_sha256"] == target["ppo"]["sha256"] for row in read_rows(validation)):
                continue
            write_json(OUTPUT / "phase.json",
                       {"stage": stage, "seed": seed, "phase": "evaluate", "target": stop, "family": family})
            print(f"evaluate {stage} seed {seed} at {stop} on {family}", flush=True)
            trace = folder / f"trace-{stop:06d}-{family}-{uuid4().hex}.jsonl"
            stats = runner["evaluate_group"](
                folder, target, 8, family=family, scale=.25, seeds=LAYOUTS, diagnostics_band=2.0,
                environment_options=frozen | {"fault_log": fault_log, "trace_positions": True},
                trace_sink=partial(append_row, trace),
                fault_limit=.005 if p02 else 1.0,
            )
            if tuple(row["seed"] for row in stats["trials"]) != LAYOUTS:
                raise RuntimeError("Unexpected evaluation layouts")
            valid = stats["valid"]
            complete = valid == len(LAYOUTS) and stats["faults"] == 0
            final = stop == budgets[stage]
            counts = stats["counts"]
            violations = {kind: counts.get(kind, 0) for kind in
                          ("physical_collision", "restricted_zone", "flight_boundary")}
            append_row(validation, stats | {
                "family": family, "stage": stage, "training_seed": seed, "subset": "TUNING",
                "layout_seeds": list(LAYOUTS), "complete_evaluation": complete,
                "model_sha256": target["ppo"]["sha256"], "trace_file": trace.name,
                "environment_version": "v3", "violations": violations,
                "lower_boundary_share": stats["lower_boundary"]/valid if valid else None,
                "collapse": 5*stats["strict_success"] <= valid if complete and final else None,
                "non_solving": 2*counts.get("timeout", 0) >= valid if complete and final and family == names[-1] else None,
            })
            if not complete:
                raise RuntimeError("Infrastructure fault left a TUNING group incomplete")
    write_json(folder / "complete.json", metadata)


def plan(*, p02=False):
    budgets = P02_BUDGETS if p02 else BUDGETS
    data = {"configs": list(budgets), "seeds": list(SEEDS),
            "estimate_s": P02_PLANNING_SECONDS if p02 else PLANNING_SECONDS,
            "stage_budgets": budgets, "validation_seeds": list(LAYOUTS), "workers": 8,
            "environment_version": "v3", "observation_version": "v2",
            "planned_decisions": sum(budgets.values()) * len(SEEDS),
            "planned_validation_groups": sum(
                len(families(stage)) * len(stops(stage, p02=p02)) for stage in budgets) * len(SEEDS),
            "stages": {stage: {"families": list(families(stage)), "weights": weights(families(stage)),
                               "evaluation_checkpoints": stops(stage, p02=p02)} for stage in budgets}}
    if p02:
        data.update(chain="P02 chain", planned_scored_tuning=data["planned_validation_groups"]*len(LAYOUTS),
                    solve_threshold=10, frozen_chain_solves=FROZEN_SOLVES)
    return data


def p02_designation(stages):
    """Apply the registered rule to own-stage TUNING endpoints only."""
    solves = dict.fromkeys(CHAIN, 0)
    unavailable = []
    recorded = {(row["stage"], row["seed"]): row for row in stages}
    for stage in CHAIN:
        for seed in SEEDS:
            row = recorded.get((stage, seed), {})
            endpoints = [
                result for result in row.get("evaluations", [])
                if result["family"] == families(stage)[-1]
                and result["decisions"] == P02_BUDGETS[stage]
                and result["subset"] == "TUNING"
                and result["complete_evaluation"]
                and result["valid"] == len(LAYOUTS)
                and result["layout_seeds"] == list(LAYOUTS)
            ]
            if row.get("status") != "complete" or len(endpoints) != 1:
                unavailable.append({"stage": stage, "seed": seed})
                continue
            solves[stage] += int(endpoints[0]["strict_success"] >= 10)
    s2_s5_improved = solves["S2"] + solves["S5"] > FROZEN_SOLVES["S2"] + FROZEN_SOLVES["S5"]
    s1_s3_s4_retained = all(solves[stage] >= FROZEN_SOLVES[stage] for stage in ("S1", "S3", "S4"))
    eligible = not unavailable and s2_s5_improved and s1_s3_s4_retained
    return {"main_ppo": "P02 chain" if eligible else "frozen chain",
            "frozen_chain_solves": FROZEN_SOLVES, "p02_chain_solves": solves, "unavailable": unavailable,
            "s2_s5_improved": s2_s5_improved if not unavailable else None,
            "s1_s3_s4_retained": s1_s3_s4_retained if not unavailable else None,
            "sealed_test_dispatched": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--p02-chain", action="store_true", help="Use the Task 15.4 registered schedule")
    parser.add_argument("--stage", choices=BUDGETS)
    parser.add_argument("--seed", type=int, choices=SEEDS)
    args = parser.parse_args()
    if (args.stage is None) != (args.seed is None):
        parser.error("--stage and --seed must be supplied together")
    if args.stage is not None:
        run_stage(args.stage, args.seed, p02=args.p02_chain)
        return

    def invoke(stage, seed, folder):
        with (folder / "replica.log").open("ab") as log:
            command = [sys.executable, "-Bu", str(Path(__file__)), "--stage", stage, "--seed", str(seed)]
            if args.p02_chain:
                command.append("--p02-chain")
            return subprocess.run(command, stdout=log, stderr=subprocess.STDOUT, check=False).returncode

    def prerequisite(stage, seed):
        prior = predecessor(stage)
        return OUTPUT / prior / f"seed-{seed}" / "complete.json" if prior else None

    jobs = [(stage, seed) for seed in SEEDS for stage in CHAIN] + [("X1", seed) for seed in SEEDS]
    task = "Task 15.4 P02 chain" if args.p02_chain else "Task 13.22"
    print(f"{task} scheduler started", flush=True)
    schedule(OUTPUT, plan(p02=args.p02_chain), invoke, jobs=jobs, prerequisite=prerequisite)
    rows = []
    for stage, seed in jobs:
        folder = OUTPUT / stage / f"seed-{seed}"
        status = next((label for label in ("complete", "failed_twice", "blocked")
                       if (folder / f"{label}.json").is_file()), "incomplete")
        results = [{k: v for k, v in row.items() if k != "trials"}
                   for row in read_rows(folder / "validation.jsonl")]
        rows.append({"stage": stage, "seed": seed, "status": status, "evaluations": results})
    result = {"stages": rows}
    if args.p02_chain:
        result.update(chain="P02 chain", designation=p02_designation(rows))
    write_json(OUTPUT / "summary.json", result)
    write_json(OUTPUT / "phase.json", {"phase": "finished"})
    print(f"{task} scheduler finished", flush=True)


if __name__ == "__main__":
    main()
