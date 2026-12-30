"""Fixed OOD geometry and descriptive inference with the existing v3 simulator."""

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import replace
from datetime import datetime, timezone
from functools import lru_cache
from hashlib import sha256
from importlib import import_module
import json
import math
from multiprocessing import get_context
from pathlib import Path
import signal
from statistics import mean
import subprocess
from time import perf_counter
from uuid import uuid4

from task13_9_checkpoint import append_row, read_rows, write_json
from uav_avoidance.apf import APFConfig, APFPolicy
from uav_avoidance.environment import (
    EnvironmentConfig, FaultBudget, SIM_ERRORS, SimulationFault, UAVAvoidanceEnv,
)
from uav_avoidance.environment_contract import RewardWeights, passage_features
from uav_avoidance.environment_session import episode_fault
from uav_avoidance.fault_journal import write_fault
from uav_avoidance.functional_scenarios_v2 import canonical, materialize
from uav_avoidance.ood_scenarios import CATALOG, SCOPE, cases, catalog, scene

OUT = Path("/evidence")
PLUGIN = Path("/plugin.so")
WORKERS = 8
POLICIES = tuple(f"ppo-{seed}" for seed in range(5)) + ("apf-b01", "apf-c04")
APF_C04 = APFConfig(attraction_limit=1.)
APF_CONFIGS = {"apf-c04": APF_C04,
               "apf-b01": replace(APF_C04, closing_lookahead_s=1.10, closing_cap_m=.55)}
OUTCOMES = {"goal": "Strict success", "physical_collision": "Collision",
            "restricted_zone": "Zone", "flight_boundary": "Boundary", "timeout": "Timeout"}
STOP = False


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def stop(_signal, _frame):
    global STOP
    STOP = True


class OODEnvironment(UAVAvoidanceEnv):
    """Fixed-layout reset. All simulation and decision code is inherited."""

    def __init__(self, spec, log):
        self.spec = spec
        super().__init__(EnvironmentConfig(PLUGIN, split="validation", environment_version="v3",
                                          observation_version="v2", z_action_scale=.25,
                                          slew_delta=.5, reward=RewardWeights(progress=2.),
                                          retry_startup=True, fault_log=log))

    def _draw(self, options, rng):
        if options:
            raise ValueError("OOD episodes use only the registered fixed layout")
        layout = self.spec.layout
        return layout.family, layout.split, layout.seed

    def _make_spec(self, key):
        layout = self.spec.layout
        if key != (layout.family, "ood", layout.seed):
            raise ValueError("Unexpected OOD reset identity")
        return self.spec


@lru_cache(maxsize=5)
def frozen_policy(policy):
    return import_module("task14-7-safety-sweep").get_ppo(policy, "S5")


@lru_cache(maxsize=1)
def witness_type():
    return import_module("task13-7-verification").ValidationWitness


def oracle_episode(env, spec):
    # Same Task 13.7 waypoint tracker and altitude hold as the v3 witness
    # verification in 13.19. It has route access and is reported separately.
    witness = witness_type()(spec, altitude_hold=True, allow_ood=True)
    tracker = env._tracker
    for _ in range(300):
        batch = env._session.step(witness(tracker.previous.position))
        if tracker.consume(batch.ticks, wall_s=batch.wall_s) is not None:
            return tracker.outcome()
    raise ValueError("No terminal detector event at the registered horizon")


def policy_episode(env, obs, predict):
    for _ in range(300):
        obs, _, terminated, truncated, info = env.step(predict(obs))
        if info["sim_fault"]:
            return {"fault": info["fault_reason"], "fault_episode": True}
        if terminated or truncated:
            return info["episode_outcome"]
    raise ValueError("No terminal detector event at the registered horizon")


def startup_retry_count(path):
    return sum(row.get("stage") == "startup_retry" for row in read_rows(path))


def evaluate(case, trial, wave, pending, result_path):
    map_id, seed, condition = case
    started = perf_counter()
    fault_path = OUT / "faults" / f'{pending["ticket"]}.jsonl'
    spec = scene(map_id, seed)
    startup_retry = None

    if condition in APF_CONFIGS:
        agent = APFPolicy(APF_CONFIGS[condition])

        def predict(obs):
            return agent.action(obs, episode_seed=seed)
    elif condition in POLICIES:
        model, norm = frozen_policy(condition)

        def predict(obs):
            return model.predict(norm.normalize_obs(obs), deterministic=True)[0]

    with OODEnvironment(spec, fault_path) as env:
        try:
            obs, info = env.reset(seed=seed)
        except SimulationFault as error:
            outcome = {"fault": str(error), "fault_episode": False}
        else:
            if (info["family"], info["layout_seed"], info["split"]) != (map_id, seed, "ood"):
                raise ValueError("OOD simulator reset returned a different episode identity")
            startup_retry = env.last_metrics.get("startup_retry")
            if condition == "oracle":
                try:
                    outcome = oracle_episode(env, spec)
                except SIM_ERRORS as error:
                    env._session.record_failure("step", error)
                    outcome = {"fault": episode_fault(error), "fault_episode": True}
            else:
                outcome = policy_episode(env, obs, predict)

    if "outcome" in outcome:
        if outcome["outcome"] not in OUTCOMES:
            raise ValueError(f"Invalid terminal outcome {outcome['outcome']}")
        outcome.pop("decision_timing")
    else:
        write_fault(fault_path, "ood_attempt_fault", outcome["fault"], scored=False,
                    family=map_id, split="ood", layout_seed=seed, condition=condition)
    row = pending | outcome | {
        "map": map_id, "layout_seed": seed, "condition": condition,
        "trial": trial, "wave": wave, "elapsed_s": perf_counter() - started,
        "startup_retry": startup_retry, "startup_retry_count": startup_retry_count(fault_path),
    }
    write_json(result_path, row)
    return row


def case_history(case):
    name = "-".join(map(str, case))
    rows = []
    for trial in range(2):
        base = f"{name}-{trial}"
        pending_path = OUT / "attempts" / f"{base}.json"
        result_path = OUT / "episodes" / f"{base}.json"
        if result_path.exists():
            row = read_json(result_path)
        elif pending_path.exists():
            pending = read_json(pending_path)
            reason = "Interrupted before a durable outcome was recorded"
            faults = OUT / "faults" / f'{pending["ticket"]}.jsonl'
            write_fault(faults, "ood_interrupted", reason, scored=False,
                        family=case[0], split="ood", layout_seed=case[1], condition=case[2])
            row = pending | {"map": case[0], "layout_seed": case[1], "condition": case[2],
                             "fault": reason, "fault_episode": False,
                             "startup_retry_count": startup_retry_count(faults)}
            write_json(result_path, row)
        else:
            break
        if (row["map"], row["layout_seed"], row["condition"], row["trial"]) != (*case, trial):
            raise ValueError(f"Wrong identity in {result_path}")
        rows.append(row)
        if "outcome" in row:
            if trial == 0 and (OUT / "episodes" / f"{name}-1.json").exists():
                raise ValueError(f"Unexpected second attempt after a scored case: {name}")
            break
    return rows


def phase(name, **detail):
    data = {"scope": SCOPE, "phase": name, "utc": datetime.now(timezone.utc).isoformat(), **detail}
    write_json(OUT / "phase.json", data)
    append_row(OUT / "events.jsonl", data)
    print(json.dumps(data), flush=True)


def materialize_case(case):
    spec = scene(*case)
    args = {"plugin": PLUGIN, "ledger": Path("/tmp/task15-6-ood-ticks.tsv")}
    document = materialize(spec, **args)
    again = materialize(scene(*case), **args)
    if again != document:
        raise ValueError(f"Non-deterministic SDF for {case}")
    name = f"{case[0]}-{case[1]}"
    path = OUT / "worlds" / f"{name}.sdf"
    if path.exists() and path.read_bytes() != document:
        raise ValueError(f"Saved SDF differs from the registered definition: {path}")
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(document)
    temporary.replace(path)
    checked = subprocess.run(["gz", "sdf", "-k", str(path)], check=True,
                             capture_output=True, text=True, timeout=20)
    return {"map": case[0], "layout_seed": case[1],
            "canonical_layout_sha256": sha256(canonical(spec)).hexdigest(),
            "sdf_sha256": sha256(document).hexdigest(),
            "validator_stdout": checked.stdout, "validator_stderr": checked.stderr}


def sdf_checks():
    path = OUT / "sdf-validation.json"
    if path.exists():
        rows = read_json(path)["validated"]
        if [(row["map"], row["layout_seed"]) for row in rows] != list(cases()):
            raise ValueError("Saved SDF validation does not cover the registered layouts")
        for row in rows:
            sdf = OUT / "worlds" / f'{row["map"]}-{row["layout_seed"]}.sdf'
            if sha256(sdf.read_bytes()).hexdigest() != row["sdf_sha256"]:
                raise ValueError(f"Saved validated SDF changed: {sdf}")
        return
    checks = []
    for case in cases():
        if STOP:
            return
        checks.append(materialize_case(case))
    write_json(path, {"scope": SCOPE, "validated": checks})


def record_budget(budget, row):
    if "outcome" in row:
        budget.record(False)
    else:
        budget.record(True, episode=row["fault_episode"])
    for _ in range(row["startup_retry_count"]):
        budget.record(True, episode=False)


def run_phase(pool, phase_name, cases_to_run):
    phase(phase_name)
    histories = {case: case_history(case) for case in cases_to_run}

    def done(case):
        return histories[case] and "outcome" in histories[case][-1]

    for wave in range(2):
        budget = FaultBudget(.005)
        for history in histories.values():
            for row in history:
                if row["wave"] == wave:
                    record_budget(budget, row)
        eligible = [case for case in cases_to_run if not done(case) and len(histories[case]) < 2]
        pending = {}

        def fill():
            while eligible and len(pending) < WORKERS and not STOP and not budget.exceeded:
                case = eligible.pop(0)
                trial = len(histories[case])
                base = f'{"-".join(map(str, case))}-{trial}'
                started = {"scope": SCOPE, "ticket": f"{base}-{uuid4().hex}", "trial": trial, "wave": wave,
                           "started_utc": datetime.now(timezone.utc).isoformat()}
                write_json(OUT / "attempts" / f"{base}.json", started)
                target = OUT / "episodes" / f"{base}.json"
                pending[pool.submit(evaluate, case, trial, wave, started, target)] = case

        fill()
        while pending:
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in finished:
                case = pending.pop(future)
                row = future.result()
                histories[case].append(row)
                record_budget(budget, row)
                append_row(OUT / "progress.jsonl", row)
                print(*case, row.get("outcome", row.get("fault")), flush=True)
                if "fault" in row and len(histories[case]) < 2:
                    eligible.append(case)
            fill()
        if STOP or all(done(case) or len(histories[case]) == 2 for case in cases_to_run):
            break
        if budget.exceeded:
            append_row(OUT / "events.jsonl", {"scope": SCOPE, "phase": phase_name, "wave": wave,
                       "event": "fault_budget", "faults": budget.attempt_faults,
                       "episodes": budget.attempt_episodes, "scored": False})
    return histories


def wilson(k, n):
    if not n:
        return None
    z = 1.959963984540054
    p = k / n
    denominator = 1 + z*z/n
    center = (p + z*z/(2*n)) / denominator
    half = z * math.sqrt(p*(1-p)/n + z*z/(4*n*n)) / denominator
    return [max(0., center-half), min(1., center+half)]


def summarize(histories, conditions):
    summaries = []
    for item in catalog()["maps"]:
        map_id = item["id"]
        for condition in conditions:
            grouped = [rows for case, rows in histories.items() if case[0] == map_id and case[2] == condition]
            outcomes = [rows[-1] for rows in grouped if rows and "outcome" in rows[-1]]
            n = len(outcomes)
            counts = Counter(row["outcome"] for row in outcomes)
            clearance = [row["minimum_clearance_m"] for row in outcomes if row["minimum_clearance_m"] is not None]
            summaries.append({
                "map": map_id, "condition": condition, "planned": len(grouped), "scored": n,
                "outcomes": {name: {"count": counts[name], "n": n, "wilson_95": wilson(counts[name], n)}
                             for name in OUTCOMES},
                "minimum_clearance_m": min(clearance) if clearance else None,
                "mean_of_episode_minimum_clearance_m": mean(clearance) if clearance else None,
                "clearance_available": len(clearance), "faulted_attempts": sum(
                    "fault" in row for rows in grouped for row in rows),
                "startup_retries": sum(row["startup_retry_count"] for rows in grouped for row in rows),
            })
    return summaries


def render_report(oracle, policy):
    def stat(row):
        ratio = f'{row["count"]}/{row["n"]}'
        if row["wilson_95"] is None:
            return ratio + " (unavailable)"
        lo, hi = row["wilson_95"]
        return f"{ratio} [{lo:.1%}, {hi:.1%}]"

    lines = ["# Out-of-distribution, descriptive, not part of the sealed test", "",
             "Counts use scored episodes as the denominator. Brackets give nominal 95% Wilson intervals.",
             "The fixed jittered layouts share a map geometry, so the intervals describe this sample.",
             "Clearance is the minimum signed physical obstacle clearance reported by the existing detector.",
             "The oracle is a waypoint witness with layout access and is outside the policy comparison.", "",
             "| Map | Oracle strict success | Oracle status |", "|---|---|---|"]
    for row in oracle:
        goal = row["outcomes"]["goal"]["count"]
        result = "20/20 witnessed" if goal == 20 else ("weak" if row["scored"] == 20 else "weak (incomplete)")
        lines.append(f'| {row["map"]} | {goal}/{row["scored"]} | {result} |')
    lines.extend(["", "| Map | Condition | " + " | ".join(OUTCOMES.values()) + " | Min clearance (m) |",
                  "|---|---|---|---|---|---|---|---|"])
    for row in policy:
        clearance = row["minimum_clearance_m"]
        value = f"{clearance:.4f}" if clearance is not None else "unavailable"
        columns = [row["map"], row["condition"], *(stat(row["outcomes"][key]) for key in OUTCOMES), value]
        lines.append("| " + " | ".join(columns) + " |")
    report = OUT / "report.md"
    pending = report.with_suffix(".tmp")
    pending.write_text("\n".join(lines) + "\n", encoding="utf-8")
    pending.replace(report)


def check_catalog():
    all_cases = cases()
    assert len(all_cases) == len(set(all_cases)) == 100
    for map_id in {map_id for map_id, _ in all_cases}:
        group = [scene(name, seed) for name, seed in all_cases if name == map_id]
        assert len({(spec.layout.start, spec.layout.goal) for spec in group}) == 20
        assert all(spec.layout.start[2] == spec.layout.goal[2] == .55 for spec in group)
    passage = scene("ood_two_passages", 400200).layout
    for point, expected in (((-3., 0., .55), 1.64), ((0., 0., .55), 1.32), ((2., 0., .55), 0.)):
        assert math.isclose(passage_features(passage, point)[2], expected)
    for outside in (200000, 200050, 300000, 400020):
        try:
            scene("ood_slalom", outside)
        except ValueError:
            continue
        raise AssertionError(f"Accepted an unregistered seed {outside}")
    assert wilson(0, 20)[0] == 0 and math.isclose(wilson(20, 20)[1], 1.0)
    assert wilson(0, 0) is None
    print("PASS 100 fixed OOD recipes, endpoint uniqueness, passage features, seed isolation and Wilson intervals")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-catalog", action="store_true")
    if parser.parse_args().check_catalog:
        check_catalog()
        return 0
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    for name in ("worlds", "attempts", "episodes", "faults"):
        (OUT / name).mkdir(exist_ok=True)
    plan = {"scope": SCOPE, "catalog_sha256": sha256(CATALOG.read_bytes()).hexdigest(), "workers": WORKERS,
            "layout_count": len(cases()), "conditions": list(POLICIES), "oracle_cases": 100, "policy_cases": 700}
    path = OUT / "plan.json"
    if path.exists() and read_json(path) != plan:
        raise ValueError("Existing OOD plan differs from the snapshot")
    write_json(path, plan)
    phase("validating_sdf", required=len(cases()))
    sdf_checks()
    if STOP:
        phase("stopped")
        return 0
    with ProcessPoolExecutor(max_workers=WORKERS, mp_context=get_context("spawn")) as pool:
        oracle = run_phase(pool, "oracle", [(*case, "oracle") for case in cases()])
        oracle_summary = summarize(oracle, ("oracle",))
        write_json(OUT / "oracle-summary.json", {"scope": SCOPE, "maps": oracle_summary})
        if STOP:
            phase("stopped")
            return 0
        policy = run_phase(pool, "policies", [(*case, name) for case in cases() for name in POLICIES])
        policy_summary = summarize(policy, POLICIES)
    render_report(oracle_summary, policy_summary)
    if STOP:
        phase("stopped")
        return 0
    complete = all(row["scored"] == row["planned"] for row in (*oracle_summary, *policy_summary))
    write_json(OUT / "summary.json", {"scope": SCOPE, "complete": complete, "oracle": oracle_summary,
                                    "policy": policy_summary})
    phase("finished" if complete else "finished_incomplete")
    return 0 if complete else 1


if __name__ == "__main__":
    raise SystemExit(main())
