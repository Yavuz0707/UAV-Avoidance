"""Compare actual Gazebo trajectories across a pre-action startup retry."""

from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
import json
import math
import multiprocessing as mp
from pathlib import Path

import numpy as np

from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
from uav_avoidance.environment_contract import RewardWeights
from uav_avoidance.errors import ReadTimeoutError
from uav_avoidance.functional_scenarios_v2 import catalog

RESULTS = Path("results/task13-11")
FAULTS = RESULTS / "startup-faults.jsonl"
TELEMETRY = RESULTS / "startup-telemetry.jsonl"


def trajectory(family, layout_seed, retry):
    options = {"family": family, "layout_seed": layout_seed}
    config = EnvironmentConfig(Path("/plugin.so"), split="validation", families=(family,),
                               prefetch=True, z_action_scale=.25, reward=RewardWeights(progress=2.0),
                               retry_startup=retry, fault_log=FAULTS, startup_telemetry=TELEMETRY)
    with closing(UAVAvoidanceEnv(config)) as env:
        opens = []
        if retry:
            open_session = env._open_session

            def fail_first(spec):
                opens.append(spec.layout)
                session = open_session(spec)
                if len(opens) == 1:
                    session.close()
                    raise ReadTimeoutError("injected pre-action readiness failure after real startup")
                return session

            env._open_session = fail_first
        observation, _ = env.reset(seed=layout_seed, options=options)
        if retry:
            assert len(opens) == 2 and opens[0] == opens[1]
            assert env.fault_budget.faults == 1 and env.fault_budget.episodes == 0
            assert "startup_retry" in env.last_metrics
        rng_after_reset = env.np_random.bit_generator.state
        heading = np.asarray(env.layout.goal[:2]) - np.asarray(env.layout.start[:2])
        xy = heading / np.linalg.norm(heading)
        action = np.array([*xy, 0.0], dtype=np.float32)
        observations = [observation]
        positions = [env._tick.position]
        times = [(env._tick.time_ns, env._tick.iteration)]
        rewards = []
        for index in range(300):
            proposed = action if index >= 5 else np.zeros(3, dtype=np.float32)
            obs, reward, terminated, truncated, info = env.step(proposed)
            if info.get("sim_fault"):
                raise RuntimeError(info["fault_reason"])
            observations.append(obs)
            positions.append(env._tick.position)
            times.append((env._tick.time_ns, env._tick.iteration))
            rewards.append(reward)
            if terminated or truncated:
                return (np.array(observations), positions, times, rewards,
                        (terminated, truncated, info["episode_outcome"]["terminal"]), rng_after_reset)
        raise RuntimeError("Episode did not reach a terminal event")


def compare(case):
    family, seed = case
    try:
        base = trajectory(family, seed, False)
        replay = trajectory(family, seed, True)
        a, b = base[0], replay[0]
        aligned = len(base[1]) == len(replay[1])
        result = {"family": family, "seed": seed, "samples": len(a),
                  "observations_equal": np.array_equal(a, b),
                  "observation_max_difference": float(np.max(np.abs(a-b))) if a.shape == b.shape else None,
                  "position_max_deviation_m": max(math.dist(x,y) for x,y in zip(base[1], replay[1])) if aligned else None,
                  "timestamps_equal": base[2] == replay[2],
                  "rewards_equal": base[3] == replay[3],
                  "terminal_equal": base[4] == replay[4],
                  "terminal_event": base[4][2]["kind"],
                  "seed_cursor_equal": base[5] == replay[5]}
        result["pass"] = (all(result[key] for key in ("observations_equal", "timestamps_equal", "rewards_equal",
                                                       "terminal_equal", "seed_cursor_equal"))
                          and result["position_max_deviation_m"] == 0)
    except Exception as error:
        result = {"family": family, "seed": seed, "pass": False, "error": str(error)}
    print(json.dumps(result), flush=True)
    return result


def main():
    families = [row["id"] for row in catalog()["families"]]
    cases = [(family, seed) for family in families for seed in range(200020, 200025)]
    idle = [compare(cases.pop(0))]
    with ProcessPoolExecutor(max_workers=6, mp_context=mp.get_context("spawn")) as pool:
        contended = list(pool.map(compare, cases))
    rows = idle + contended
    data = {"pairs": len(rows), "passed": sum(row["pass"] for row in rows),
            "terminal_events": dict(Counter(row.get("terminal_event") for row in rows)), "cases": rows}
    (RESULTS / "startup-equivalence.json").write_text(json.dumps(data, indent=2) + "\n")
    return int(len(rows) < 30 or data["passed"] != len(rows))


if __name__ == "__main__":
    raise SystemExit(main())
