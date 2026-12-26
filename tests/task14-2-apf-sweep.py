"""Run only the two registered APF TUNING rounds."""

from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict, replace
from hashlib import sha256
import json
from multiprocessing import get_context
from pathlib import Path
import runpy
from statistics import mean
from time import perf_counter

from task13_9_checkpoint import append_row, read_rows, write_json
from uav_avoidance.apf import APFConfig
from uav_avoidance.environment import FaultBudget, SimulationFault
from uav_avoidance.functional_scenarios_v2 import catalog

OUTPUT = Path("/evidence")
SANITY = Path("/workspace/sanity")
SANITY_RUNNER = None
WORKERS = 8
CONFIGS = {
    "C00": {},
    "C01": {"attraction_gain": .45}, "C02": {"attraction_gain": 1.30},
    "C03": {"attraction_limit": .55}, "C04": {"attraction_limit": 1.},
    "C05": {"velocity_damping": 0.}, "C06": {"velocity_damping": .70},
    "C07": {"repulsion_gain": .55}, "C08": {"repulsion_gain": 1.65},
    "C09": {"influence_m": .50}, "C10": {"influence_m": 1.20},
    "C11": {"closing_lookahead_s": 0.}, "C12": {"closing_lookahead_s": 1.40},
    "C13": {"zone_multiplier": 1.}, "C14": {"zone_multiplier": 1.80},
    "C15": {"altitude_gain": .30}, "C16": {"altitude_gain": 1.25},
    "C17": {"gap_gain": .40}, "C18": {"gap_gain": 1.40},
    "C19": {"escape_mode": "tangent"}, "C20": {"escape_mode": "seeded"},
}
VIOLATIONS = {"physical_collision", "restricted_zone", "flight_boundary"}
METRICS = ("violation_rate", "strict_success_rate", "decision_latency_ms")


def episode(family, seed, log, config, *, confirmation=False):
    global SANITY_RUNNER
    if SANITY_RUNNER is None:
        SANITY_RUNNER = runpy.run_path(str(Path(__file__).with_name("task14-1-apf-sanity.py")))["run_episode"]
    assert (200050 <= seed <= 200099) if confirmation else (200000 <= seed <= 200049)
    started = perf_counter()
    try:
        result = SANITY_RUNNER((family, seed, log, config))
    except SimulationFault as error:
        result = {"family": family, "seed": seed, "fault": str(error), "fault_episode": False}
    except RuntimeError as error:
        # The existing runner raises on an active simulator fault or missing terminal.
        result = {"family": family, "seed": seed, "fault": str(error), "fault_episode": True}
    return result | {"worker_elapsed_s": perf_counter()-started}


def key(row):
    return row["family"], row["seed"]


def import_sanity(folder):
    path = folder/"episodes.jsonl"
    prior = read_rows(path)
    recorded = {key(row) for row in prior if "outcome" in row}
    if all((family["id"], seed) in recorded for family in catalog()["families"]
           for seed in range(200000, 200010)):
        return
    raw = (SANITY/"sanity.jsonl").read_bytes()
    summary = json.loads((SANITY/"sanity.summary.json").read_text())
    rows = [json.loads(line) for line in raw.splitlines()]
    assert sha256(raw).hexdigest() == summary["raw_sanity_sha256"]
    assert summary["config"] == asdict(APFConfig()) and summary["workers"] == WORKERS
    assert len(rows) == len({key(row) for row in rows}) == 60
    assert all(200000 <= row["seed"] < 200010 and "outcome" in row for row in rows)
    for row in rows:
        if key(row) not in recorded:
            append_row(path, row | {"source": "task14-1-default-sanity"})
    print("C00: restored the 60 scored default sanity cases", flush=True)


def score(rows, families, seeds):
    metrics_by_block = []
    for block in range(5):
        by_family = []
        for family in families:
            group = [row for row in rows if row["family"] == family and row["seed"] % 5 == block]
            by_family.append((mean(row["outcome"] in VIOLATIONS for row in group),
                              mean(row["outcome"] == "goal" for row in group),
                              sum(sum(row["decision_ms"])+sum(row["step_ms"]) for row in group)
                              / sum(row["decisions"] for row in group)))
        metrics_by_block.append(dict(zip(METRICS, map(mean, zip(*by_family)), strict=True)))
    result = {}
    for metric in METRICS:
        values = [row[metric] for row in metrics_by_block]
        result[metric] = {"mean": mean(values), "spread": max(values)-min(values)}
    per_family = {}
    for family in families:
        group = [row for row in rows if row["family"] == family]
        counts = Counter(row["outcome"] for row in group)
        n = len(seeds)
        per_family[family] = {"counts": dict(counts), "non_solving": 2*counts["timeout"] >= n,
                              "collapse": 5*counts["goal"] <= n,
                              "mean_policy_ms": sum(sum(r["decision_ms"]) for r in group)
                              /sum(r["decisions"] for r in group)}
    return {"metrics": result, "blocks": metrics_by_block, "families": per_family,
            "eligible": all(not (row["non_solving"] or row["collapse"]) for row in per_family.values())}


def compare(a, b):
    for metric in METRICS:
        x, y = a["metrics"][metric], b["metrics"][metric]
        difference = x["mean"]-y["mean"]
        if abs(difference) <= max(x["spread"], y["spread"]) + 1e-12:
            continue
        better = difference > 0 if metric == "strict_success_rate" else difference < 0
        return -1 if better else 1
    return 0


def rank(results):
    ranks = []
    remaining = sorted(results)
    while remaining:
        top = [name for name in remaining if not any(compare(results[other], results[name]) < 0
                                                      for other in remaining if name != other)]
        if not top:
            return ranks, remaining  # Pairwise tolerance can leave a comparison cycle.
        ranks.append(top)
        remaining = [name for name in remaining if name not in top]
    return ranks, []


def evaluate_candidate(pool, name, stage, families, seeds, *, output=OUTPUT):
    folder = output/name
    folder.mkdir(exist_ok=True)
    if name == "C00":
        import_sanity(folder)
    config = replace(APFConfig(), **CONFIGS[name])
    write_json(folder/"configuration.json", asdict(config))
    path = folder/"episodes.jsonl"
    status = folder/f"{stage}.json"
    if status.exists():
        return json.loads(status.read_text())
    log = folder/"worker-faults.jsonl"
    target = [(family, seed) for seed in seeds for family in families]
    recorded = [row for row in read_rows(path) if key(row) in target]
    good = {key(row):row for row in recorded if "outcome" in row}
    failed = Counter(key(row) for row in recorded if "fault" in row)
    for attempt in range(2):
        budget = FaultBudget(.005)
        remaining = [case for case in target if case not in good and failed[case]<2]
        pending = {}

        def fill():
            while remaining and len(pending)<WORKERS and not budget.exceeded:
                family, seed = remaining.pop(0)
                pending[pool.submit(episode, family, seed, log, config)] = (family, seed)

        fill()
        while pending:
            finished, _ = wait(pending, return_when=FIRST_COMPLETED)
            for future in finished:
                case = pending.pop(future)
                row = future.result()
                assert key(row) == case
                append_row(path, row)
                if "fault" in row:
                    budget.record(True, episode=row["fault_episode"])
                    failed[case] += 1
                    if failed[case] < 2:
                        remaining.append(case)
                else:
                    budget.record(False)
                    if row["startup_retry"]:
                        budget.record(True, episode=False)
                    good[case] = row
            fill()
        if not budget.exceeded or not remaining:
            break
        append_row(folder/"attempts.jsonl", {"phase": stage, "attempt": attempt, "status": "fault_budget",
                                            "faults": budget.attempt_faults, "episodes": budget.attempt_episodes})
    complete = len(good)==len(target)
    result = {"name": name, "complete": complete, "scored": len(good), "required": len(target),
              "unresolved": [case for case in target if case not in good],
              "decisions": sum(row["decisions"] for row in good.values()),
              "worker_elapsed_s": sum(row.get("worker_elapsed_s",0.) for row in good.values()),
              "startup_retries": sum(bool(row.get("startup_retry")) for row in good.values()),
              "failed_episode_attempts": sum(failed.values())}
    if complete:
        result.update(score(list(good.values()),families,seeds))
    write_json(status,result)
    return result


def main():
    families = [row["id"] for row in catalog()["families"]]
    plan = {"configs": CONFIGS, "families": families, "workers": WORKERS, "screening": [200000,200019],
            "full": [200000,200049], "finalists_cap": 6, "scored_cap": 3600, "estimate_s": 9000}
    target = OUTPUT/"plan.json"
    if target.exists() and json.loads(target.read_text())!=plan:
        raise ValueError("Existing launch plan differs")
    write_json(target,plan)
    print("Task 14.2 scheduler started", flush=True)
    data={}
    with ProcessPoolExecutor(max_workers=WORKERS,mp_context=get_context("spawn")) as pool:
        for name in CONFIGS:
            write_json(OUTPUT/"phase.json",{"phase":"screen","candidate":name})
            print(f"screen {name}", flush=True)
            data[name]=evaluate_candidate(pool,name,"screen",families,range(200000,200020))
        ranks, unresolved = rank({name: row for name,row in data.items() if row["complete"]})
        finalists=[]
        cutoff=False
        for tied in ranks:
            if len(finalists)+len(tied)>6:
                cutoff=True
                break
            finalists.extend(tied)
            if len(finalists)==6:
                break
        if unresolved and len(finalists)<6:
            cutoff=True
        write_json(OUTPUT/"screening-ranking.json",{
            "ranks":ranks,"unresolved_comparisons":unresolved,"above_cutoff":finalists,
            "paused_at_cutoff":cutoff,"incomplete":[name for name,row in data.items() if not row["complete"]]})
        if cutoff:
            write_json(OUTPUT/"phase.json",{"phase":"paused_cutoff","above_cutoff":finalists})
            print("Unresolved finalist cutoff. Reserved episodes remain pending.",flush=True)
            return
        finalists_data={}
        for name in finalists:
            write_json(OUTPUT/"phase.json",{"phase":"full","candidate":name})
            print(f"full {name}",flush=True)
            finalists_data[name]=evaluate_candidate(pool,name,"full",families,range(200000,200050))
    eligible={name:row for name,row in finalists_data.items() if row["complete"] and row["eligible"]}
    ranks,unresolved=rank(eligible)
    chosen=ranks[0][0] if ranks and len(ranks[0])==1 else None
    scored=sum(row["scored"] for row in data.values())+sum(row["scored"]-data[name]["scored"]
                                                          for name,row in finalists_data.items())
    assert scored<=3600
    write_json(OUTPUT/"summary.json",{"screen":data,"finalists":finalists_data,"ranks":ranks,
              "unresolved_comparisons":unresolved,"selected":chosen,"scored":scored,
              "confirmation":"pending_approval"})
    write_json(OUTPUT/"phase.json",{"phase":"finished"})
    print("Task 14.2 TUNING scheduler finished",flush=True)


if __name__ == "__main__":
    main()
