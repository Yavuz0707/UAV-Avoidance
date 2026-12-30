"""Read-only integrity and TUNING table audit for Task 13.22."""

import argparse
from collections import Counter
import csv
from datetime import datetime
import itertools
import json
from pathlib import Path
import runpy

import torch


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--p02-chain",action="store_true",help="Audit the Task 15.4 schedule")
    args=parser.parse_args()
    torch.set_num_threads(1)
    helpers=runpy.run_path("tests/task13-21-audit.py")
    read,records,verify=(helpers[k] for k in ("read","records","verify_checkpoint"))
    root,out=args.root,args.output
    plan=read(root/"plan.json")
    expected={"S1":150000,"S2":100000,"S3":100000,"S4":100000,"S5":150000,"X1":50000}
    if args.p02_chain:
        expected["S2"]=150000
        assert plan["chain"]=="P02 chain" and plan["planned_scored_tuning"]==3200
    stages=list(expected)
    assert plan["stage_budgets"]==expected and plan["seeds"]==list(range(5)) and plan["workers"]==8
    assert plan["environment_version"]=="v3" and plan["observation_version"]=="v2"
    assert plan["validation_seeds"]==list(range(200000,200020))
    assert read(root/"phase.json")=={"phase":"finished"}
    summary=read(root/"summary.json")
    schedule=summary["stages"]
    assert len(schedule)==30 and all(row["status"]=="complete" for row in schedule)
    by_job={(row["stage"],row["seed"]):row for row in schedule}
    assert set(by_job)==set(itertools.product(stages,range(5)))
    evidence={}
    table=[]
    for stage,seed in itertools.product(stages,range(5)):
        folder=root/stage/f"seed-{seed}"
        metadata=read(folder/"complete.json")
        cfg=read(folder/"configuration.json")
        finished=read(folder/"training-summary.json")
        budget=expected[stage]
        detail=plan["stages"][stage]
        names=detail["families"]
        if args.p02_chain:
            assert metadata["chain"]=="P02 chain"
            assert detail["evaluation_checkpoints"]==sorted({50_000,budget})
            assert detail["weights"]==([1.0] if len(names)==1 else [.5/(len(names)-1)]*(len(names)-1)+[.5])
            assert cfg["split"]=="train" and cfg["checkpoints_every_decisions"]==5000
            assert cfg["evaluation_seeds"]==plan["validation_seeds"]
            assert not any((folder/f"{mark}.json").exists() for mark in ("failed_twice","blocked"))
        assert finished["complete"] and finished["actual_decisions"]==budget
        assert metadata["stage"]==stage and metadata["training_seed"]==seed and metadata["stage_budget"]==budget
        assert all(metadata[k]==detail[k] for k in ("weights","families","evaluation_checkpoints"))
        assert metadata["environment_version"]=="v3" and metadata["observation_version"]=="v2"
        assert cfg["curriculum"]==metadata and cfg["ppo"]==metadata["algorithm"]
        assert (cfg["workers"],cfg["n_steps"],cfg["batch_size"],cfg["z_action_scale"])==(8,125,125,.25)
        prior="S1" if stage=="X1" else stages[stages.index(stage)-1] if stage!="S1" else None
        predecessor=evidence[f"{prior}/seed-{seed}"]["final_model_sha256"] if prior else None
        assert metadata["source_sha256"]==predecessor
        assert metadata["initialization"]==("continuation" if prior else "fresh")
        paths=list(folder.glob("checkpoint-*"))+list((folder/"older-checkpoints").glob("checkpoint-*"))
        entries=sorted((verify(folder,path,metadata) for path in paths),key=lambda r:r["decisions"])
        assert [r["decisions"] for r in entries]==list(range(0,budget+1,5000))
        hashes={r["decisions"]:r["hashes"]["ppo"] for r in entries}
        raw=records(folder/"validation.jsonl")
        assert [(r["decisions"],r["family"]) for r in raw]==list(
            itertools.product(detail["evaluation_checkpoints"],names))
        if args.p02_chain:
            assert by_job[stage,seed]["evaluations"]==[{k:v for k,v in r.items() if k!="trials"} for r in raw]
        for r in raw:
            step,family=r["decisions"],r["family"]
            assert r["complete_evaluation"] and r["valid"]==20 and r["faults"]==0
            assert r["subset"]=="TUNING" and r["environment_version"]=="v3" and r["model_sha256"]==hashes[step]
            assert [trial["seed"] for trial in r["trials"]]==plan["validation_seeds"]==r["layout_seeds"]
            traces=records(folder/r["trace_file"])
            assert sorted(t["seed"] for t in traces)==plan["validation_seeds"]
            assert all(t["trace"] and all("position_m" in sample for sample in t["trace"]) for t in traces)
            if args.p02_chain:
                traces_by_seed={t["seed"]:t for t in traces}
                for trial in r["trials"]:
                    t=traces_by_seed[trial["seed"]]
                    assert trial["fault_reason"] is None
                    assert t["outcome"]==trial["outcome"] and t["decisions"]==trial["decisions"]
                    assert t["diagnostics"]["terminal"]==trial["diagnostics"]["terminal"]
                    assert len(t["trace"])==trial["decisions"]+1
            counts=Counter(t["outcome"] for t in r["trials"])
            assert counts==r["counts"]
            assert sum(t["strict_success"] for t in r["trials"])==r["strict_success"]==counts["goal"]
            term=Counter(t["diagnostics"]["terminal"]["identifier"] for t in r["trials"]
                         if t["outcome"]=="flight_boundary")
            lower=term["z_min"]
            assert lower==r["lower_boundary"]==sum(t["lower_boundary"] for t in r["trials"])
            assert r["collapse"]==(counts["goal"]<=4 if step==budget else None)
            assert r["non_solving"]==(counts["timeout"]>=10 if step==budget and family==names[-1] else None)
            table.append(dict(stage=stage,seed=seed,decisions=step,stage_end=step==budget,family=family,
                current=family==names[-1],valid=20,strict_success=counts["goal"],violations=sum(
                    counts[k] for k in ("physical_collision","restricted_zone","flight_boundary")),
                collision=counts["physical_collision"],zone=counts["restricted_zone"],
                boundary=counts["flight_boundary"],lower_boundary=lower,upper_boundary=term["z_max"],
                lateral_boundary=sum(v for k,v in term.items() if k.startswith(("x","y"))),
                lower_share_of_all=lower/20,
                lower_share_of_boundary=lower/counts["flight_boundary"] if counts["flight_boundary"] else None,
                timeouts=counts["timeout"],collapse=r["collapse"],non_solving=r["non_solving"],
                infrastructure_faults=r["infrastructure_faults"],model_sha256=hashes[step]))
            if args.p02_chain:
                table[-1]["scored_evaluation_decisions"]=sum(t["decisions"] for t in r["trials"])
        rollouts=records(folder/"rollouts.jsonl")
        attempts=records(folder/"attempts.jsonl")
        if args.p02_chain:
            assert [r["start_decisions"] for r in attempts]==([0] if budget==50_000 else [0,50_000])
            assert sum(r["rollout_decisions"] for r in rollouts)==budget
        evidence[f"{stage}/seed-{seed}"]=dict(stage=stage,seed=seed,decisions=budget,
             final_model_sha256=hashes[budget],predecessor_sha256=predecessor,checkpoints=entries,
             attempts=[r["start_decisions"] for r in attempts],rollout_decisions=sum(
                 r["rollout_decisions"] for r in rollouts),rollout_s=sum(r["elapsed_s"] for r in rollouts),
             evaluation_s=sum(r["wall_s"] for r in raw))
        print(f"PASS {stage} seed {seed}: {len(entries)} checkpoints, {len(raw)} groups",flush=True)
    required_groups=160 if args.p02_chain else 190
    required_episodes=required_groups*20
    assert len(table)==required_groups and sum(r["valid"] for r in table)==required_episodes
    baselines={(r["family"],r["seed"]):r["strict_success"] for r in table if r["stage_end"] and r["current"]}
    for r in table:
        base=baselines[r["family"],r["seed"]]
        r["earlier_family_reference_success"]=base if not r["current"] else None
        r["earlier_family_change_pp"]=5*(r["strict_success"]-base) if not r["current"] else None
    def store_csv(name,rows):
        with (out/name).open("w",newline="") as stream:
            writer=csv.DictWriter(stream,fieldnames=list(table[0]),lineterminator="\n")
            writer.writeheader()
            writer.writerows(rows)
    store_csv("tuning-per-seed-family.csv",table)
    store_csv("forgetting-per-seed-family.csv",[r for r in table if not r["current"]])
    launch=read(root/"launch.json")
    events=[line.split() for line in (root/"events.log").read_text().splitlines()]
    elapsed=(datetime.fromisoformat(events[-1][0])-datetime.fromisoformat(events[0][0])).total_seconds()
    audit=dict(launch=launch,scheduled_elapsed_s=elapsed,checkpoint_count=sum(len(r["checkpoints"]) for r in evidence.values()),
               stages=evidence,validation_groups=len(table),scored_episodes=required_episodes)
    if args.p02_chain:
        frozen=plan["frozen_chain_solves"]
        assert frozen=={"S1":5,"S2":1,"S3":5,"S4":5,"S5":0}
        endpoints=[r for r in table if r["current"] and r["stage_end"] and r["stage"]!="X1"]
        assert len(endpoints)==25
        solves={stage:sum(r["strict_success"]>=10 for r in endpoints if r["stage"]==stage) for stage in frozen}
        improved=solves["S2"]+solves["S5"]>frozen["S2"]+frozen["S5"]
        retained=all(solves[stage]>=frozen[stage] for stage in ("S1","S3","S4"))
        verified={"main_ppo":"P02 chain" if improved and retained else "frozen chain",
                  "frozen_chain_solves":frozen,"p02_chain_solves":solves,"unavailable":[],
                  "s2_s5_improved":improved,"s1_s3_s4_retained":retained,"sealed_test_dispatched":False}
        assert verified==summary["designation"]
        audit.update(chain="P02 chain",designation=verified,
                     scored_evaluation_decisions=sum(r["scored_evaluation_decisions"] for r in table))
        print(f"PASS registered designation: {verified}",flush=True)
    (out/"checkpoint-audit.json").write_text(json.dumps(audit,indent=2,allow_nan=False)+"\n")
    print(f"PASS: 30 stages, {audit['checkpoint_count']} checkpoints, {required_episodes} scored episodes")


if __name__=="__main__":
    main()
