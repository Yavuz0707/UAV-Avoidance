"""Read saved APF finalist and PPO TUNING records without running Gazebo."""

from collections import Counter
import csv
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import runpy

SCREEN = Path("results/task14-2-apf-sweep")
ROOT = Path("results/task14-4-apf-finalists")
PPO = Path("results/task13-23-full-chain-closing")
OUT = Path("/evidence")

def load(path):
    return json.loads(path.read_text())


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def write_csv(name, records):
    with (OUT/name).open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(records[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(records)


def metrics(count, n):
    return dict(scored=n,strict_success=count["goal"],contact=count["physical_collision"],
                zone=count["restricted_zone"],boundary=count["flight_boundary"],
                total_violations=sum(count[k] for k in ("physical_collision","restricted_zone","flight_boundary")),
                timeouts=count["timeout"])


def main():
    runner=runpy.run_path("tests/task14-2-apf-sweep.py")
    plan=load(ROOT/"plan.json")
    saved=load(ROOT/"tuning-summary.json")
    launch=load(ROOT/"launch.json")
    assert sha256(Path("docs/task14-1-apf-tuning-protocol.md").read_bytes()).hexdigest()==launch["registered_protocol_sha256"]
    assert load(ROOT/"phase.json")=={"phase":"finished_no_eligible","selected":None}
    assert not (ROOT/"confirmation").exists()
    assert not saved["eligible"] and not saved["ranks"] and saved["selected"] is None
    families=plan["families"]
    ids=plan["finalists"]
    expected=set(product(families,range(200000,200050)))
    by_family=[]
    pool=[]
    compare=[]
    scores={}
    histories={}
    expansion_attempts=expansion_retries=0
    for name in ids:
        journal=rows(ROOT/name/"episodes.jsonl")
        original=(SCREEN/name/"episodes.jsonl").read_bytes()
        assert sha256(original).hexdigest()==load(ROOT/name/"screen-origin.json")["sha256"]
        assert (ROOT/name/"episodes.jsonl").read_bytes().startswith(original)
        cases=[r for r in journal if "outcome" in r]
        assert len(cases)==300 and {runner["key"](r) for r in cases}==expected
        expansion_attempts+=sum("fault" in r for r in journal if r["seed"]>=200020)
        expansion_retries+=sum(bool(r.get("startup_retry")) for r in cases if r["seed"]>=200020)
        report=runner["score"](cases,families,range(200000,200050))
        full=load(ROOT/name/"full.json")
        assert full["complete"] and full["scored"]==300 and saved["finalists"][name]==full
        assert all(full[k]==value for k,value in report.items()) and not report["eligible"]
        histories[name]=cases
        scores[name]=report
        for family in families:
            group=[r for r in cases if r["family"]==family]
            count=Counter(r["outcome"] for r in group)
            flags=report["families"][family]
            by_family.append({"candidate":name,"family":family,**metrics(count,50),
                              "non_solving":flags["non_solving"],"collapse":flags["collapse"]})
            for n in ((20,50) if family in (families[4],families[5]) else (20,)):
                matched=[r for r in group if r["seed"]<200000+n]
                compare.append({"arm":"APF","candidate_or_seed":name,"family":family,
                                "checkpoint":"finalist","layout_start":200000,"layout_end":199999+n,
                                **metrics(Counter(r["outcome"] for r in matched),n)})
    ranks,cycle=runner["rank"](scores)
    decisions=[]
    for a,b in combinations(ids,2):
        result=runner["compare"](scores[a],scores[b])
        decisions.append(dict(a=a,b=b,result=a if result<0 else b if result>0 else "tie"))
    ties=[(x["a"],x["b"]) for x in decisions if x["result"]=="tie"]
    assert [list(x) for x in ties]==saved["complete_finalist_pairwise_ties"]
    for name in ids:
        total=Counter(r["outcome"] for r in histories[name])
        pool.append({"candidate":name,**metrics(total,300),"eligible":False,
            "registered_rank":"ineligible",
            "descriptive_rank":next((idx for idx,layer in enumerate(ranks,1) if name in layer),"unresolved"),
            **{f"{metric}_{field}":value for metric,record in scores[name]["metrics"].items()
               for field,value in record.items()}})
    for row in csv.DictReader((PPO/"tuning-per-seed-family.csv").open()):
        family=row["family"]
        stage="X1" if family==families[-1] else "S5"
        if row["stage"]==stage and row["stage_end"]=="True":
            compare.append({"arm":"PPO","candidate_or_seed":row["seed"],"family":family,
                "checkpoint":f"{stage} {int(row['decisions'])//1000}k","layout_start":200000,"layout_end":200019,
                "scored":20,"strict_success":int(row["strict_success"]),"contact":int(row["collision"]),
                "zone":int(row["zone"]),"boundary":int(row["boundary"]),"total_violations":int(row["violations"]),
                "timeouts":int(row["timeouts"])})
    ppo=list(csv.DictReader((PPO/"diagnostic-episodes.csv").open()))
    for stage,seed in product(("S5","X1"),range(5)):
        group=[r for r in ppo if r["stage"]==stage and int(r["seed"])==seed]
        assert {int(r["layout_seed"]) for r in group}==set(range(200000,200050))
        assert all(r["outcome"]==r["saved_outcome"] for r in group if int(r["layout_seed"])<200020)
        compare.append({"arm":"PPO","candidate_or_seed":seed,"family":families[4 if stage=="S5" else 5],
            "checkpoint":f"{stage} {150 if stage=='S5' else 50}k","layout_start":200000,"layout_end":200049,
            **metrics(Counter(r["outcome"] for r in group),50)})
    write_csv("finalists-by-family.csv",by_family)
    write_csv("pooled-finalists.csv",pool)
    write_csv("pairwise-finalists.csv",decisions)
    write_csv("matched-ppo-apf.csv",compare)
    summary=dict(descriptive_ranks=ranks,descriptive_unresolved=cycle,descriptive_ties=ties,
                 eligible=[],ranked=[],selected=None,effort=saved["effort"],expansion_startup_retries=expansion_retries,
                 expansion_failed_attempts=expansion_attempts,events=rows(ROOT/"events.jsonl"))
    (OUT/"audit.json").write_text(json.dumps(summary,indent=2)+"\n")
    print(json.dumps({k:v for k,v in summary.items() if k!="events"},indent=2))


if __name__=="__main__":
    main()
