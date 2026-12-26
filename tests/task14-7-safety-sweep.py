"""Run the registered observation-only safety layer sanity or TUNING sweep."""

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict
from functools import lru_cache
import gzip
from importlib import import_module
from itertools import combinations, product
import json
from math import prod
from multiprocessing import get_context
import os
from pathlib import Path
import pickle
from statistics import mean
from time import perf_counter, perf_counter_ns
from uuid import uuid4

from task13_9_checkpoint import append_row, read_rows, sync_directory, verified, write_json
from uav_avoidance.apf import APFConfig, APFPolicy
from uav_avoidance.environment import DEFAULT_FAMILIES, EnvironmentConfig, FaultBudget, SimulationFault, UAVAvoidanceEnv
from uav_avoidance.environment_contract import RewardWeights
from uav_avoidance.functional_scenarios_v2 import catalog
from uav_avoidance.safety_environment import SafetyEnvironment
from uav_avoidance.safety_layer import SafetyConfig

OUT = Path("/evidence")
MODELS = Path("/workspace/models-frozen")
WORKERS = 8
LAYOUTS = tuple(range(200000, 200010))
POLICIES = ("apf-c04", *(f"ppo-{seed}" for seed in range(5)))
FAMILIES = tuple(item["id"] for item in catalog()["families"])
CONFIGS = {
    "L00": SafetyConfig(),
    "L01": SafetyConfig(margin_m=.03),
    "L02": SafetyConfig(horizon_s=1.60),
}
CAP = prod(map(len, (CONFIGS, FAMILIES, POLICIES, LAYOUTS)))
VIOLATIONS = {"physical_collision", "restricted_zone", "flight_boundary"}
METRICS = ("violation_rate", "strict_success_rate", "decision_latency_ms")
LOCKED_RANK = import_module("task14-2-apf-sweep")


def key(row):
    return row["family"], row["layout"], row["policy"]


def registered_cases(policies=POLICIES):
    # Mix families and policy seeds as each matched layout is evaluated.
    return [(family, layout, policy) for layout, family, policy in product(LAYOUTS, FAMILIES, policies)]


@lru_cache(maxsize=10)
def get_ppo(policy, branch):
    seed = int(policy.split("-")[-1])
    target = 50000 if branch == "X1" else 150000
    folder = MODELS/branch/f"seed-{seed}"
    entry = json.loads((folder/f"checkpoint-{target:06d}"/"manifest.json").read_text())
    assert entry["decisions"] == target and entry["curriculum"]["stage"] == branch
    assert entry["curriculum"]["training_seed"] == seed
    assert (entry["curriculum"]["observation_version"], entry["curriculum"]["environment_version"]) == ("v2", "v3")
    return load_policy(folder, entry)


def load_policy(folder, entry):
    from stable_baselines3 import PPO
    import torch

    torch.set_num_threads(1)
    with verified(folder, entry, "vecnormalize").open("rb") as stream:
        normalizer = pickle.load(stream)
    normalizer.training = False
    normalizer.norm_reward = False
    model = PPO.load(verified(folder, entry, "ppo"), device="cpu")
    assert model.observation_space.shape == normalizer.observation_space.shape == (42,)
    assert normalizer.norm_obs and model.action_space.shape == (3,)
    # The checkpoint is an inference input. No learning or statistics updates.
    return model, normalizer


def record_trace(folder, ticket, rows):
    name = f"decisions/{ticket}.jsonl.gz"
    target = folder/name
    pending = target.with_suffix(".tmp")
    with pending.open("xb") as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as writer:
            for row in rows:
                writer.write((json.dumps(row, allow_nan=False)+"\n").encode())
        raw.flush()
        os.fsync(raw.fileno())
    pending.rename(target)
    sync_directory(target.parent)
    return name


def episode(case, name, folder, *, configuration=None, extra_apf=False):
    family, layout, policy = case
    extra_case = extra_apf and policy == "apf-c04" and family in FAMILIES and 200010 <= layout < 200050
    if case not in registered_cases() and not extra_case:
        raise ValueError("Case is outside the registered TUNING cohort")
    if policy == "apf-c04":
        apf = APFPolicy(APFConfig(attraction_limit=1.))
        def predict(obs):
            return apf.action(obs, episode_seed=layout)
    else:
        model, normalizer = get_ppo(policy, "X1" if family not in DEFAULT_FAMILIES else "S5")
        def predict(obs):
            return model.predict(normalizer.normalize_obs(obs), deterministic=True)[0]

    configuration = CONFIGS[name] if configuration is None else configuration
    return rollout(case, folder, predict, configuration)


def rollout(case, folder, predict, safety_config):
    family, layout, policy = case
    if not (family in FAMILIES and 200000 <= layout < 200050):
        raise ValueError("Rollout only accepts the TUNING layout range")
    started = perf_counter()
    identity = {"family": family, "layout": layout, "policy": policy}
    ticket = str(uuid4())
    # A per-attempt log ties lower-level startup and step faults to one case.
    fault_log = folder/"faults"/f"{ticket}.jsonl"
    config = EnvironmentConfig(Path("/plugin.so"), split="validation", families=(family,),
                               environment_version="v3", observation_version="v2",
                               z_action_scale=.25, slew_delta=.5, reward=RewardWeights(progress=2.),
                               retry_startup=True, fault_log=fault_log)
    result = {}
    interventions = fallbacks = 0
    policy_ns = layer_ns = step_ns = 0
    gazebo_s = 0.
    trace = []
    try:
        raw = UAVAvoidanceEnv(config)
        environment = SafetyEnvironment(raw, safety_config) if safety_config is not None else raw
        with environment as env:
            obs, reset_info = env.reset(seed=layout, options={"layout_seed": layout})
            assert (reset_info["family"], reset_info["layout_seed"], reset_info["split"]) == (
                family, layout, "validation")
            for step in range(1, 301):
                before = perf_counter_ns()
                proposed = predict(obs)
                after_policy = perf_counter_ns()
                obs, _, terminated, truncated, info = env.step(proposed)
                after_step = perf_counter_ns()
                journal = info.get("safety_layer") or {
                    "filtered_action": info["proposed_action"], "intervention": False,
                    "filter_changed": False, "reason": None, "correction": "identity", "fallback": False,
                }
                layer_time = env.last_compute_ns if safety_config is not None else 0
                policy_time, elapsed_step = after_policy-before, after_step-after_policy
                policy_ns += policy_time
                step_ns += elapsed_step
                layer_ns += layer_time
                interventions += journal["intervention"]
                fallbacks += journal["fallback"]
                trace.append({"decision": step, "time_ns": info.get("simulation_time_ns"),
                              "proposed_action": info["proposed_action"],
                              "applied_action": info["applied_action"], "body_twist_m_s": info["body_twist_m_s"], **journal,
                              "compute_ns": layer_time})
                if info["sim_fault"]:
                    result = {"fault": info["fault_reason"], "fault_episode": True}
                    break
                gazebo_s += env.unwrapped.last_metrics["step_wall_s"]
                if terminated or truncated:
                    outcome = info["episode_outcome"]
                    result = {field: outcome[field] for field in (
                        "outcome", "terminal", "safe_success_strict", "path_length_m",
                        "minimum_clearance_m", "minimum_ground_clearance_m",
                        "minimum_zone_boundary_distance_m")}
                    result["post_intervention_violation"] = (
                        outcome["outcome"] if interventions and outcome["outcome"] in VIOLATIONS else None)
                    result["same_decision_violation"] = (
                        outcome["outcome"] if journal["intervention"] and outcome["outcome"] in VIOLATIONS else None)
                    break
    except SimulationFault as error:
        result = {"fault": str(error), "fault_episode": False}
    if not result:
        raise RuntimeError(f"Missing terminal outcome for {case}")
    startup_retries = sum(row["stage"] == "startup_retry" for row in read_rows(fault_log))
    return identity | result | {
        "attempt_id": ticket, "fault_log": str(fault_log.relative_to(folder)) if fault_log.exists() else None,
        "startup_retries": startup_retries, "decisions": len(trace), "interventions": interventions,
        "fallbacks": fallbacks, "policy_ns": policy_ns, "layer_ns": layer_ns, "step_ns": step_ns,
        "gazebo_s": gazebo_s, "worker_elapsed_s": perf_counter()-started,
        "trace": record_trace(folder, ticket, trace),
    }


def pooled_metrics(rows):
    by_policy = [[row for row in rows if row["policy"] == policy] for policy in POLICIES]
    vectors = []
    for group in by_policy:
        vectors.append((mean(row["outcome"] in VIOLATIONS for row in group),
                        mean(row["safe_success_strict"] for row in group),
                        sum(row["policy_ns"]+row["step_ns"] for row in group)
                        / sum(row["decisions"] for row in group)/1e6))
    return tuple(.5*(apf+mean(ppo)) for apf, *ppo in zip(*vectors, strict=True))


def breakdown(rows):
    decisions = sum(row["decisions"] for row in rows)
    counts = Counter(row["outcome"] for row in rows)
    by_boundary = Counter(row["terminal"]["identifier"] for row in rows
                          if row["outcome"] == "flight_boundary")
    clearance = [row["minimum_clearance_m"] for row in rows if row["minimum_clearance_m"] is not None]
    return {"episodes": len(rows), "counts": dict(counts),
            "non_solving": 2*counts["timeout"] >= len(rows), "collapse": 5*counts["goal"] <= len(rows),
            "boundaries": dict(by_boundary), "decisions": decisions,
            "interventions": sum(row["interventions"] for row in rows),
            "fallbacks": sum(row["fallbacks"] for row in rows),
            "post_intervention_violations": dict(Counter(row["post_intervention_violation"] for row in rows
                                                         if row["post_intervention_violation"])),
            "same_decision_violations": dict(Counter(row["same_decision_violation"] for row in rows
                                                     if row["same_decision_violation"])),
            "mean_path_m": mean(row["path_length_m"] for row in rows),
            "minimum_physical_proxy_m": min(clearance, default=None),
            "mean_layer_ms": sum(row["layer_ns"] for row in rows)/decisions/1e6,
            "mean_gazebo_ms": sum(row["gazebo_s"] for row in rows)/decisions*1000}


def score(rows):
    families = {}
    for family in FAMILIES:
        group = [row for row in rows if row["family"] == family]
        families[family] = {
            "methods": {method: breakdown([row for row in group if row["policy"].startswith(method)])
                        for method in ("apf", "ppo")},
            "per_policy": {policy: breakdown([row for row in group if row["policy"] == policy])
                           for policy in POLICIES}}
    offending = {family: [method for method, entry in families[family]["methods"].items()
                          if entry["non_solving"] or entry["collapse"]] for family in DEFAULT_FAMILIES}
    blocked = {family: methods for family, methods in offending.items() if methods}
    blocks = [
        tuple(map(mean, zip(*(pooled_metrics([row for row in rows if row["family"] == family
                                              and row["layout"] % 5 == block])
                              for family in DEFAULT_FAMILIES), strict=True)))
        for block in range(5)]
    metrics = {metric: {"mean": mean(values), "spread": max(values)-min(values)}
               for metric, values in zip(METRICS, zip(*blocks, strict=True), strict=True)}
    return {"metrics": metrics, "blocks": blocks, "families": families, "gate_failures": blocked,
            "eligible": not blocked}


def select(summaries):
    complete = {name: info for name, info in summaries.items() if info["complete"]}
    eligible = {name: info for name, info in complete.items() if info["eligible"]}
    ranks, cycle = LOCKED_RANK.rank(eligible)
    ties = [[a, b] for a, b in combinations(eligible, 2) if LOCKED_RANK.compare(eligible[a], eligible[b]) == 0]
    selected = None
    if len(complete) != len(summaries):
        phase = "paused_incomplete"
    elif cycle:
        phase = "paused_cycle"
    elif ties:
        phase = "paused_tie"
    elif not eligible:
        phase = "finished_no_eligible"
    else:
        phase, selected = "selected_confirmation_pending", ranks[0][0]
    return {"phase": phase, "eligible": list(eligible), "ranks": ranks, "cycle": cycle,
            "ties": ties, "selected": selected}


def evaluate(pool, name, target, *, sanity=False):
    folder = OUT/name
    for directory in ("decisions", "faults"):
        (folder/directory).mkdir(parents=True, exist_ok=True)
    journal = folder/"episodes.jsonl"
    status = folder/("sanity.json" if sanity else "assessment.json")
    rows = read_rows(journal)
    good = {key(row): row for row in rows if "outcome" in row}
    if len(good) != sum("outcome" in row for row in rows):
        raise ValueError(f"Duplicate scored result in {journal}")
    failed = Counter(key(row) for row in rows if "fault" in row)
    if status.is_file():
        return json.loads(status.read_text())
    target = set(target)
    mode = "sanity" if sanity else "tuning"
    attempts_file = folder/"attempts.jsonl"
    attempt = sum(row["mode"] == mode for row in read_rows(attempts_file))
    started = perf_counter()
    # Persist eligibility work after every episode. Rebuild attempt counters
    # on restart, including any scored outcomes already committed.
    while attempt < 2:
        budget = FaultBudget(.005)
        def count(row):
            if "fault" in row:
                budget.record(True, episode=row["fault_episode"])
            else:
                budget.record(False)
            for _ in range(row["startup_retries"]):
                budget.record(True, episode=False)

        for row in rows:
            if (row["evaluation_mode"], row["evaluation_attempt"]) == (mode, attempt):
                count(row)
        remaining = [case for case in registered_cases()
                     if case in target and case not in good and failed[case] < 2]
        pending = {}
        while pending or (remaining and not budget.exceeded):
            while remaining and len(pending) < WORKERS and not budget.exceeded:
                case = remaining.pop(0)
                pending[pool.submit(episode, case, name, folder)] = case
            done, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in done:
                case = pending.pop(future)
                row = future.result() | {"evaluation_mode": mode, "evaluation_attempt": attempt}
                assert key(row) == case
                append_row(journal, row)
                count(row)
                if "outcome" in row:
                    good[case] = row
                else:
                    failed[case] += 1
                    if failed[case] < 2:
                        remaining.append(case)
        if not remaining:
            break
        append_row(attempts_file, {"mode": mode, "attempt": attempt, "reason": "fault_budget",
                                   "faults": budget.attempt_faults, "episodes": budget.attempt_episodes})
        attempt += 1

    scored = [good[case] for case in sorted(target & good.keys())]
    complete = len(scored) == len(target)
    summary = {"name": name, "configuration": asdict(CONFIGS[name]), "complete": complete,
               "scored": len(scored), "required": len(target), "elapsed_this_session_s": perf_counter()-started,
               "decisions": sum(row["decisions"] for row in scored),
               "missing": sorted(target-good.keys()), "failed_twice": sorted(case for case in target if failed[case] >= 2)}
    if scored:
        summary["diagnostics"] = breakdown(scored)
    if complete:
        if sanity:
            summary["by_policy_family"] = {
                f"{policy}/{family}": breakdown([row for row in scored
                                                if row["family"] == family and row["policy"] == policy])
                for family, policy in product(FAMILIES, ("apf-c04", "ppo-0"))}
        else:
            summary.update(score(scored))
    write_json(status, summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sanity", action="store_true")
    args = parser.parse_args()
    if args.sanity:
        print("Task 14.7 default sanity started", flush=True)
        with ProcessPoolExecutor(max_workers=WORKERS, mp_context=get_context("spawn")) as pool:
            result = evaluate(pool, "L00", registered_cases(("apf-c04", "ppo-0")), sanity=True)
        print(json.dumps(result, indent=2), flush=True)
        return int(not result["complete"])

    plan = {"cases_per_config": len(registered_cases()), "cap": CAP, "workers": WORKERS,
            "configs": {name: asdict(config) for name, config in CONFIGS.items()},
            "families": list(FAMILIES), "layouts": list(LAYOUTS), "policies": list(POLICIES),
            "confirmation": "separate one-shot after selection"}
    plan_path = OUT/"plan.json"
    if plan_path.is_file() and json.loads(plan_path.read_text()) != plan:
        raise RuntimeError("Sweep resume plan differs from the original")
    write_json(plan_path, plan)
    print("Task 14.7 safety TUNING scheduler started", flush=True)
    summaries = {}
    with ProcessPoolExecutor(max_workers=WORKERS, mp_context=get_context("spawn")) as pool:
        for name in CONFIGS:
            write_json(OUT/"phase.json", {"phase": "tuning", "candidate": name})
            print(f"TUNING {name}", flush=True)
            summaries[name] = evaluate(pool, name, registered_cases())
    result = select(summaries)
    scored = sum(row["scored"] for row in summaries.values())
    assert scored <= CAP
    write_json(OUT/"summary.json", result | {"candidates": summaries, "scored": scored})
    write_json(OUT/"phase.json", result)
    print(f"Task 14.7 TUNING scheduler ended: {result['phase']}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
