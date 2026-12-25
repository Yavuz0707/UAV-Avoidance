"""Run one untuned default APF episode on ten TUNING layouts per family."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict
import json
from multiprocessing import get_context
from pathlib import Path
from statistics import mean, median
from time import perf_counter, perf_counter_ns

from uav_avoidance.apf import APFPolicy
from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
from uav_avoidance.environment_contract import RewardWeights
from uav_avoidance.functional_scenarios_v2 import catalog


def run_episode(job):
    family, seed, fault_log, *options = job
    cfg = EnvironmentConfig(Path("/plugin.so"), split="validation", families=(family,),
                            environment_version="v3", observation_version="v2", z_action_scale=.25,
                            slew_delta=.5, reward=RewardWeights(progress=2.),
                            retry_startup=True, fault_log=fault_log)
    policy = APFPolicy(*options)
    decision_ns, step_ms, gazebo_ms = [], [], []
    with UAVAvoidanceEnv(cfg) as env:
        obs, _ = env.reset(seed=seed, options={"layout_seed": seed})
        startup_retry = env.last_metrics.get("startup_retry")
        for _ in range(300):
            start = perf_counter_ns()
            action = policy.action(obs, episode_seed=seed)
            decision_ns.append(perf_counter_ns() - start)
            start = perf_counter_ns()
            obs, _, terminated, truncated, info = env.step(action)
            step_ms.append((perf_counter_ns() - start) / 1e6)
            if info.get("sim_fault"):
                raise RuntimeError(info["fault_reason"])
            gazebo_ms.append(env.last_metrics["step_wall_s"] * 1000)
            if terminated or truncated:
                result = info["episode_outcome"]
                return dict(family=family, seed=seed, outcome=result["outcome"],
                            terminal=result["terminal"], decisions=len(decision_ns),
                            startup_retry=startup_retry, decision_ms=[ns/1e6 for ns in decision_ns],
                            step_ms=step_ms, gazebo_ms=gazebo_ms)
    raise RuntimeError("Episode exceeded 300 decisions")


def stats(values):
    return {"mean": mean(values), "median": median(values),
            "p95": sorted(values)[int(.95*(len(values)-1))]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    log = args.output.with_suffix(".faults.jsonl")
    families = [row["id"] for row in catalog()["families"]]
    jobs = [(family, seed, log) for seed in range(200000, 200010) for family in families]
    start = perf_counter()
    with args.output.open("x", encoding="utf-8", buffering=1) as stream:
        with ProcessPoolExecutor(max_workers=args.workers, mp_context=get_context("spawn")) as executor:
            rows = []
            for row in executor.map(run_episode, jobs):
                rows.append(row)
                stream.write(json.dumps(row, allow_nan=False)+"\n")
    elapsed = perf_counter()-start
    decisions = sum(row["decisions"] for row in rows)
    summary = {
        "config": asdict(APFPolicy().config), "workers": args.workers, "episodes": len(rows),
        "decisions": decisions, "wall_s": elapsed, "decisions_per_wall_s": decisions/elapsed,
        "simulated_seconds_per_wall_s": sum(row["terminal"]["time_ns"]-6_600_000_000
                                            for row in rows)/1e9/elapsed,
        "startup_retries": sum(bool(row["startup_retry"]) for row in rows),
        "outcomes_by_family": {family: dict(Counter(row["outcome"] for row in rows if row["family"] == family))
                               for family in families},
        "terminal_ids_by_family": {family: dict(Counter(row["terminal"]["identifier"] for row in rows
                                                       if row["family"] == family)) for family in families},
        "latency_ms": {key: stats([value for row in rows for value in row[key]])
                       for key in ("decision_ms", "step_ms", "gazebo_ms")},
    }
    args.output.with_suffix(".summary.json").write_text(json.dumps(summary, indent=2)+"\n")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
