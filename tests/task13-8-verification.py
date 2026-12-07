#!/usr/bin/env python3
"""No-training evidence for the isolated Gymnasium simulation environment."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
import json
import math
import multiprocessing
from pathlib import Path
import runpy
import os
import re
import subprocess
import statistics
import time
from xml.etree import ElementTree as ET

import numpy as np

from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
from uav_avoidance.environment_session import GazeboEpisode, PausedJournal, add_paused_journal
from uav_avoidance.functional_detectors import EpisodeTracker, Ledger
from uav_avoidance.functional_scenarios_v2 import catalog, generate, materialize

ROOT=Path(__file__).resolve().parents[1]
PLUGIN=Path("/plugin.so")
V1_FILE=ROOT/"tests/functional-scenario-verification.py"
VALIDATION=("s1_static",200009)


def make_env(names):
    return UAVAvoidanceEnv(EnvironmentConfig(PLUGIN,split="validation",families=tuple(names),
                                             fault_fraction_limit=1.0))


def run_episode(env,family,seed,mode):
    obs,info=env.reset(seed=seed,options={"family":family,"layout_seed":seed})
    rng=np.random.default_rng(seed)
    yaw_start=env._yaw
    alt_start=float(obs[6])
    reset_s=env.last_metrics["reset_wall_s"]
    times=[]
    drift=[]
    peak_vz=0
    dx,dy=map(float,obs[:2])
    bearing=math.hypot(dx,dy)
    straight=np.array((dx/bearing,dy/bearing,0.),dtype=np.float32)
    with np.errstate(all="raise"):
        for decision in range(300):
            if mode=="random":
                action=rng.uniform(-1,1,size=3).astype(np.float32)
            elif mode=="straight":
                action=straight
            elif mode=="micro":
                action=np.array((.08,0.,0.),dtype=np.float32)
            else:
                action=np.zeros(3,dtype=np.float32)
            obs,_,terminated,truncated,info=env.step(action)
            if info.get("sim_fault"):
                break
            drift.append(abs(math.remainder(info["yaw_rad"]-yaw_start,2*math.pi)))
            times.append(env.last_metrics["observation_wall_s"])
            peak_vz=max(peak_vz,abs(float(obs[5])))
            if terminated or truncated:
                break
    report=info.get("episode_outcome")
    if report:
        timings=report.pop("decision_timing")
        report["step_wall_mean_s"]=statistics.fmean(t["wall_s"] for t in timings)
    return {"family":family,"seed":seed,"mode":mode,"decisions":decision+1,"outcome":report,
            "sim_fault":info.get("sim_fault",False),"fault_reason":info.get("fault_reason"),
            "max_yaw_drift_rad":max(drift,default=None),"final_altitude_m":float(obs[6]),
            "hover_altitude_m":alt_start,"min_boundary_m":env.layout.lower,"max_boundary_m":env.layout.upper,
            "reset_wall_s":reset_s,"observation_samples_s":times,"peak_abs_vertical_rate_m_s":peak_vz}


def sample(job):
    family,seed,mode=job
    with closing(make_env((family,))) as env:
        row=run_episode(env,family,seed,mode)
    print(family,seed,mode,row["outcome"]["outcome"] if row["outcome"] else row["fault_reason"],flush=True)
    return row


def acceptance_group(mode):
    family,seed=VALIDATION
    rows=[]
    with closing(make_env((family,))) as env:
        for i in range(10):
            row=run_episode(env,family,seed if mode!="random" else 200090+i,mode)
            row["number"]=i+1
            print(mode,i+1,row["decisions"],row["sim_fault"],flush=True)
            rows.append(row)
    return rows


def summarize(rows):
    groups={}
    for row in rows:
        groups.setdefault((row["family"],row["mode"]),[]).append(row)
    report=[]
    for (fam,mode),items in groups.items():
        records=[row["outcome"] for row in items if row["outcome"]]
        latency=[v for row in items for v in row["observation_samples_s"]]
        clearances=[o["minimum_clearance_m"] for o in records if o["minimum_clearance_m"] is not None]
        endings=Counter(o["outcome"] for o in records)
        endings["fault"]=sum(row["sim_fault"] for row in items)
        report.append({
            "family":fam,"mode":mode,"attempts":len(items),"valid_episodes":len(records),"outcomes":dict(endings),
            "success_strict":sum(o["safe_success_strict"] for o in records),
            "success_thesis":sum(o["safe_success_thesis"] for o in records),
            "terminal_z_min":sum(o["terminal"]["identifier"]=="z_min" for o in records),
            "terminal_z_max":sum(o["terminal"]["identifier"]=="z_max" for o in records),
            "mean_episode_length":statistics.fmean(o["decisions"] for o in records) if records else None,
            "mean_minimum_clearance_m":statistics.fmean(clearances) if clearances else None,
            "max_yaw_drift_rad":max((r["max_yaw_drift_rad"] for r in items if r["max_yaw_drift_rad"] is not None),default=None),
            "observation_mean_s":statistics.fmean(latency) if latency else None,
            "observation_p95_s":sorted(latency)[math.ceil(.95*len(latency))-1] if latency else None,
        })
    return report


def sanity(args):
    names=[entry["id"] for entry in catalog()["families"]]
    cases=[(name,seed,mode) for name in names for mode in ("straight","zero","random")
           for seed in range(200000,200000+args.count)]
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=multiprocessing.get_context("spawn")) as pool:
        rows=list(pool.map(sample,cases))
    source=ROOT/"results/task13-7-TMLEHIrD/calibration-round1.json"
    prior={(r["family"],r["seed"]):r["episodes"]["straight"] for r in json.loads(source.read_text())["trials"]}
    compare=[]
    for new in rows:
        if new["mode"]!="straight" or not new["outcome"]:
            continue
        old=prior[(new["family"],new["seed"])]
        end=new["outcome"]
        compare.append({"family":new["family"],"seed":new["seed"],"old":old["outcome"],"new":end["outcome"],
                        "delta_terminal_s":(end["time_to_terminal_ns"]-old["time_to_terminal_ns"])/1e9})
    return {"trials":rows,"summary":summarize(rows),"straight_vs_v1_driver":compare}


def acceptance():
    with ProcessPoolExecutor(max_workers=3,mp_context=multiprocessing.get_context("spawn")) as pool:
        rows=[row for batch in pool.map(acceptance_group,("zero","micro","random")) for row in batch]
    return {"trials":rows,"summary":summarize(rows),
            "zero_full_duration":sum(row["mode"]=="zero" and row["decisions"]==300 for row in rows),
            "faults":sum(row["sim_fault"] for row in rows)}


def archived_reference():
    characterization=runpy.run_path(str(ROOT/"tests/x3-control-characterization.py"))
    archive=ROOT/"results/task13-3-jWjoUREk/repeat_reset_all.json"
    expected=json.loads(archive.read_text())["cases"]["reset_all"]["trials"][0]["samples"]
    files={}
    def transform(world):
        document=ET.parse(world)
        files["paused"]=world.parent/"paused.tsv"
        add_paused_journal(document,files["paused"],active_path=world.parent/"ticks.tsv",plugin=PLUGIN)
        document.write(world,encoding="utf-8")

    with characterization["server"](seed=42,world_transform=transform) as (world,partition,_,_,diag):
        with characterization["connect"](world,partition) as control, closing(PausedJournal(files["paused"])) as journal:
            control.pause()
            characterization["warmup"](control)
            reference=[journal.read(control._boundary,discard_earlier=True)]
            for action in (characterization["AXES"]["x"],characterization["AXES"]["y"],characterization["ZERO"]):
                for _ in range(5):
                    sample=control.control_step(action,25)
                    reference.append(journal.read(sample.after))
    pairs=list(zip(expected,reference,strict=True))
    return {"archive":str(archive.relative_to(ROOT)),"samples":len(pairs),
            "max_position_m":max(math.dist(a["position_m"],b.position) for a,b in pairs),
            "timestamps_match":all(a["time_ns"]==b.time_ns for a,b in pairs),
            "server_exit":diag["server_exit_code"]}


def reference():
    previous=runpy.run_path(str(V1_FILE))
    trial=generate("s3_encounter","validation",200000)
    action=(.5,0.,0.,0.)
    native=[]
    for verification in ("light","full"):
        with closing(GazeboEpisode(trial,PLUGIN,verification=verification)) as session:
            trace=[session.hover]
            for _ in range(30):
                trace.append(session.step(action).tick)
            native.append(trace)
    old=[]
    with previous["server"](trial.layout) as (partition,path,diag):
        with previous["open_control"](partition) as control,closing(Ledger(path)) as ledger:
            initial,_=previous["ready"](control,ledger,0)
            old.append(initial.position)
            for _ in range(30):
                row=control.control_step(action,25)
                ticks=ledger.read(epoch=0,before=row.before,end=row.after)
                previous["compare_pose"](row.observation.pose,ticks[-1])
                old.append(ticks[-1].position)
    legacy=max(math.dist(a,b.position) for a,b in zip(old,native[0],strict=True))
    full=max(math.dist(a.position,b.position) for a,b in zip(*native,strict=True))
    return {"sample_count":len(old),"max_legacy_m":legacy,"max_full_audit_m":full,
            "full_ticks_identical":native[0]==native[1],"archived_task13_3":archived_reference(),"server":diag}


def scene_inventory(partition):
    prefix="/world/functional_x3"
    env=os.environ | {"GZ_PARTITION":partition,"GZ_IP":"127.0.0.1"}
    run=subprocess.run(["gz","service","-s",prefix+"/scene/info","--reqtype","gz.msgs.Empty",
                        "--reptype","gz.msgs.Scene","--timeout","3000","--req",""],
                       env=env,capture_output=True,check=True,timeout=6,text=True)
    inventory=sorted(re.findall(r'^model \{\n  name: "([^"]+)"',run.stdout,re.M))
    if "x3" not in inventory:
        raise RuntimeError(f"Inventory service returned no X3: {run.stdout[:400]}")
    return inventory


def fresh_switch():
    trials=[generate("s3_encounter","validation",200000),generate("x1_restricted_zone","validation",200002)]
    traces=[]
    starts=[]
    previous_teardown=0.0
    for spec in trials*5:
        with closing(GazeboEpisode(spec,PLUGIN)) as session:
            names=scene_inventory(session.partition)
            expected={v.identifier for v in (*spec.layout.solids,*spec.layout.zones)}
            if spec.layout.motion:
                expected.add(spec.layout.motion.volume.identifier)
            props=set(names)-{"ground_plane","x3","start_marker","destination_marker"}
            tracker=EpisodeTracker(spec.layout,session.detector_hover)
            trace=[]
            actual_outcome=None
            for _ in range(90):
                batch=session.step((0.5,0.,0.,0.))
                trace.append(batch.tick)
                event=tracker.consume(batch.ticks,wall_s=batch.wall_s)
                if event:
                    actual_outcome=event.kind
                    break
            traces.append(trace)
            starts.append({"family":spec.layout.family,"startup_s":session.startup_wall_s,
                           "switch_s":previous_teardown+session.startup_wall_s,
                           "hover_m":session.hover.position,"hover_time_ns":session.hover.time_ns,
                           "mover_pose":session.hover.moving,"inventory":names,"inventory_matches":props==expected,
                           "witness_outcome":actual_outcome or "none_in_90_decisions"})
            stopped=time.perf_counter()
        previous_teardown=time.perf_counter()-stopped
    max_dev=max(math.dist(a.position,b.position) for parity in (0,1) for trace in traces[parity+2::2]
                for a,b in zip(traces[parity],trace,strict=True))
    return {"attempts":starts,"max_deviation_m":max_dev,"exact_traces":all(trace==traces[i%2] for i,trace in enumerate(traces)),
            "mean_switch_s":statistics.fmean(r["switch_s"] for r in starts[1:])}


def persistent_switch():
    from gz.msgs10.boolean_pb2 import Boolean
    from gz.msgs10.empty_pb2 import Empty
    from gz.msgs10.entity_factory_pb2 import EntityFactory
    from gz.msgs10.entity_pb2 import Entity
    from gz.msgs10.serialized_map_pb2 import SerializedStepMap
    from gz.msgs10.world_control_pb2 import WorldControl
    from gz.transport13 import Node,NodeOptions
    from uav_avoidance.adapters.gazebo_transport import _time_ns

    previous=runpy.run_path(str(V1_FILE))
    first=generate("s1_static","validation",200000)
    following=generate("x1_restricted_zone","validation",200002)
    rows=[]
    prefix="/world/functional_x3"
    original=first.layout.solids[0].identifier
    new_zone=following.layout.zones[0].identifier

    def enable_factory(path):
        doc=ET.parse(path)
        ET.SubElement(doc.find("world"),"plugin",filename="gz-sim-user-commands-system",name="gz::sim::systems::UserCommands")
        doc.write(path,encoding="utf-8")

    with previous["server"](first.layout,transform=enable_factory) as (partition,path,diag):
        opts=NodeOptions()
        opts.partition=partition
        node=Node(opts)
        def command(endpoint,request,cls):
            ok,reply=node.request(prefix+endpoint,request,cls,Boolean,2000)
            return ok and reply.data
        def state(target):
            deadline=time.monotonic()+6
            while time.monotonic()<deadline:
                ok,reply=node.request(prefix+"/state",Empty(),Empty,SerializedStepMap,1000)
                if ok and reply.HasField("stats"):
                    value=reply.stats
                    if value.paused and value.iterations==target and _time_ns(value.sim_time)==target*4_000_000:
                        return {"iteration":value.iterations,"time_ns":_time_ns(value.sim_time),"paused":True}
                time.sleep(.02)
            raise RuntimeError(f"No verified persistent-world boundary {target}")

        zone_doc=ET.fromstring(materialize(following,plugin=PLUGIN,ledger=path))
        element=zone_doc.find(f".//model[@name='{new_zone}']")
        sdf='<sdf version="1.9">'+ET.tostring(element,encoding="unicode")+'</sdf>'
        state(0)
        for index in range(5):
            begun=time.perf_counter()
            before=scene_inventory(partition)
            requests=[]
            if original in before:
                requests.append(command("/remove",Entity(name=original,type=Entity.MODEL),Entity))
            requests.append(command("/create",EntityFactory(sdf=sdf),EntityFactory))
            if not command("/control",WorldControl(pause=True,multi_step=20),WorldControl):
                raise RuntimeError("Could not apply factory requests")
            state(20)
            mutated=scene_inventory(partition)
            previous["request_reset"](partition)
            reset=state(0)
            after=scene_inventory(partition)
            rows.append({"index":index,"wall_s":time.perf_counter()-begun,"before":before,"mutated":mutated,"after_reset":after,
                         "requests_accepted":requests,"reset":reset,
                         "original_present_after_reset":original in after,"replacement_present_after_reset":new_zone in after})
        begun=time.perf_counter()
        previous["request_reset"](partition)
        origin=state(0)
        after=scene_inventory(partition)
        no_mutation={"wall_s":time.perf_counter()-begun,"before":rows[-1]["after_reset"],"after":after,**origin}
    return {"factory":rows,"reset_only":no_mutation,"server":diag}


def checker():
    from gymnasium.utils.env_checker import check_env
    from stable_baselines3.common.env_checker import check_env as check_sb3
    family,_=VALIDATION
    with closing(make_env((family,))) as e:
        check_env(e,skip_render_check=True)
        check_sb3(e,warn=True,skip_render_check=True)
        states=[]
        returns=[]
        for _ in range(5):
            state,_=e.reset(seed=18,options={"layout_seed":200009,"family":family})
            obs=[state.copy()]
            rewards=[]
            for i in range(20):
                action=np.array((.25,.02,-.01),dtype=np.float32) if i else np.zeros(3,dtype=np.float32)
                s,r,a,b,info=e.step(action)
                if a or b:
                    raise RuntimeError(f"Determinism probe stopped early: {info}")
                obs.append(s.copy())
                rewards.append(r)
            states.append(np.array(obs))
            returns.append(rewards)
    return {"gymnasium":"pass","sb3":"pass","repeats":5,"observations_per_repeat":21,
            "observations_equal":all(np.array_equal(states[0],s) for s in states),
            "rewards_equal":all(returns[0]==r for r in returns)}


def main():
    args=argparse.ArgumentParser()
    args.add_argument("phase",choices=("sanity","acceptance","reference","fresh","persistent","checker","vec","throughput","no_reset"))
    args.add_argument("--output",type=Path,required=True)
    args.add_argument("--workers",type=int,default=10)
    args.add_argument("--count",type=int,default=10)
    args.add_argument("--seconds",type=float,default=300)
    args=args.parse_args()
    started=time.perf_counter()
    operations={"sanity":lambda:sanity(args),"acceptance":acceptance,"reference":reference,
                "fresh":fresh_switch,"persistent":persistent_switch,"checker":checker}
    try:
        if args.phase in operations:
            result=operations[args.phase]()
        else:
            from task138_vector_checks import vec_evidence
            result=vec_evidence(args)
    except Exception as error:
        import traceback
        traceback.print_exc()
        result={"error":f"{type(error).__name__}: {error}"}
    result["wall_s"]=time.perf_counter()-started
    with args.output.open("x") as file:
        json.dump(result,file,indent=2,allow_nan=False)
        file.write("\n")
    return int("error" in result)


if __name__=="__main__":
    raise SystemExit(main())
