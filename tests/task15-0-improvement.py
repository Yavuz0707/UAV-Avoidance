"""Bounded, offline TUNING queue. No held-out dispatch or policy promotion."""

import argparse
from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict, replace
from datetime import datetime, timezone
from functools import lru_cache
from importlib import import_module
from itertools import product
import json
from multiprocessing import get_context
from pathlib import Path
import runpy
from statistics import mean
import subprocess
import sys
from time import monotonic
from uuid import uuid4

from task13_9_checkpoint import append_row, checkpoints, read_rows, write_json
from task13_10_schedule import schedule
from uav_avoidance.apf import APFConfig
from uav_avoidance.environment import FaultBudget
from uav_avoidance.environment_contract import RewardWeights
from uav_avoidance.safety_layer import SafetyConfig

safety = import_module("task14-7-safety-sweep")
apf = import_module("task14-2-apf-sweep")
probe = import_module("task13-17-v2-probe")
OUT = Path("/evidence")
REF = Path("/workspace/references")
FAMILIES = safety.FAMILIES
MAIN = FAMILIES[:-1]
TUNING = tuple(range(200000, 200050))
MATCHED = TUNING[:10]
WORKERS = 8
LAYER = {
    "L03": SafetyConfig(horizon_s=.8),
    "L04": SafetyConfig(margin_m=0.),
    "L05": SafetyConfig(horizon_s=.8, margin_m=.03),
    "L06": SafetyConfig(horizon_s=.8, margin_m=.03, altitude_margin_m=.02),
}
MARGIN = {"closing_lookahead_s": 1.60, "closing_cap_m": .70}
TANGENT = {"escape_mode": "tangent", "escape_gain": .30, "stagnation_threshold": .28}
SEEDED = {"escape_mode": "seeded", "escape_gain": .30, "stagnation_threshold": .24}
APF = {
    "B01": {"closing_lookahead_s": 1.10, "closing_cap_m": .55},
    "B02": MARGIN,
    "B03": TANGENT,
    "B04": {"escape_mode": "tangent", "escape_gain": .42, "stagnation_threshold": .40},
    "B05": SEEDED,
    "B06": {"escape_mode": "seeded", "escape_gain": .45, "stagnation_threshold": .35},
    "B07": MARGIN | TANGENT,
    "B08": MARGIN | SEEDED,
}
PPO = {
    "P01": {"stops": (0, 25_000, 50_000, 75_000, 90_000, 100_000),
            "reward": RewardWeights(progress=2., collision=7.5, zone=6., boundary=6.)},
    "P02": {"stops": (0, 25_000, 50_000, 75_000, 100_000, 150_000),
            "reward": RewardWeights(progress=2.)},
}
CAPS = {"A": 2160, "B": 2400, "C": 2400}
ESTIMATES_S = {"A": 6300, "B": 6300, "C": 27000}


def event(track, state, **detail):
    row = {"track": track, "phase": state, "utc": datetime.now(timezone.utc).isoformat(), **detail}
    write_json(OUT/"phase.json", row)
    append_row(OUT/"events.jsonl", row)
    print(json.dumps(row), flush=True)


def read_json(path):
    return json.loads(path.read_text())


def extend_journal(pool, cases, folder, job, configuration):
    """Score each identity once and reconstruct the attempt budget on resume."""
    folder.mkdir(parents=True, exist_ok=True)
    for name in ("faults", "decisions"):
        (folder/name).mkdir(exist_ok=True)
    path, attempts = folder/"episodes.jsonl", folder/"attempts.jsonl"
    key_set = set(cases)
    def identity(row):
        return row["family"], row["layout"], row["policy"]

    rows = read_rows(path)
    good = {identity(r): r for r in rows if "outcome" in r}
    failed = Counter(identity(r) for r in rows if "fault" in r)
    if len(key_set) != len(cases) or any(identity(r) not in key_set for r in rows):
        raise ValueError(f"Unexpected episode identity in {folder}")
    if len(good) != sum("outcome" in r for r in rows):
        raise ValueError(f"Duplicate scored case in {folder}")
    attempt = len(read_rows(attempts))
    while attempt < 2 and len(good) < len(cases):
        budget = FaultBudget(.005)
        def count(row):
            if "fault" in row:
                budget.record(True, episode=row["fault_episode"])
            else:
                budget.record(False)
            for _ in range(row["startup_retries"]):
                budget.record(True, episode=False)

        for row in rows:
            if row["budget_attempt"] == attempt:
                count(row)
        left = deque(case for case in cases if case not in good and failed[case] < 2)
        active = {}
        while active or (left and not budget.exceeded):
            while left and len(active) < WORKERS and not budget.exceeded:
                case = left.popleft()
                active[pool.submit(job, case, configuration, folder)] = case
            done, _ = wait(active, return_when=FIRST_COMPLETED)
            for future in done:
                case = active.pop(future)
                result = future.result() | {"budget_attempt": attempt}
                if identity(result) != case:
                    raise RuntimeError("Worker returned a different TUNING identity")
                append_row(path, result)
                rows.append(result)
                count(result)
                if "fault" in result:
                    failed[case] += 1
                    if failed[case] < 2:
                        left.append(case)
                else:
                    good[case] = result
        if not left:
            break
        append_row(attempts, {"attempt": attempt, "reason": "fault_budget",
                              "faults": budget.attempt_faults, "episodes": budget.attempt_episodes})
        attempt += 1
    scored = [good[case] for case in cases if case in good]
    return scored, {
        "complete": len(scored) == len(cases), "scored": len(scored), "required": len(cases),
        "missing": sorted(key_set-good.keys()), "failed_twice": sorted(case for case in failed if failed[case]>=2),
        "startup_retries": sum(r["startup_retries"] for r in rows),
        "failed_attempts": sum(failed.values()), "decisions": sum(r["decisions"] for r in scored),
        "journaled_decisions_all_attempts": sum(r.get("decisions", 0) for r in rows),
        "worker_wall_s_all_attempts": sum(r.get("worker_elapsed_s", 0.) for r in rows),
    }


def pool():
    return ProcessPoolExecutor(max_workers=WORKERS, mp_context=get_context("spawn"))


def safety_trial(case, spec, folder):
    name, config, extended = spec
    return safety.episode(case, name, folder, configuration=config, extra_apf=extended)


def apf_trial(case, config, folder):
    family, layout, policy = case
    if layout not in TUNING:
        raise ValueError("APF sweep requires TUNING")
    fault_log = folder/"faults"/f"{uuid4()}.jsonl"
    row = apf.episode(family, layout, fault_log, config)
    recoveries = sum(r["stage"] == "startup_retry" for r in read_rows(fault_log))
    return row | {"layout": layout, "policy": policy, "startup_retries": recoveries,
                  "fault_log": str(fault_log.relative_to(folder)) if fault_log.exists() else None}


def flags(outcomes):
    counts = Counter(outcomes)
    n = sum(counts.values())
    if not n:
        raise ValueError("Cannot assess an empty cell")
    return {"counts": dict(counts), "non_solving": 2*counts["timeout"] >= n,
            "collapse": 5*counts["goal"] <= n}


def gated(cell):
    return cell["non_solving"] or cell["collapse"]


def refs():
    c04 = read_rows(REF/"C04.jsonl")
    reference = {(r["family"], r["seed"], "apf-c04"): r["outcome"] for r in c04 if "outcome" in r}
    assert len(reference) == sum("outcome" in r for r in c04) == 300
    assert set(reference) == set(product(FAMILIES, TUNING, ("apf-c04",)))
    for i in range(5):
        for stage, target, subset in (("S5", 150000, MAIN), ("X1", 50000, FAMILIES[-1:])):
            source = read_rows(REF/f"{stage}-{i}.jsonl")
            for family in subset:
                group, = [r for r in source if r["family"] == family and r["decisions"] == target]
                assert group["subset"] == "TUNING" and group["complete_evaluation"] and group["faults"] == 0
                for row in group["trials"]:
                    if row["seed"] in MATCHED:
                        key = (family, row["seed"], f"ppo-{i}")
                        assert key not in reference
                        reference[key] = row["outcome"]
    expected = set(product(FAMILIES, MATCHED, safety.POLICIES))
    assert expected <= reference.keys()
    return reference, c04


def assess_layer(rows, baseline):
    scored = safety.score(rows)
    differences = {}
    blockers = []
    for family, item in scored["families"].items():
        differences[family] = {}
        for method, current in item["methods"].items():
            outcomes = [baseline[family, layout, policy] for layout in MATCHED for policy in safety.POLICIES
                        if policy.startswith(method)]
            before = flags(outcomes)
            new = [f for f in ("non_solving", "collapse") if current[f] and not before[f]]
            inherited = [f for f in ("non_solving", "collapse") if current[f] and before[f]]
            differences[family][method] = {"layer_off": before, "new_types": new, "inherited": inherited}
            if family in MAIN and not gated(before) and gated(current):
                blockers.append([family, method, new])
    scored["original_gate_failures"] = scored.pop("gate_failures")
    return scored | {"eligible": not blockers, "delta_failures": blockers, "delta": differences}


def run_a():
    out = OUT/"A"
    baseline, _ = refs()
    candidates, sensitivity = {}, {}
    with pool() as executor:
        for name, config in LAYER.items():
            event("A", "evaluate", candidate=name)
            folder = out/name
            cases = list(product(FAMILIES, MATCHED, safety.POLICIES))
            rows, stat = extend_journal(executor, cases, folder, safety_trial, (name, config, False))
            item = stat | {"configuration": asdict(config)}
            if stat["complete"]:
                item.update(assess_layer(rows, baseline))
            write_json(folder/"assessment.json", item)
            candidates[name] = item
        for name, config in safety.CONFIGS.items():
            event("A", "apf_extension", candidate=name)
            folder = out/f"{name}-apf50"
            cases = list(product(FAMILIES, TUNING[10:], ("apf-c04",)))
            rows, stat = extend_journal(executor, cases, folder, safety_trial, (name, config, True))
            item = stat | {"configuration": asdict(config)}
            if stat["complete"]:
                old = [r for r in read_rows(REF/f"{name}-apf10.jsonl") if r["policy"] == "apf-c04"]
                assert len(old) == 60 and {safety.key(r) for r in old} == set(
                    product(FAMILIES, MATCHED, ("apf-c04",)))
                all_rows = rows+old
                item["families"] = {f: {"layer_on": safety.breakdown([r for r in all_rows if r["family"] == f]),
                                          "layer_off": flags(baseline[f, i, "apf-c04"] for i in TUNING)}
                                    for f in FAMILIES}
            write_json(folder/"assessment.json", item)
            sensitivity[name] = item
    choice = safety.select(candidates)
    if not all(row["complete"] for row in sensitivity.values()):
        choice.update(phase="paused_incomplete", selected=None)
    count = sum(r["scored"] for r in (*candidates.values(), *sensitivity.values()))
    assert count <= CAPS["A"]
    return choice | {"candidates": candidates, "apf_sensitivity_only": sensitivity, "scored_new": count}


def apf_assessment(rows):
    result = apf.score(rows, FAMILIES, TUNING)
    result["eligible_original_six_family_gate"] = result["eligible"]
    result["eligible"] = all(not gated(result["families"][family]) for family in MAIN)
    return result


def run_b():
    out = OUT/"B"
    _, c04 = refs()
    on = [r for r in c04 if "outcome" in r]
    candidates = {"C04": apf_assessment(on) | {"complete": True, "historical": True, "scored": 300}}
    with pool() as executor:
        for name, changes in APF.items():
            event("B", "evaluate", candidate=name)
            folder = out/name
            config = replace(APFConfig(attraction_limit=1.), **changes)
            cases = [(family, layout, name) for layout, family in product(TUNING, FAMILIES)]
            rows, stats = extend_journal(executor, cases, folder, apf_trial, config)
            item = stats | {"configuration": asdict(config)}
            if stats["complete"]:
                item.update(apf_assessment(rows))
            write_json(folder/"assessment.json", item)
            candidates[name] = item
    count = sum(r["scored"] for r in candidates.values() if not r.get("historical"))
    assert count <= CAPS["B"]
    return safety.select(candidates) | {"candidates": candidates, "scored_new": count}


@lru_cache(maxsize=1)
def load_probe_policy(folder, step):
    candidates = [base for base in (folder, folder/"older-checkpoints")
                  if (base/f"checkpoint-{step:06d}"/"manifest.json").is_file()]
    base, = candidates
    entry = read_json(base/f"checkpoint-{step:06d}"/"manifest.json")
    assert entry["decisions"] == step and entry["curriculum"]["environment_version"] == "v3"
    return safety.load_policy(base, entry)


def probe_trial(case, spec, folder):
    source, step = spec
    model, normalizer = load_probe_policy(source, step)
    def predict(obs):
        return model.predict(normalizer.normalize_obs(obs), deterministic=True)[0]
    return safety.rollout(case, folder, predict, None)


def run_probe(variant, stage, seed):
    spec = PPO[variant]
    total = spec["stops"][-1]
    out = OUT/"C"/variant/stage/f"seed-{seed}"
    family = probe.FAMILIES[stage]
    metadata = {"stage": stage, "training_seed": seed, "families": [family], "weights": [1.],
                "stage_budget": total, "observation_version": "v2", "environment_version": "v3",
                "initialization": "fresh", "algorithm": probe.PPO, "variant": variant,
                "reward": asdict(spec["reward"]), "evaluation_checkpoints": list(spec["stops"])}
    options = {"families": (family,), "family_weights": (1.,), "reward": spec["reward"],
               "slew_delta": .5, "retry_startup": True, "observation_version": "v2",
               "environment_version": "v3", "startup_telemetry": out/"startup-telemetry.jsonl"}
    saved = checkpoints(out)
    if not saved or saved[-1]["decisions"] < total:
        event("C", "train", candidate=variant, family=stage, seed=seed, target=total)
        runner = runpy.run_path(str(Path(__file__).with_name("task13-9-ppo-smoke.py")))
        runner["train"](argparse.Namespace(
            output=out, workers=WORKERS, decisions=total, checkpoint_every=5000, segment_end=total,
            scale=.25, validation_workers=0, curriculum=metadata, algorithm_options=probe.PPO,
            evaluation_seeds=TUNING, environment_options=options,
        ))
    with pool() as executor:
        for step in spec["stops"]:
            event("C", "evaluate", candidate=variant, family=stage, seed=seed, target=step)
            directory = out/f"evaluation-{step:06d}"
            cases = [(family, layout, f"ppo-{seed}") for layout in TUNING]
            rows, stat = extend_journal(executor, cases, directory, probe_trial, (out, step))
            assessed = stat | {"step": step, "family": stage, "training_seed": seed}
            if stat["complete"]:
                counts = Counter(r["outcome"] for r in rows)
                values = {"counts": counts, "strict_success": counts["goal"], "valid": len(rows),
                          "lower_boundary": sum(r["terminal"]["identifier"] == "z_min" and
                                                r["outcome"] == "flight_boundary" for r in rows)}
                # Apply the same guardrails again at the proposed longer endpoint.
                gate_step = 100_000 if step == total else step
                assessed.update(probe.score(values, stage, seed, gate_step))
                assessed.update(outcomes=dict(counts), descriptive=flags(r["outcome"] for r in rows))
            write_json(directory/"assessment.json", assessed)
            if not stat["complete"]:
                raise RuntimeError(f"Incomplete PPO evaluation at {step}")
    write_json(out/"complete.json", metadata)


def ppo_metrics(rows_by_family_seed):
    blocks = []
    for block in range(5):
        samples = []
        for rows in rows_by_family_seed:
            part = [r for r in rows if r["layout"] % 5 == block]
            assert len(part) == 10
            samples.append((mean(r["outcome"] in apf.VIOLATIONS for r in part),
                            mean(r["outcome"] == "goal" for r in part),
                            sum(r["policy_ns"]+r["step_ns"] for r in part)
                            / sum(r["decisions"] for r in part)/1e6))
        blocks.append(tuple(map(mean, zip(*samples, strict=True))))
    return {k: {"mean": mean(v), "spread": max(v)-min(v)}
            for k, v in zip(apf.METRICS, zip(*blocks, strict=True), strict=True)}


def run_c():
    out = OUT/"C"
    out.mkdir(exist_ok=True)
    jobs = [(f"{variant}/{stage}", seed)
            for variant, stage, seed in product(PPO, probe.FAMILIES, probe.SEEDS)]

    def invoke(name, seed, folder):
        variant, stage = name.split("/")
        with (folder/"replica.log").open("ab") as stream:
            return subprocess.run([sys.executable, "-Bu", str(Path(__file__)), "--replica",
                                   variant, stage, str(seed)], stdout=stream, stderr=subprocess.STDOUT,
                                  check=False).returncode

    plan = {"variants": {n: {"stops": list(v["stops"]), "reward": asdict(v["reward"])} for n,v in PPO.items()},
            "layouts": list(TUNING), "workers": WORKERS}
    schedule(out, plan, invoke, jobs=jobs)
    comparisons = {}
    total_scored = 0
    disagree = []
    for variant, spec in PPO.items():
        evidence = {}
        samples = []
        seed_gates = {}
        for stage, seed in product(probe.FAMILIES, probe.SEEDS):
            folder = out/variant/stage/f"seed-{seed}"
            points = {}
            for step in spec["stops"]:
                evaluation = folder/f"evaluation-{step:06d}"
                result = evaluation/"assessment.json"
                scored = [row for row in read_rows(evaluation/"episodes.jsonl") if "outcome" in row]
                total_scored += len(scored)
                if result.is_file():
                    points[str(step)] = read_json(result)
                if step == 100000 and len(scored) == 50:
                    samples.append(scored)
            complete = (folder/"complete.json").is_file()
            passes = complete and all(points[str(point)]["gate_pass"] is True
                                      for point in {100000, spec["stops"][-1]})
            seed_gates[stage, seed] = passes
            saved = checkpoints(folder)
            evidence[f"{stage}/seed-{seed}"] = {
                "complete": complete, "failed_twice": (folder/"failed_twice.json").is_file(),
                "passes": passes, "checkpoints": points,
                "checkpointed_decisions": saved[-1]["decisions"] if saved else 0,
                "rollout_decisions_with_retries": sum(r["rollout_decisions"] for r in read_rows(folder/"rollouts.jsonl")),
            }
        if any(seed_gates[stage, 0] != seed_gates[stage, 1] for stage in probe.FAMILIES):
            disagree.append(variant)
        row = {"replicas": evidence, "complete": all(x["complete"] for x in evidence.values()),
               "eligible": all(seed_gates.values())}
        if len(samples) == 4:
            row["metrics"] = ppo_metrics(samples)
        comparisons[variant] = row
    assert total_scored <= CAPS["C"]
    result = safety.select(comparisons)
    # The 13.20 owner-review rule applies when seeds disagree.
    if disagree and result["phase"] not in ("paused_incomplete", "paused_cycle", "paused_tie"):
        result.update(phase="paused_seed_disagreement", selected=None)
    if result["selected"] is not None:
        result["phase"] = "probe_candidate_pending_approval"
    return result | {"candidates": comparisons, "seed_disagreement": disagree,
                     "scored_new": total_scored, "full_chain": "requires_owner_approval"}


def queue():
    plan = {"order": ["A", "B", "C"], "caps": CAPS, "estimate_s": ESTIMATES_S,
            "layers": {n: asdict(c) for n,c in LAYER.items()},
            "apf": APF, "ppo": {n: {"stops": list(v["stops"]), "reward": asdict(v["reward"])} for n,v in PPO.items()},
            "tuning_layouts": list(TUNING), "matched_layouts": list(MATCHED), "workers": WORKERS,
            "confirmation": "closed"}
    path = OUT/"plan.json"
    if path.is_file() and read_json(path) != plan:
        raise RuntimeError("Saved queue plan differs from the registered run")
    write_json(path, plan)
    print("Task 15.0 registered TUNING queue started", flush=True)
    totals = {}
    for name, track in (("A", run_a), ("B", run_b), ("C", run_c)):
        summary = OUT/name/"summary.json"
        if summary.is_file():
            row = read_json(summary)
        else:
            event(name, "start")
            start = monotonic()
            row = track()
            row["last_session_wall_s"] = monotonic()-start
            write_json(summary, row)
        totals[name] = {k: row[k] for k in ("phase", "scored_new", "selected")}
        if row["phase"].startswith("paused"):
            write_json(OUT/"summary.json", {"tracks": totals, "blocking_track": name, "approval": "required"})
            event(name, row["phase"], owner_review=True, ties=row.get("ties"), cycle=row.get("cycle"))
            return
        event(name, row["phase"], candidate=row["selected"], scored=row["scored_new"])
    write_json(OUT/"summary.json", {"tracks": totals, "confirmation": "not_dispatched"})
    event("queue", "finished")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replica", nargs=3, metavar=("VARIANT", "FAMILY", "SEED"))
    args = parser.parse_args()
    if args.replica:
        variant, stage, seed = args.replica
        if variant not in PPO or stage not in probe.FAMILIES or seed not in ("0", "1"):
            parser.error("Replica is outside the registered plan")
        run_probe(variant, stage, int(seed))
    else:
        queue()


if __name__ == "__main__":
    main()
