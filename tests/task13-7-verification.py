#!/usr/bin/env python3
"""Offline v2 scene verification. Live workloads accept only validation specs."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
import json
import math
import multiprocessing
from multiprocessing.connection import Client
from pathlib import Path
import runpy
import statistics
import subprocess
import tempfile
import time
import traceback

from uav_avoidance.functional_detectors import EpisodeTracker, Ledger
from uav_avoidance.functional_scenarios_v2 import CATALOG, canonical, catalog, descriptors, generate, materialize
from uav_avoidance.functional_scenarios import canonical as canonical_layout

ROOT = Path(__file__).resolve().parents[1]
V1 = runpy.run_path(str(ROOT/"tests/functional-scenario-verification.py"))
PLUGIN = Path("/plugin.so")


def require_validation(spec):
    if spec.layout.split != "validation":
        raise PermissionError("Live Task 13.7 simulation is restricted to validation")


@contextmanager
def open_validation(spec):
    require_validation(spec)
    def transform(path):
        path.write_bytes(materialize(spec,plugin=PLUGIN,ledger=path.parent/"ticks.tsv"))
    with V1["server"](spec.layout,transform=transform) as session:
        yield session


def _steer(position,target,speed):
    dx,dy = target[0]-position[0],target[1]-position[1]
    distance = math.hypot(dx,dy)
    if distance == 0:
        return 0.0,0.0,0.0,0.0
    scale = speed / distance
    return dx*scale,dy*scale,0.0,0.0


class ValidationWitness:
    """Waypoint tracking for validation only; no policy benchmark uses it."""

    def __init__(self, spec, *, altitude_hold=False, allow_ood=False):
        if not (allow_ood and spec.layout.split == "ood"):
            require_validation(spec)
        self.route = list(spec.route[1:])
        self.cursor = 0
        self.altitude_hold = altitude_hold

    def __call__(self,position):
        current = self.route[self.cursor]
        distance = math.dist(position,current)
        if self.cursor < len(self.route)-1 and distance < 0.15:
            self.cursor += 1
            current = self.route[self.cursor]
            distance = math.dist(position,current)
        speed = max(0.15,min(0.50,1.35*distance))
        vx,vy,_,yaw = _steer(position,current,speed)
        vz = max(-0.12,min(0.12,0.70*(current[2]-position[2]))) if self.altitude_hold else 0.0
        return vx,vy,vz,yaw


def _batch(control, ledger, epoch, command):
    result = control.control_step(command,25)
    ticks = ledger.read(epoch=epoch,before=result.before,end=result.after)
    V1["compare_pose"](result.observation.pose,ticks[-1])
    return result,ticks


def _episode(spec, partition, ledger, epoch, variant, *, altitude_hold=False):
    begins = time.perf_counter()
    layout = spec.layout
    with V1["open_control"](partition) as control:
        hover,_ = V1["ready"](control,ledger,epoch)
        tracker = EpisodeTracker(layout,hover)
        fixed = _steer(layout.start,layout.goal,0.50)
        if variant == "boundary":
            fixed = -0.5,0.0,0.0,0.0
        if variant == "timeout":
            # Remain in the clear launch corridor for the full episode.
            fixed = 0.04,0.0,0.0,0.0
        guidance = ValidationWitness(spec,altitude_hold=altitude_hold) if variant == "oracle" else None
        while tracker.event is None:
            command = guidance(tracker.previous.position) if guidance else fixed
            result,ticks = _batch(control,ledger,epoch,command)
            tracker.consume(ticks,wall_s=result.wall_seconds)
        report = tracker.outcome()
        times = report.pop("decision_timing")
        report["decision_wall_mean_s"] = statistics.fmean(row["wall_s"] for row in times)
        report["hover_position_m"] = hover.position
        report["terminal_batch_position_m"] = tracker.previous.position
        report["elapsed_wall_s"] = time.perf_counter()-begins
        if variant == "oracle" and not report["safe_success_strict"]:
            report["failure_classification"] = ("modeled_unavoidable_start" if spec.unavoidable_at_start
                                                else "needs_trace_review")
        return report


def calibration_trial(case):
    name,seed,variants,altitude_hold = case
    started = time.perf_counter()
    row = {"family":name,"seed":seed,"episodes":{}}
    try:
        spec = generate(name,"validation",seed)
        row["stratum"] = spec.stratum
        row["unavoidable_at_start"] = spec.unavoidable_at_start
        row["route_m"] = spec.route
        row["geometry"] = descriptors(spec)
        row["rejections"] = spec.rejection_reasons
        with open_validation(spec) as (partition,journal,diagnostics):
            row["server"] = diagnostics
            # Wait for the journal file before opening, with a bounded deadline.
            until = time.monotonic()+10
            while not journal.is_file() and time.monotonic() < until:
                time.sleep(0.005)
            ledger = Ledger(journal)
            try:
                for epoch,variant in enumerate(variants):
                    if epoch:
                        V1["request_reset"](partition)
                    row["episodes"][variant] = _episode(spec,partition,ledger,epoch,variant,altitude_hold=altitude_hold)
            finally:
                ledger.close()
    except Exception as error:
        row["error"] = f"{type(error).__name__}: {error}"
        traceback.print_exc()
    row["wall_s"] = time.perf_counter()-started
    observed = {key:value["outcome"] for key,value in row["episodes"].items()}
    print(name,seed,observed or row.get("error","incomplete"),flush=True)
    return row


def select_families(names):
    available = [entry["id"] for entry in catalog()["families"]]
    if not names:
        return available
    if set(names)-set(available):
        raise ValueError("Unknown v2 family")
    return names


def calibrate(args):
    start = time.perf_counter()
    variants = (args.variant,) if args.variant != "both" else ("straight","oracle")
    jobs = [(family,seed,variants,args.oracle_altitude_hold) for family in select_families(args.family)
            for seed in range(args.start_seed,args.start_seed+args.count)]
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=multiprocessing.get_context("spawn")) as pool:
        trials = list(pool.map(calibration_trial,jobs))
    return {"wall_s":time.perf_counter()-start,"catalog_sha256":sha256(CATALOG.read_bytes()).hexdigest(),
            "oracle_altitude_hold":args.oracle_altitude_hold,"trials":trials}



def summarize_calibration(paths):
    # Later verified rounds may replace a single policy result for a given seed.
    source_rounds = []
    oracle_failures = []
    latest = {}
    for path in paths:
        evidence = json.loads(path.read_text())
        source_rounds.append({"file":path.name,"sha256":sha256(path.read_bytes()).hexdigest(),
                              "catalog_sha256":evidence["catalog_sha256"],"wall_s":evidence["wall_s"]})
        for item in evidence["trials"]:
            layout = latest.setdefault((item["family"],item["seed"]),{"episodes":{}})
            layout["unavoidable_at_start"] = item.get("unavoidable_at_start")
            layout["episodes"].update(item["episodes"])
            if "error" in item:
                layout["error"] = item["error"]
            oracle = item["episodes"].get("oracle")
            if oracle is not None and not oracle["safe_success_strict"]:
                end = oracle["terminal"]
                if item.get("unavoidable_at_start"):
                    cause = "modeled_unavoidable_at_start"
                elif end["kind"] == "flight_boundary" and end["identifier"] == "z_min":
                    cause = "oracle_altitude_tracking_weakness"
                else:
                    cause = "trace_review_required"
                oracle_failures.append({"round":path.name,"family":item["family"],"seed":item["seed"],
                                        "classification":cause,"terminal":end,
                                        "terminal_position_m":oracle["terminal_batch_position_m"],
                                        "obstacle_clearance_m":oracle["minimum_clearance_m"]})
    result = {"source_rounds":source_rounds,"oracle_failures":oracle_failures,"families":{}}
    for definition in catalog()["families"]:
        family = definition["id"]
        trials = [(seed,item) for (name,seed),item in latest.items() if name==family]
        if not trials:
            continue
        rows = {variant:[(seed,item["episodes"][variant]) for seed,item in trials if variant in item["episodes"]]
                for variant in ("straight","oracle")}
        straight,oracle = rows["straight"],rows["oracle"]
        strict_failures = sum(not item["safe_success_strict"] for _,item in straight)
        thesis_failures = sum(not item["safe_success_thesis"] for _,item in straight)
        censored = sum(item["thesis_continuation_censored"] for _,item in straight)
        result["families"][family] = {
            "straight_n":len(straight),"straight_outcome_counts":dict(Counter(row["outcome"] for _,row in straight)),
            "straight_strict_failures":strict_failures,"straight_thesis_observed_failures":thesis_failures,
            "thesis_censored":censored,"thesis_failure_count_bounds":[thesis_failures-censored,thesis_failures],
            "strict_target":definition["target"],
            "strict_target_met":bool(straight) and definition["target"][0]<=strict_failures/len(straight)<=definition["target"][1],
            "oracle_n":len(oracle),"oracle_strict_successes":sum(row["safe_success_strict"] for _,row in oracle),
            "unavoidable_starts":sum(item["unavoidable_at_start"] is True for _,item in trials),
            "incomplete_attempts":[{"seed":seed,"error":row["error"]} for seed,row in trials if "error" in row],
        }
    return result


def _summarize(values):
    meaningful = [v for v in values if v is not None]
    return {"n":len(meaningful),"min":min(meaningful),"mean":statistics.fmean(meaningful),
            "max":max(meaningful)} if meaningful else {"n":0,"min":None,"mean":None,"max":None}


def make_pool(root):
    started = time.perf_counter()
    data = catalog()
    protected = {"schema_version":2,"catalog_sha256":sha256(CATALOG.read_bytes()).hexdigest(),
                 "split":"test","supersedes":data["supersedes"],"families":[]}
    report = {"families":{},"sdf_checks":[]}
    for entry in data["families"]:
        family = entry["id"]
        by_split = report["families"][family] = {}
        geometries = set()
        for split,(low,high) in data["seed_ranges"].items():
            reason_counts,problems = Counter(),[]
            digest = sha256()
            records = []
            for seed in range(low,high+1):
                spec = generate(family,split,seed,allow_test=split=="test")
                key = json.loads(canonical_layout(spec.layout))
                for name in ("seed","split","rejected_candidates"):
                    key.pop(name)
                geometry = sha256(json.dumps(key,sort_keys=True).encode()).hexdigest()
                if geometry in geometries:
                    raise ValueError("Duplicate layout geometry across generated specs")
                geometries.add(geometry)
                current = canonical(spec)
                digest.update(current)
                reason_counts.update(spec.rejection_reasons)
                if split != "test":
                    records.append(current)
                    problems.append(descriptors(spec))
                if seed == low:
                    with tempfile.TemporaryDirectory() as tmp:
                        world = Path(tmp)/"functional.sdf"
                        supplied = {"plugin":PLUGIN,"ledger":Path("/tmp/task13-7-ticks.tsv"),"allow_test": split=="test"}
                        checked = materialize(spec,**supplied)
                        if checked != materialize(generate(family,split,seed,allow_test=split=="test"),**supplied):
                            raise ValueError("Nonidentical rendering for the same seed")
                        world.write_bytes(checked)
                        subprocess.run(["gz","sdf","-k",str(world)],check=True,capture_output=True,timeout=15)
                        report["sdf_checks"].append({"family":family,"split":split,"seed":seed,
                                                     "sha256":sha256(checked).hexdigest(),"valid":True})
            accepted = high-low+1
            rejections = reason_counts.total()
            by_split[split] = {"accepted":accepted,"rejected_candidates":rejections,"rejection_causes":dict(reason_counts),
                               "rejection_rate":rejections/(accepted+rejections),"specs_sha256":digest.hexdigest()}
            if split == "test":
                protected["families"].append({"family":family,"seeds":list(range(low,high+1)),
                                              "specs_sha256":digest.hexdigest()})
            else:
                with (root/f"specs-{family}-{split}.jsonl").open("xb") as file:
                    file.writelines(records)
                by_split[split]["descriptors"] = {field:_summarize(item[field] for item in problems) for field in problems[0]}
    sets = [set(range(lo,hi+1)) for lo,hi in data["seed_ranges"].values()]
    if sum(map(len,sets)) != len(set.union(*sets)):
        raise ValueError("Overlapping split seeds")
    content = json.dumps(protected,indent=2).encode()+b"\n"
    with (root/"sealed-test-manifest.json").open("xb") as file:
        file.write(content)
    report["sealed_manifest_sha256"] = sha256(content).hexdigest()
    report["wall_s"] = time.perf_counter()-started
    return report


def repeat():
    spec = generate("s3_encounter","validation",200000)
    traces = []
    with open_validation(spec) as (partition,journal,diag):
        ledger = None
        try:
            for epoch in range(6):
                if epoch:
                    V1["request_reset"](partition)
                with V1["open_control"](partition) as control:
                    if ledger is None:
                        ledger = Ledger(journal)
                    hover,_ = V1["ready"](control,ledger,epoch)
                    trace = [(hover.time_ns,hover.position,hover.orientation,hover.moving)]
                    for _ in range(20):
                        _,ticks = _batch(control,ledger,epoch,_steer(spec.layout.start,spec.layout.goal,0.5))
                        last = ticks[-1]
                        trace.append((last.time_ns,last.position,last.orientation,last.moving))
                    traces.append(trace)
        finally:
            if ledger:
                ledger.close()
    pairs = [(a,b) for run in traces[1:] for a,b in zip(traces[0],run,strict=True)]
    return {"resets":5,"traces":traces,"server":diag,"identical":all(a==b for a,b in pairs),
            "max_x3_m":max(math.dist(a[1],b[1]) for a,b in pairs),
            "max_obstacle_m":max(math.dist(a[3][:3],b[3][:3]) for a,b in pairs)}


def throughput_worker(index, barrier, queue, seconds, socket):
    diag = {}
    try:
        previous = runpy.run_path(str(ROOT/"tests/x3-throughput-v2.py"))
        spec = generate("s5_multiple_threat","validation",200000+index)
        outcomes = Counter()
        decisions = 0
        component_totals = [0.,0.,0.,0.]
        with open_validation(spec) as (partition,journal,diag):
            control = V1["open_control"](partition)
            ledger = Ledger(journal)
            with Client(socket,family="AF_UNIX") as client:
                try:
                    epoch = 0
                    hover,_ = V1["ready"](control,ledger,epoch)
                    tracker = EpisodeTracker(spec.layout,hover)
                    observation = previous["position_row"](control.read_pose())
                    barrier.wait(timeout=60)
                    started = time.perf_counter()
                    while time.perf_counter()-started < seconds:
                        t0 = time.perf_counter()
                        action = previous["command_from"](client,observation)
                        t1 = time.perf_counter()
                        result = control.control_step(action,25)
                        t2 = time.perf_counter()
                        ticks = ledger.read(epoch=epoch,before=result.before,end=result.after)
                        V1["compare_pose"](result.observation.pose,ticks[-1])
                        t3 = time.perf_counter()
                        event = tracker.consume(ticks,wall_s=result.wall_seconds)
                        observation = previous["position_row"](result.observation)
                        t4 = time.perf_counter()
                        for k,delta in enumerate((t1-t0,t2-t1,t3-t2,t4-t3)):
                            component_totals[k] += delta
                        decisions += 1
                        if event:
                            outcomes[event.kind] += 1
                            control.close()
                            V1["request_reset"](partition)
                            control = V1["open_control"](partition)
                            epoch += 1
                            hover,_ = V1["ready"](control,ledger,epoch)
                            tracker = EpisodeTracker(spec.layout,hover)
                            observation = previous["position_row"](control.read_pose())
                    end = time.perf_counter()
                finally:
                    control.close()
                    ledger.close()
        queue.put({"index":index,"decisions":decisions,"outcomes":dict(outcomes),"start":started,"end":end,
                   "resets":epoch,"component_totals_s":component_totals,"server":diag})
    except Exception as error:
        traceback.print_exc()
        barrier.abort()
        queue.put({"index":index,"error":f"{type(error).__name__}: {error}","server":diag})


def throughput(args):
    ctx = multiprocessing.get_context("spawn")
    barrier,queue = ctx.Barrier(10),ctx.Queue()
    workers = [ctx.Process(target=throughput_worker,args=(i,barrier,queue,args.seconds,args.policy_socket)) for i in range(10)]
    for worker in workers:
        worker.start()
        time.sleep(0.1)
    try:
        results = [queue.get(timeout=args.seconds+85) for _ in workers]
    finally:
        for worker in workers:
            worker.join(timeout=6)
            if worker.is_alive():
                worker.terminate()
                worker.join(timeout=3)
    if any("error" in row for row in results):
        return {"error":"A throughput worker failed","workers":results}
    elapsed = max(row["end"] for row in results)-min(row["start"] for row in results)
    total = sum(row["decisions"] for row in results)
    return {"seconds":elapsed,"decisions":total,"decisions_s":total/elapsed,
            "resets":sum(row["resets"] for row in results),"workers":results,
            "mean_components_ms":{name:1000*sum(row["component_totals_s"][k] for row in results)/total
                                  for k,name in enumerate(("inference","control","ledger","tracker"))}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("calibrate","pool","repeat","throughput","summary","detector"))
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--family",action="append")
    parser.add_argument("--variant",choices=("straight","oracle","both"),default="both")
    parser.add_argument("--start-seed",type=int,default=200000)
    parser.add_argument("--count",type=int,default=30)
    parser.add_argument("--workers",type=int,default=10)
    parser.add_argument("--seconds",type=float,default=180)
    parser.add_argument("--policy-socket",default="/ipc/policy.sock")
    parser.add_argument("--round",type=Path,action="append")
    parser.add_argument("--oracle-altitude-hold",action="store_true")
    args = parser.parse_args()
    try:
        if args.phase == "calibrate":
            if not 1 <= args.count <= 100 or not 1 <= args.workers <= 10:
                raise ValueError("Expected 1–100 scenes per family and 1–10 workers")
            report = calibrate(args)
        elif args.phase == "pool":
            report = make_pool(args.output.parent)
        elif args.phase == "repeat":
            report = repeat()
        elif args.phase == "detector":
            cases = (("boundary","flight_boundary"),("timeout","timeout"))
            rows = [calibration_trial(("s1_static",200009,(probe,),False)) for probe,_ in cases]
            actual = {name:entry["outcome"] for row in rows for name,entry in row["episodes"].items()}
            report = {"trials":rows,"matched":actual==dict(cases)}
            if not report["matched"]:
                report["error"] = "Unexpected v2 detector fixture outcome"
        elif args.phase == "throughput":
            report = throughput(args)
        else:
            if not args.round:
                raise ValueError("Specify at least one validation round")
            report = summarize_calibration(args.round)
    except Exception as error:
        traceback.print_exc()
        report = {"error":f"{type(error).__name__}: {error}"}
    V1["write_json"](args.output,report)
    failed = ("error" in report or report.get("identical") is False or
              any("error" in row for row in report.get("trials",[])))
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
