"""Offline v1/v2 equivalence for matched Task 13.7 validation probes."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import replace
from hashlib import sha256
import json
import math
import multiprocessing
from pathlib import Path
import runpy
import time

import numpy as np

from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
from uav_avoidance.environment_contract import RewardWeights, attitude
from uav_avoidance.functional_scenarios_v2 import catalog, generate

ROOT = Path(__file__).resolve().parents[1]
TUNING_LAYOUTS = range(200000, 200010)
REFERENCES = None


def run_reference(spec, mode, config):
    global REFERENCES
    if REFERENCES is None:
        REFERENCES = runpy.run_path(str(ROOT / "tests/task13-7-verification.py"))
    witness = REFERENCES["ValidationWitness"](spec, altitude_hold=True) if mode == "oracle" else None
    fixed = REFERENCES["_steer"](spec.layout.start, spec.layout.goal, 0.5)
    trace = sha256()
    positions = []
    observations, steps = [], []
    with UAVAvoidanceEnv(config) as env:
        observation, reset_info = env.reset(seed=spec.layout.seed, options={"layout_seed": spec.layout.seed})
        observations.append(observation[:36].copy())
        startup_retry = env.last_metrics.get("startup_retry")
        positions.append(env._tick.position)
        trace.update(repr(env._tick).encode())
        consume = env._tracker.consume

        def trace_batch(ticks, *, wall_s):
            for tick in ticks:
                positions.append(tick.position)
                trace.update(repr(tick).encode())
            return consume(ticks, wall_s=wall_s)

        env._tracker.consume = trace_batch
        max_twist_error = 0.0
        for _ in range(301):
            vx, vy, vz, _ = witness(env._tick.position) if witness else fixed
            _, _, yaw = attitude(env._tick.orientation)
            c, s = math.cos(yaw), math.sin(yaw)
            # Map the original body-frame witness through the Gym action entry
            # point. This reference-only config uses unit Z scaling and full slew.
            action = np.clip(np.array((2*(c*vx-s*vy), 2*(s*vx+c*vy), 2*vz), dtype=np.float32), -1, 1)
            observation, reward, terminated, truncated, info = env.step(action)
            if info.get("sim_fault"):
                raise RuntimeError(info["fault_reason"])
            assert env.observation_space.contains(observation)
            observations.append(observation[:36].copy())
            max_twist_error = max(max_twist_error, math.dist((vx, vy, vz), info["body_twist_m_s"]))
            steps.append((info["iteration"], info["simulation_time_ns"], info["proposed_action"],
                          info["applied_action"], reward, info["reward_terms"], terminated, truncated))
            if terminated or truncated:
                outcome = info["episode_outcome"]
                outcome.pop("decision_timing")
                return (np.asarray(positions), np.asarray(observations), steps, outcome, reset_info,
                        trace.hexdigest(), max_twist_error, startup_retry)
    raise RuntimeError("Reference exceeded the expected 30 s decision horizon")


def pair(case):
    family, seed, mode, plugin, fault_log = case
    spec = generate(family, "validation", seed)
    config = EnvironmentConfig(plugin, split="validation", families=(family,), slew_delta=2.0,
                               reward=RewardWeights(progress=2.0), retry_startup=True, fault_log=fault_log)
    v1 = run_reference(spec, mode, config)
    v2 = run_reference(spec, mode, replace(config, observation_version="v2"))
    delta = (float(np.max(np.linalg.norm(v1[0]-v2[0], axis=1)))
             if v1[0].shape == v2[0].shape else None)
    row = {
        "family": family, "layout_seed": seed, "probe": mode,
        "checked_poses": len(v1[0]), "decisions": len(v1[2]),
        "position_max_deviation_m": delta,
        "v1_prefix_equal": np.array_equal(v1[1], v2[1]),
        "steps_equal": v1[2] == v2[2],
        "outcome_equal": v1[3] == v2[3],
        "reset_equal": v1[4] == v2[4],
        "physics_ticks_equal": v1[5] == v2[5],
        "max_witness_command_error_m_s": max(v1[6], v2[6]),
        "startup_retries": [v1[7], v2[7]],
        "v1_terminal": v1[3]["terminal"], "v2_terminal": v2[3]["terminal"],
    }
    row["pass"] = delta == 0.0 and all(row[name] for name in
        ("v1_prefix_equal", "steps_equal", "outcome_equal", "reset_equal", "physics_ticks_equal"))
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plugin", type=Path, default=Path("/plugin.so"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=8)
    args = parser.parse_args()
    start = time.monotonic()
    faults = args.output.with_suffix(".faults.jsonl")
    cases = [(item["id"], seed, mode, args.plugin, faults)
             for seed in TUNING_LAYOUTS for item in catalog()["families"]
             for mode in ("oracle", "straight")]
    rows = []
    with args.output.open("x", encoding="utf-8"), ProcessPoolExecutor(
            max_workers=args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        futures = {pool.submit(pair, case): case for case in cases}
        for future in as_completed(futures):
            try:
                rows.append(future.result())
            except Exception as error:
                family, seed, mode, *_ = futures[future]
                rows.append({"family": family, "layout_seed": seed, "probe": mode, "pass": False,
                             "error": f"{type(error).__name__}: {error}"})
            if len(rows) % 12 == 0 or not rows[-1]["pass"]:
                print(f"{len(rows)}/{len(cases)}: {rows[-1].get('error', 'completed')}", flush=True)
    rows.sort(key=lambda row: (row["family"], row["layout_seed"], row["probe"]))
    counts = Counter((row["family"], row["probe"], row["v2_terminal"]["kind"])
                     for row in rows if row["pass"])
    for (family, mode, terminal), number in sorted(counts.items()):
        print(f"{family} {mode} {terminal}: {number}")
    passed = sum(row["pass"] for row in rows)
    elapsed = time.monotonic() - start
    args.output.write_text(json.dumps({"seconds": elapsed, "passed": passed, "pairs": rows},
                                     indent=2, allow_nan=False) + "\n", encoding="utf-8")
    print(f"{passed}/{len(cases)} pairs passed in {elapsed:.2f} s")
    return int(passed != len(cases))


if __name__ == "__main__":
    raise SystemExit(main())
