from collections import Counter
import csv
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import runpy

root=Path("results/task14-2-apf-sweep")
out=Path("/evidence")
read=lambda p:json.loads(p.read_text())
audit=runpy.run_path("tests/task14-2-apf-sweep.py")
families=read(root/"plan.json")["families"]
candidates=list(audit["CONFIGS"])
phase=read(root/"phase.json")
saved_rank=read(root/"screening-ranking.json")
manifest=read(root/"launch.json")
for path, digest in (("docs/task14-1-apf-tuning-protocol.md","registered_protocol_sha256"),
                     ("docs/task14-2-sweep-plan.md","protocol_sha256")):
    assert sha256(Path(path).read_bytes()).hexdigest()==manifest[digest]
results={}
per_family=[]
pooled=[]
faults=starts=reused=0
expected=set(product(families,range(200000,200020)))
for name in candidates:
    folder=root/name
    rows=[json.loads(line) for line in (folder/"episodes.jsonl").read_text().splitlines()]
    scored=[r for r in rows if "outcome" in r]
    assert len(scored)==len(expected)==120 and {audit["key"](r) for r in scored}==expected
    assert all(len(r["decision_ms"])==len(r["step_ms"])==r["decisions"] for r in scored)
    check=audit["score"](scored,families,range(200000,200020))
    saved=read(folder/"screen.json")
    assert saved["complete"] and saved["scored"]==120
    assert all(saved[k]==v for k,v in check.items())
    assert not (folder/"full.json").exists()
    results[name]=check
    faults+=sum("fault" in r for r in rows)
    starts+=sum(bool(r.get("startup_retry")) for r in scored)
    reused+=sum(r.get("source")=="task14-1-default-sanity" for r in scored)
    for family in families:
        counts=Counter(r["outcome"] for r in scored if r["family"]==family)
        flags=check["families"][family]
        per_family.append(dict(candidate=name,family=family,scored=20,strict_success=counts["goal"],
            collision=counts["physical_collision"],zone=counts["restricted_zone"],boundary=counts["flight_boundary"],
            total_violations=sum(counts[k] for k in audit["VIOLATIONS"]),timeouts=counts["timeout"],
            collapse_screen_only=flags["collapse"],non_solving_screen_only=flags["non_solving"]))
    totals=Counter(r["outcome"] for r in scored)
    pooled.append(dict(candidate=name,scored=120,strict_success=totals["goal"],
        violations=sum(totals[k] for k in audit["VIOLATIONS"]),timeouts=totals["timeout"],
        **{f"{metric}_{field}":value for metric,stats in check["metrics"].items() for field,value in stats.items()}))
edges={name:set() for name in candidates}
pairwise=[]
for a,b in combinations(candidates,2):
    criteria={}
    decided_by=None
    for metric in audit["METRICS"]:
        x,y=results[a]["metrics"][metric],results[b]["metrics"][metric]
        delta=x["mean"]-y["mean"]
        tolerance=max(x["spread"],y["spread"])
        tied=abs(delta)<=tolerance+1e-12
        criteria|={f"{metric}_a_minus_b":delta,f"{metric}_tolerance":tolerance,f"{metric}_tie":tied}
        if decided_by is None and not tied:
            decided_by=metric
    order=audit["compare"](results[a],results[b])
    winner=a if order<0 else b if order>0 else None
    assert bool(winner)==bool(decided_by)
    if winner:
        edges[winner].add(b if winner==a else a)
    pairwise.append(dict(a=a,b=b,winner=winner,deciding_metric=decided_by,**criteria))

def reachable(name):
    reached=set()
    work=[name]
    while work:
        x=work.pop()
        if x not in reached:
            reached.add(x)
            work.extend(edges[x])
    return reached

reach={name:reachable(name) for name in candidates}
components=[]
unseen=set(candidates)
while unseen:
    x=min(unseen)
    group=sorted(y for y in reach[x] if x in reach[y])
    components.append(group)
    unseen.difference_update(group)
cycle=next(([a,b,c,a] for a in candidates for b in sorted(edges[a])
            for c in sorted(edges[b]) if c!=a and a in edges[c]),None)
ranks,unresolved=audit["rank"](results)
assert ranks==saved_rank["ranks"] and unresolved==saved_rank["unresolved_comparisons"]
assert phase=={"phase":"paused_cutoff","above_cutoff":[]} and saved_rank["incomplete"]==[]
assert len(per_family)==126 and len(pairwise)==210 and reused==60
incoming=Counter(v for targets in edges.values() for v in targets)
for row in pooled:
    name=row["candidate"]
    row.update(registered_rank="unresolved" if name in unresolved else next(i for i, layer in enumerate(ranks,1) if name in layer),
               pairwise_wins=len(edges[name]),pairs_lost=incoming[name],
               pairwise_ties=20-len(edges[name])-incoming[name])
def write(name,data):
    with (out/name).open("w",newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(data[0]),lineterminator="\n")
        writer.writeheader()
        writer.writerows(data)
write("screening-by-family.csv",per_family)
write("pooled-ranking.csv",pooled)
write("pairwise-comparisons.csv",pairwise)
summary=dict(scored=2520,reserved=1080,configs=21,failed_episode_attempts=faults,recovered_startup_retries=starts,
             reused=reused,ranks=ranks,unresolved=unresolved,comparisons=dict(Counter(
                 r["deciding_metric"] or "all_metrics_tie" for r in pairwise)),cycle=cycle,components=components,
             screen_only_candidates_flag_free=[n for n,r in results.items() if r["eligible"]],
             source_commit=manifest["source_commit"])
(out/"audit.json").write_text(json.dumps(summary,indent=2)+"\n")
print(json.dumps(summary,indent=2))
for r in pairwise:
    if cycle and any({r["a"],r["b"]}=={a,b} for a,b in zip(cycle,cycle[1:])):
        print(r)
