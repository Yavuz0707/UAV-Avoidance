"""Offline paired checks of environment v3 using only TUNING layouts."""

import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from hashlib import sha256
import json
import math
import multiprocessing
from pathlib import Path
import pickle
import runpy
import time

import numpy as np

from task13_9_checkpoint import checkpoints, verified
from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
from uav_avoidance.environment_contract import RewardWeights
from uav_avoidance.functional_scenarios_v2 import catalog

FAMILIES = {"S2": "s2_narrow_passage", "S5": "s5_multiple_threat"}
PROBE = Path("results/task13-17-v2-probe")
PREVIOUS_REFERENCES = Path("results/task13-18-altitude/references.jsonl")
PLUGIN = Path("/plugin.so")
MODELS = {}
REFERENCES = None
PAST_REFERENCES = None


def model_for(stage, seed):
    if (stage, seed) not in MODELS:
        from stable_baselines3 import PPO
        import torch

        torch.set_num_threads(1)
        folder = PROBE / stage / f"seed-{seed}"
        saved, = (row for row in checkpoints(folder) if row["decisions"] == 100_000)
        scored, = (row for line in (folder / "validation.jsonl").read_text().splitlines()
                   if (row := json.loads(line))["decisions"] == 100_000 and row["complete_evaluation"])
        assert saved["ppo"]["sha256"] == scored["model_sha256"]
        model = PPO.load(verified(folder, saved, "ppo"), device="cpu")
        assert model.num_timesteps == 100_000 and model.observation_space.shape == (42,)
        with verified(folder, saved, "vecnormalize").open("rb") as stream:
            normalizer = pickle.load(stream)
        normalizer.training = False
        normalizer.norm_reward = False
        prior = {row["seed"]: row["outcome"] for row in scored["trials"]}
        MODELS[stage, seed] = model, normalizer, prior, saved["ppo"]["sha256"]
    return MODELS[stage, seed]


def config_for(family, version, faults, *, prefetch=False):
    return EnvironmentConfig(PLUGIN, split="validation", families=(family,), environment_version=version,
                             observation_version="v2", retry_startup=True, z_action_scale=.25,
                             reward=RewardWeights(progress=2.0), fault_log=faults, prefetch=prefetch)


def outcome_row(env, outcome, retry):
    return {"outcome": outcome["outcome"], "terminal": outcome["terminal"],
            "strict_success": outcome["safe_success_strict"], "decisions": outcome["decisions"],
            "elapsed_ns": outcome["time_to_terminal_ns"], "goal_altitude_m": env.layout.goal[2],
            "hover_altitude_m": env._session.detector_hover.position[2],
            "startup_retry": retry}


def run_policy(case, faults):
    _, stage, seed, layout_seed, version = case
    family = FAMILIES[stage]
    model, norm, prior, digest = model_for(stage, seed)
    with UAVAvoidanceEnv(config_for(family, version, faults)) as env:
        obs, _ = env.reset(seed=layout_seed, options={"layout_seed": layout_seed})
        retry = env.last_metrics.get("startup_retry")
        for _ in range(301):
            action, _ = model.predict(norm.normalize_obs(obs), deterministic=True)
            obs, _, terminated, truncated, info = env.step(action)
            if info.get("sim_fault"):
                raise RuntimeError(info["fault_reason"])
            if terminated or truncated:
                return outcome_row(env, info["episode_outcome"], retry) | {
                    "kind": "policy", "stage": stage, "seed": seed, "layout_seed": layout_seed,
                    "family": family, "environment_version": version, "saved_v2_outcome": prior[layout_seed],
                    "model_sha256": digest}
    raise RuntimeError("No terminal event within the maximum episode length")


def run_reference(case, faults):
    global REFERENCES, PAST_REFERENCES
    _, family, layout_seed, mode = case
    if REFERENCES is None:
        REFERENCES = runpy.run_path("tests/task13-7-verification.py")
        PAST_REFERENCES = {}
        with PREVIOUS_REFERENCES.open() as stream:
            for line in stream:
                record = json.loads(line)
                if record.get("altitude") == .55 and 200000 <= record["seed"] < 200010:
                    PAST_REFERENCES[record["family"], record["seed"], record["mode"]] = record
    assert len(PAST_REFERENCES) == 120
    prior = PAST_REFERENCES[family, layout_seed, mode]
    with UAVAvoidanceEnv(config_for(family, "v3", faults)) as env:
        opts = {"layout_seed": layout_seed}
        env.reset(seed=layout_seed, options=opts)
        retry = env.last_metrics.get("startup_retry")
        spec = env._make_spec((family, "validation", layout_seed))
        tracker = env._tracker
        witness = REFERENCES["ValidationWitness"](spec, altitude_hold=True) if mode == "oracle" else None
        straight = REFERENCES["_steer"](spec.layout.start, spec.layout.goal, .5)
        # The reference probes issue the same body twists as Task 13.18.
        # Reset, warmup, scene materialization and detectors are the v3 path.
        while tracker.event is None:
            twist = witness(tracker.previous.position) if witness else straight
            batch = env._session.step(twist)
            tracker.consume(batch.ticks, wall_s=batch.wall_s)
        current = outcome_row(env, tracker.outcome(), retry)
        return current | {"kind": "reference", "family": family, "mode": mode, "layout_seed": layout_seed,
                          "previous_outcome": prior["outcome"], "previous_terminal": prior["terminal"],
                          "previous_elapsed_ns": prior["elapsed_ns"], "previous_hover_altitude_m": prior["settled_z"],
                          "elapsed_delta_ns": current["elapsed_ns"]-prior["elapsed_ns"]}


def run_repeatability(faults):
    family = FAMILIES["S2"]
    options = {"layout_seed": 200000, "family": family}
    actions = np.tile(np.array([[.3, .10, .12], [.2, -.1, -.10], [.25, 0., .05]],
                              dtype=np.float32), (10, 1))
    traces, positions, starts = [], [], []
    prepares = 0
    with UAVAvoidanceEnv(config_for(family, "v3", faults, prefetch=True)) as env:
        for _ in range(5):
            env.prepare_next(seed=123, options=options)
            observation, info = env.reset(seed=123, options=options)
            prepares += int(env.last_metrics["prefetched"])
            start_altitude = env._tick.position[2]
            assert abs(start_altitude-.548) <= .005 and env.layout.goal[2] == .55
            assert info["environment_version"] == "v3"
            starts.append(start_altitude)
            trace = sha256(observation.tobytes())
            coords = [env._tick.position]
            consume = env._tracker.consume

            def record(ticks, *, wall_s):
                coords.extend(tick.position for tick in ticks)
                for tick in ticks:
                    trace.update(repr(tick).encode())
                return consume(ticks, wall_s=wall_s)

            env._tracker.consume = record
            for action in actions:
                obs, reward, terminated, truncated, step_info = env.step(action)
                assert not (step_info["sim_fault"] or terminated or truncated)
                trace.update(obs.tobytes())
                trace.update(repr((reward, step_info["simulation_time_ns"], step_info["iteration"])).encode())
            traces.append(trace.hexdigest())
            positions.append(np.asarray(coords))
    maximum = max(float(np.max(np.linalg.norm(x-positions[0], axis=1))) for x in positions)
    assert maximum == 0.0 and len(set(traces)) == 1 and prepares > 0
    return {"kind": "repeatability", "resets": 5, "actions_per_reset": len(actions),
            "matched_ticks_per_reset": len(positions[0]), "max_deviation_m": maximum,
            "hover_altitudes_m": starts, "prepared_handoffs": prepares, "trace_sha256": traces[0]}


def run_case(case, faults):
    if case[0] == "policy":
        return run_policy(case, faults)
    if case[0] == "reference":
        return run_reference(case, faults)
    return run_repeatability(faults)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--repeat-only", action="store_true")
    args = parser.parse_args()
    faults = args.output.with_suffix(".faults.jsonl")
    if args.repeat_only:
        with args.output.open("x", encoding="utf-8") as stream:
            row = run_repeatability(faults)
            stream.write(json.dumps(row, allow_nan=False) + "\n")
        print(json.dumps(row))
        return 0
    jobs = [("repeatability",)]
    jobs += [("reference", item["id"], layout, mode)
             for layout in range(200000, 200010) for item in catalog()["families"]
             for mode in ("oracle", "straight")]
    jobs += [("policy", stage, seed, layout, version)
             for layout in range(200000, 200050) for stage in FAMILIES for seed in (0, 1)
             for version in ("v2", "v3")]
    errors = 0
    start = time.monotonic()
    with args.output.open("x", encoding="utf-8", buffering=1) as stream, ProcessPoolExecutor(
            max_workers=args.workers, mp_context=multiprocessing.get_context("spawn")) as pool:
        pending = {pool.submit(run_case, case, faults): case for case in jobs}
        for index, future in enumerate(as_completed(pending), 1):
            try:
                row = future.result()
            except Exception as error:
                errors += 1
                row = {"case": pending[future], "error": f"{type(error).__name__}: {error}"}
            stream.write(json.dumps(row, allow_nan=False) + "\n")
            if index % 25 == 0 or index == len(jobs) or "error" in row:
                print(f"{index}/{len(jobs)} {time.monotonic()-start:.2f}s {row.get('error', '')}", flush=True)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
