#!/usr/bin/env python3
"""Run the frozen PPO curriculum and its independent X1 branch."""

import argparse
import json
from pathlib import Path
import runpy
import subprocess
import sys

from task13_9_checkpoint import append_row, checkpoints, read_rows, write_json
from task13_10_schedule import schedule
from uav_avoidance.environment_contract import RewardWeights

HISTORY = ("s1_static", "s2_narrow_passage", "s3_encounter", "s4_side_crossing", "s5_multiple_threat")
CHAIN = ("S2", "S3", "S4", "S5")
SEEDS = tuple(range(5))
LAYOUTS = tuple(range(200000, 200020))
STARTS = Path("/workspace/frozen-c2")
OUTPUT = Path("/evidence")
WORKERS = 8
STAGE_BUDGET = {stage: 100_000 for stage in CHAIN} | {"X1": 50_000}
PLAN_SECONDS = 17 * 3600


def families(stage):
    return (HISTORY[0], "x1_restricted_zone") if stage == "X1" else HISTORY[:CHAIN.index(stage) + 2]


def training_mix(stage):
    seen = families(stage)
    return seen, (0.5 / (len(seen) - 1),) * (len(seen) - 1) + (0.5,)


def prior_stage(stage):
    index = CHAIN.index(stage) if stage in CHAIN else 0
    return CHAIN[index - 1] if index else None


def final_entry(folder, step):
    entry, = (row for row in checkpoints(folder) if row["decisions"] == step)
    return entry


def run_stage(stage, seed, predecessor=None):
    folder = OUTPUT / stage / f"seed-{seed}"
    previous = prior_stage(stage)
    source = predecessor
    if source is None:
        source = OUTPUT / previous / f"seed-{seed}" if previous else STARTS / f"seed-{seed}"
    entry = final_entry(source, STAGE_BUDGET[previous] if previous else 150_000)
    names, weights = training_mix(stage)
    metadata = {"stage": stage, "training_seed": seed, "families": names, "weights": weights,
                "stage_budget": STAGE_BUDGET[stage], "source_sha256": entry["ppo"]["sha256"]}
    # JSON canonicalization keeps tuples and their on-disk representation equal on resume.
    metadata = json.loads(json.dumps(metadata))
    runner = runpy.run_path(str(Path(__file__).with_name("task13-9-ppo-smoke.py")))
    log = folder / "validation.jsonl"
    training_log = folder / "worker-faults.jsonl"
    frozen = {"reward": RewardWeights(progress=2.0), "slew_delta": 0.5, "retry_startup": True,
              "startup_telemetry": folder / "startup-telemetry.jsonl"}
    print(f"Opening {stage} seed {seed} from {source}; mix={metadata['weights']}", flush=True)
    for stop in range(50_000, STAGE_BUDGET[stage] + 1, 50_000):
        saved = checkpoints(folder)
        if not saved or saved[-1]["decisions"] < stop:
            runner["train"](argparse.Namespace(
                output=folder, workers=WORKERS, decisions=STAGE_BUDGET[stage], checkpoint_every=5000,
                segment_end=stop, scale=.25, validation_workers=0, curriculum=metadata,
                initial_checkpoint=(source, entry), evaluation_seeds=LAYOUTS,
                environment_options=frozen | {"families": names, "family_weights": weights},
            ))
        target = final_entry(folder, stop)
        seen = {(row["decisions"], row["family"]) for row in read_rows(log)}
        for family in families(stage):
            if (stop, family) in seen:
                continue
            stats = runner["evaluate_group"](
                folder, target, WORKERS, family=family, scale=.25, seeds=LAYOUTS, diagnostics_band=2.0,
                environment_options=frozen | {"fault_log": training_log})
            assert [trial["seed"] for trial in stats["trials"]] == list(LAYOUTS)
            assessed = family == families(stage)[-1] and stop == STAGE_BUDGET[stage]
            timeouts = stats["counts"].get("timeout", 0)
            non_solving = (2 * timeouts >= stats["valid"]) if assessed and stats["valid"] else None
            append_row(log, stats | {"family": family, "stage": stage, "training_seed": seed,
                                     "subset": "TUNING", "non_solving": non_solving,
                                     "model_sha256": target["ppo"]["sha256"]})
    write_json(folder / "complete.json", metadata)


def run():
    plan = {"configs": list(STAGE_BUDGET), "seeds": list(SEEDS), "estimate_s": PLAN_SECONDS,
            "stage_budgets": STAGE_BUDGET, "validation_seeds": list(LAYOUTS)}
    jobs = [(stage, seed) for seed in SEEDS for stage in CHAIN]
    jobs += [("X1", seed) for seed in SEEDS]
    print("Task 13.12 scheduler started", flush=True)

    def invoke(stage, seed, folder):
        with (folder / "replica.log").open("ab") as log:
            return subprocess.run([sys.executable, "-Bu", str(Path(__file__)), "--stage", stage,
                                   "--seed", str(seed)], stdout=log, stderr=subprocess.STDOUT,
                                  check=False).returncode

    def prerequisite(stage, seed):
        previous = prior_stage(stage)
        return OUTPUT / previous / f"seed-{seed}" / "complete.json" if previous else None

    schedule(OUTPUT, plan, invoke, jobs=jobs, prerequisite=prerequisite)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=STAGE_BUDGET)
    parser.add_argument("--seed", choices=SEEDS, type=int)
    parser.add_argument("--predecessor", type=Path)
    args = parser.parse_args()
    if args.stage:
        run_stage(args.stage, args.seed, args.predecessor)
    else:
        run()
