"""Resume the six approved APF finalists and guard any one-shot confirmation."""

from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from dataclasses import asdict, replace
from datetime import datetime, timezone
from hashlib import sha256
from importlib import import_module
import itertools
import json
import os
from multiprocessing import get_context
from pathlib import Path

from task13_9_checkpoint import append_row, read_rows, write_json
from uav_avoidance.apf import APFConfig
from uav_avoidance.environment import FaultBudget

OUT = Path("/evidence")
SCREEN = Path("/workspace/screening")
TUNING = range(200000, 200050)
CONFIRMATION = range(200050, 200100)
WORKERS = 8


def event(phase, **details):
    append_row(OUT/"events.jsonl", {"phase": phase, "utc": datetime.now(timezone.utc).isoformat(), **details})


def advance(screen, limit=6):
    def order(name):
        metrics = screen[name]["metrics"]
        return (metrics["violation_rate"]["mean"], -metrics["strict_success_rate"]["mean"],
                metrics["decision_latency_ms"]["mean"])

    ordered = sorted(screen, key=order)
    if order(ordered[limit-1]) == order(ordered[limit]):
        raise RuntimeError("Exact pooled point tie across the amended cutoff")
    return ordered[:limit]


def one_shot_confirmation(pool, candidate, config, families, baseline):
    folder = OUT/"confirmation"
    folder.mkdir(exist_ok=True)
    contract = {"candidate": candidate, "configuration": asdict(config),
                "tuning_sha256": sha256((OUT/"tuning-summary.json").read_bytes()).hexdigest(),
                "layout_range": [200050, 200099]}
    lock = folder/"frozen-selection.json"
    if lock.is_file() and json.loads(lock.read_text()) != contract:
        raise RuntimeError("Confirmation selection differs from its frozen record")
    write_json(lock, contract)
    rows = folder/"episodes.jsonl"
    issued = folder/"dispatch.jsonl"
    # A durable dispatch record prevents a repeat after an interrupted confirmation.
    dispatched = {(r["family"], r["seed"]) for r in read_rows(issued)}
    remaining = [(family, seed) for seed in CONFIRMATION for family in families
                 if (family, seed) not in dispatched]
    write_json(OUT/"phase.json", {"phase": "confirmation", "candidate": candidate})
    budget = FaultBudget(.005)
    pending = {}

    def fill():
        while remaining and len(pending) < WORKERS and not budget.exceeded:
            family, seed = remaining.pop(0)
            append_row(issued, {"family": family, "seed": seed})
            pending[pool.submit(baseline["episode"], family, seed, folder/"worker-faults.jsonl",
                                config, confirmation=True)] = (family, seed)

    fill()
    while pending:
        done, _ = wait(pending, return_when=FIRST_COMPLETED)
        for future in done:
            case = pending.pop(future)
            r = future.result()
            assert baseline["key"](r) == case
            append_row(rows, r)
            if "fault" in r:
                budget.record(True, episode=r["fault_episode"])
            else:
                budget.record(False)
                if r["startup_retry"]:
                    budget.record(True, episode=False)
        fill()
    recorded = read_rows(rows)
    scored = [r for r in recorded if "outcome" in r]
    complete = len(scored) == 300
    result = {"selection": contract, "complete": complete, "valid": len(scored),
              "required": 300, "failed": len(recorded)-len(scored)}
    if complete:
        result["metrics"] = baseline["score"](scored, families, CONFIRMATION)
    write_json(folder/"summary.json", result)
    return complete


def main():
    baseline = vars(import_module("task14-2-apf-sweep"))
    screen_plan = json.loads((SCREEN/"plan.json").read_text())
    expected = baseline["CONFIGS"]
    assert screen_plan["configs"] == expected and screen_plan["workers"] == WORKERS
    families = screen_plan["families"]
    screen = {name: json.loads((SCREEN/name/"screen.json").read_text()) for name in expected}
    assert all(row["complete"] and row["scored"] == 120 for row in screen.values())
    finalists = advance(screen)
    plan = {"finalists": finalists, "families": families, "screen_scored": 2520,
            "reserved": 1080, "worker_count": WORKERS}
    p = OUT/"plan.json"
    if p.is_file() and json.loads(p.read_text()) != plan:
        raise RuntimeError("Finalist plan differs from the restart plan")
    write_json(p, plan)
    print("Task 14.4 finalist scheduler started", flush=True)
    event("session_start", finalists=finalists)
    with ProcessPoolExecutor(max_workers=WORKERS, mp_context=get_context("spawn")) as pool:
        all_results = {}
        for name in finalists:
            folder = OUT/name
            folder.mkdir(exist_ok=True)
            target = folder/"episodes.jsonl"
            if not target.is_file():
                source = (SCREEN/name/"episodes.jsonl").read_bytes()
                scratch = folder/"screen-import.tmp"
                with scratch.open("wb") as stream:
                    stream.write(source)
                    stream.flush()
                    os.fsync(stream.fileno())
                scratch.replace(target)
                baseline["write_json"](folder/"screen-origin.json", {"sha256": sha256(source).hexdigest()})
            write_json(OUT/"phase.json", {"phase": "full", "candidate": name})
            print(f"full {name}", flush=True)
            event("candidate_start", candidate=name)
            all_results[name] = baseline["evaluate_candidate"](pool, name, "full", families, TUNING, output=OUT)
            event("candidate_end", candidate=name, scored=all_results[name]["scored"])
        eligible = {n:r for n,r in all_results.items() if r["complete"] and r["eligible"]}
        ranks, unresolved = baseline["rank"](eligible)
        selected = ranks[0][0] if ranks and len(ranks[0]) == 1 else None
        ties = [[a,b] for a,b in itertools.combinations(eligible,2)
                if baseline["compare"](eligible[a],eligible[b]) == 0]
        full_ties = [[a,b] for a,b in itertools.combinations(
            (name for name,row in all_results.items() if row["complete"]),2)
            if baseline["compare"](all_results[a],all_results[b]) == 0]
        added = [row for n in finalists for row in read_rows(OUT/n/"episodes.jsonl") if row["seed"] >= 200020]
        scored = [row for row in added if "outcome" in row]
        assert len(scored) <= 1080
        ledger = {"configurations": 21, "scored_tuning": 2520+len(scored),
                  "screen_decisions": sum(r["decisions"] for r in screen.values()),
                  "added_decisions": sum(r["decisions"] for r in scored),
                  "screen_worker_seconds": sum(r["worker_elapsed_s"] for r in screen.values()),
                  "expansion_worker_seconds": sum(r.get("worker_elapsed_s",0.) for r in added),
                  "screen_created_utc": json.loads((SCREEN/"launch.json").read_text())["created_utc"],
                  "screen_completed_utc": (SCREEN/"completed-utc.txt").read_text().strip(),
                  "failed_expansion_attempts": len(added)-len(scored)}
        tuning = {"finalists": all_results, "eligible": list(eligible), "ranks": ranks,
                  "unresolved_comparisons": unresolved, "eligible_pairwise_ties": ties,
                  "complete_finalist_pairwise_ties": full_ties,
                  "selected": selected, "effort": ledger}
        result_path = OUT/"tuning-summary.json"
        if result_path.is_file() and json.loads(result_path.read_text()) != tuning:
            raise RuntimeError("Saved TUNING selection differs from its restart calculation")
        write_json(result_path, tuning)
        if selected is None:
            status = "paused_final_tie" if eligible else "finished_no_eligible"
        else:
            event("confirmation_start", candidate=selected)
            completed = one_shot_confirmation(pool, selected, replace(APFConfig(), **expected[selected]), families,
                                              baseline)
            status = "finished_confirmed" if completed else "finished_confirmation_incomplete"
            event("confirmation_end", candidate=selected, complete=completed)
    write_json(OUT/"phase.json", {"phase": status, "selected": selected})
    write_json(OUT/"summary.json", tuning | {"phase": status})
    event("session_end", status=status)
    print(f"Task 14.4 scheduler ended: {status}", flush=True)


if __name__ == "__main__":
    main()
