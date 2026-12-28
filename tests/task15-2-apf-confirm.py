"""Apply the committed Track B tie-break, then guard one confirmation pass."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, replace
from hashlib import file_digest
from importlib import import_module
from itertools import combinations
import json
from multiprocessing import get_context
import os
from pathlib import Path
import subprocess
from time import perf_counter

METRICS = ("violation_rate", "strict_success_rate", "decision_latency_ms")
EPS = 1e-12
ROOT = Path("results/task15-0-improvement")
REVIEW = Path("results/task15-1-track-b-review")
EVIDENCE = Path("results/task15-2-track-b-closure")
PROTOCOL = "docs/task15-0-improvement-round-protocol.md"
FAMILIES = ("s1_static", "s2_narrow_passage", "s3_encounter", "s4_side_crossing",
            "s5_multiple_threat", "x1_restricted_zone")


def read(path):
    return json.loads(path.read_text())


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def rank(items, compare):
    tiers, remaining = [], sorted(items)
    while remaining:
        top = [a for a in remaining if not any(compare(b,a)<0 for b in remaining if a!=b)]
        if not top:
            return tiers, remaining
        tiers.append(top)
        remaining = [a for a in remaining if a not in top]
    return tiers, []


def preference(metric, difference):
    if abs(difference) <= EPS:
        return 0
    return -1 if (difference > 0) == (metric == "strict_success_rate") else 1


def registered(a, b):
    for metric in METRICS:
        left, right = a["metrics"][metric], b["metrics"][metric]
        diff = left["mean"]-right["mean"]
        if abs(diff) > max(left["spread"], right["spread"])+EPS:
            return preference(metric, diff)
    return 0


def votes(a, b):
    paired = list(zip(a["blocks"], b["blocks"], strict=True))
    assert len(paired) == 5
    data = {}
    for metric in METRICS:
        choices = [preference(metric, x[metric]-y[metric]) for x,y in paired]
        data[metric] = {"left": choices.count(-1), "right": choices.count(1), "tied": choices.count(0)}
    return data


def first_winning_vote(tallies):
    for counts in tallies.values():
        if counts["left"] != counts["right"]:
            return -1 if counts["left"] > counts["right"] else 1
    return 0


def select():
    commit = subprocess.check_output(["git","log","-1","--format=%H","--",PROTOCOL], text=True).strip()
    approved = subprocess.check_output(["git","show",f"{commit}:{PROTOCOL}"])
    if approved != Path(PROTOCOL).read_bytes() or b"POST-HOC amendment for the Track B tie" not in approved:
        raise RuntimeError("Commit the approved amendment before computing the selection")
    prior = read(REVIEW/"audit.json")
    for name, expected in prior["input_sha256"].items():
        if digest(Path(name)) != expected:
            raise RuntimeError(f"Audited TUNING file changed: {name}")
    launch = read(ROOT/"launch.json")
    reference = Path(launch["snapshot"])/"references"/"C04.jsonl"
    assert digest(reference) == launch["reference_sha256"]["C04.jsonl"] == prior["reference_sha256"]["C04.jsonl"]
    old_path = ROOT/"B/summary.json"
    old = read(old_path)
    phase = read(ROOT/"phase.json")
    assert old["phase"] == phase["phase"] == "paused_tie" and old["selected"] is None
    assert not old["cycle"] and phase["track"] == "B" and phase["owner_review"]
    plan = read(ROOT/"plan.json")
    assert plan["tuning_layouts"] == list(range(200000,200050))
    candidates = old["candidates"]
    assert set(candidates) == {"C04", *plan["apf"]}
    assert all(row["complete"] and row["scored"] == 300 for row in candidates.values())
    eligible = {name: row for name,row in candidates.items() if all(
        not (row["families"][f]["collapse"] or row["families"][f]["non_solving"])
        for f in FAMILIES[:-1])}
    assert set(eligible) == set(old["eligible"])
    base = lambda a,b: registered(eligible[a],eligible[b])
    original_pairs = [[a,b] for a,b in combinations(sorted(eligible),2) if not base(a,b)]
    assert original_pairs == sorted(old["ties"]) == sorted(phase["ties"]) == prior["registered_tie_edges"]
    original, unresolved = rank(eligible,base)
    assert original == old["ranks"] and not unresolved
    paired = {(a,b): votes(eligible[a],eligible[b]) for a,b in original_pairs}
    def compare(a,b):
        strict = base(a,b)
        if strict:
            return strict
        if (a,b) in paired:
            return first_winning_vote(paired[a,b])
        return -first_winning_vote(paired[b,a])
    tiers, cycle = rank(eligible,compare)
    ties = [[a,b] for a,b in combinations(sorted(eligible),2) if not compare(a,b)]
    winner = tiers[0][0] if tiers and len(tiers[0]) == 1 and not cycle and not ties else None
    result = {"amendment_commit": commit, "protocol_sha256": digest(Path(PROTOCOL)),
              "original_source": launch["source_commit"], "original_tuning_sha256": digest(old_path),
              "original_ranks": original, "original_ties": original_pairs,
              "paired_votes": [{"pair": list(pair), "votes": tally} for pair,tally in paired.items()],
              "final_ranks": tiers, "unresolved_ties": ties, "cycle": cycle, "selected": winner,
              "families": list(FAMILIES), "confirmation_layouts": [200050,200099],
              "configuration": candidates[winner]["configuration"] if winner in plan["apf"] else None,
              "tuning_by_family": candidates[winner]["families"] if winner else None}
    EVIDENCE.mkdir(parents=True,exist_ok=True)
    lock = EVIDENCE/"tuning-summary.json"
    if lock.is_file() and read(lock) != result:
        raise RuntimeError("Refusing to replace the frozen TUNING selection")
    if not lock.is_file():
        tmp = lock.with_suffix(".tmp")
        with tmp.open("x") as stream:
            json.dump(result,stream,indent=2)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        tmp.rename(lock)
    print(json.dumps(result,indent=2),flush=True)


def confirm():
    from task13_9_checkpoint import write_json
    from uav_avoidance.apf import APFConfig
    out = Path("/evidence")
    baseline = import_module("task14-2-apf-sweep")
    finalist = import_module("task14-4-apf-finalists")
    runner = import_module("task15-0-improvement")
    selection = read(out/"tuning-summary.json")
    current = Path("/approval/protocol.md")
    if digest(current) != selection["protocol_sha256"]:
        raise RuntimeError("Confirmation protocol differs from the frozen approval")
    chosen = selection["selected"]
    if chosen is None or selection["unresolved_ties"] or selection["cycle"]:
        raise RuntimeError("Confirmation requires one frozen selection")
    config = replace(APFConfig(attraction_limit=1.), **runner.APF[chosen])
    assert asdict(config) == selection["configuration"] and selection["families"] == list(FAMILIES)
    assert selection["confirmation_layouts"] == [200050,200099]
    if (out/"confirmation/dispatch.jsonl").exists() or (out/"confirmation-run.json").exists():
        raise RuntimeError("This confirmation pass was already dispatched")
    print(f"Starting one-shot confirmation for {chosen}",flush=True)
    start = perf_counter()
    with ProcessPoolExecutor(max_workers=8,mp_context=get_context("spawn")) as pool:
        complete = finalist.one_shot_confirmation(pool, chosen, config, FAMILIES, vars(baseline))
    journal = out/"confirmation/episodes.jsonl"
    write_json(out/"confirmation-run.json", {"selected": chosen, "complete": complete,
               "wall_s": perf_counter()-start, "episodes_sha256": digest(journal) if journal.is_file() else None,
               "selection_sha256": digest(out/"tuning-summary.json")})
    print(f"One-shot confirmation complete: {complete}",flush=True)
    return int(not complete)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=("select","confirm"))
    args = parser.parse_args()
    if args.mode == "select":
        select()
    else:
        raise SystemExit(confirm())
