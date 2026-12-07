#!/usr/bin/env python3
"""Offline functional evidence runner. Scripted commands validate detectors only."""

import argparse
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from dataclasses import replace
from hashlib import sha256
import json
import math
import multiprocessing
from multiprocessing.connection import Client
import os
from pathlib import Path
import re
import runpy
import signal
import statistics
import subprocess
import tempfile
import time
import traceback
from xml.etree import ElementTree as ET
from uuid import uuid4

from uav_avoidance.adapters.gazebo_transport import GazeboTransportReader, _time_ns
from uav_avoidance.adapters.x3_control import X3Control
from uav_avoidance.functional_detectors import EpisodeTracker, Ledger, STEP_NS, analytic_gaps
from uav_avoidance.functional_scenarios import (
    BODY_RADIUS, CATALOG, Layout, Motion, Volume, canonical, catalog, feasible, generate, render_world,
)

PLUGIN = Path("/plugin.so")
ZERO = (0.,0.,0.,0.)
FORWARD = (.5,0.,0.,0.)
ROOT = Path(__file__).resolve().parents[1]


def write_json(path, value):
    with path.open("x", encoding="utf-8") as output:
        json.dump(value,output,indent=2,allow_nan=False)
        output.write("\n")


@contextmanager
def server(layout, *, transform=None):
    with tempfile.TemporaryDirectory(prefix="functional-x3-") as scratch:
        directory=Path(scratch)
        journal=directory/"ticks.tsv"
        world=directory/"functional.sdf"
        log=directory/"server.log"
        world.write_bytes(render_world(layout,plugin=PLUGIN,ledger=journal))
        if transform:
            transform(world)
        partition=f"functional-{uuid4().hex}"
        env=os.environ | {"GZ_PARTITION":partition,"GZ_IP":"127.0.0.1",
                          "GZ_SIM_RESOURCE_PATH":str(ROOT/"assets/drones")}
        diagnostics={"world_sha256":sha256(world.read_bytes()).hexdigest()}
        with log.open("wb") as stream:
            process=subprocess.Popen(["gz","sim","-s","-v","3","--seed","42",str(world)],
                                     env=env,stdout=stream,stderr=subprocess.STDOUT,start_new_session=True)
            try:
                yield partition,journal,diagnostics
            finally:
                if process.poll() is None:
                    os.killpg(process.pid,signal.SIGINT)
                try:
                    diagnostics["exit_code"]=process.wait(timeout=6)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid,signal.SIGKILL)
                    diagnostics["exit_code"]=process.wait(timeout=3)
                text=re.sub(r"\x1b\[[0-9;]*m","",log.read_text(errors="replace"))
                diagnostics["warnings_errors"]=[line for line in text.splitlines() if re.search(r"\[(?:Err|Wrn|Fatal)\]",line)]
                diagnostics["contact_topics"]=[line.split(" [")[-1].rstrip("]") for line in text.splitlines()
                                              if "Contact system publishing on" in line]
        errors = [line for line in diagnostics["warnings_errors"] if re.search(r"\[(?:Err|Fatal)\]", line)]
        if diagnostics["exit_code"] != 0 or errors:
            raise RuntimeError(f"Gazebo exited with status {diagnostics['exit_code']}; reported errors: {errors}")


def open_control(partition):
    return X3Control("functional_x3", partition=partition, verification="light", audit_every=100, timeout_s=10)


def ready(control, ledger, epoch):
    begin=control.pause()
    if begin.iterations or begin.timestamp.nanoseconds:
        raise RuntimeError(f"Functional reset failed: {begin}")
    control.send_twist(0,0,.1,0)
    time.sleep(.05)
    control.step(1000)
    control.send_twist(*ZERO)
    time.sleep(.05)
    after=control.step(650)
    ticks=ledger.read(epoch=epoch,before=begin,end=after)
    hover=ticks[-1]
    compare_pose(control.read_pose().pose,hover)
    if not (0.38 <= hover.position[2] <= 0.7) or hover.pairs:
        raise RuntimeError(f"Functional start was not hover-ready: {hover}")
    return hover, next((tick for tick in ticks if tick.pairs),None)


def compare_pose(pose,tick):
    position=pose.position
    orientation=pose.orientation
    if (pose.timestamp.nanoseconds != tick.time_ns
        or (position.x,position.y,position.z) != tick.position
        or (orientation.x,orientation.y,orientation.z,orientation.w) != tick.orientation):
        raise RuntimeError(f"StateReader and native ledger disagree at {tick.time_ns} ns")


def request_reset(partition):
    from gz.msgs10.world_control_pb2 import WorldControl
    from gz.msgs10.boolean_pb2 import Boolean
    from gz.transport13 import Node,NodeOptions
    options=NodeOptions()
    options.partition=partition
    node=Node(options)
    ok,reply=node.request("/world/functional_x3/control",WorldControl(pause=True,reset={"all":True}),
                          WorldControl,Boolean,2500)
    if not (ok and reply.data):
        raise RuntimeError("Functional reset.all was rejected")
    time.sleep(.16)


def fixture(name,index=0):
    y=0.0
    start=(-1.5,y,.45)
    goal=(3.8,y,.45)
    box=Volume("physical_box","box",(0,0,.65),(.35,.35,.65))
    specs={
        "box": dict(solids=(box,)),
        "cylinder": dict(solids=(Volume("physical_cylinder","cylinder",(0,0,.65),(.35,.35,.65)),)),
        "wall": dict(solids=(Volume("physical_wall","box",(0,0,.65),(.12,1.1,.65)),)),
        "glance":dict(solids=(replace(box,center=(0,.64,.65)),)),
        "crossing_collision":dict(motion=Motion(Volume("moving_box","box",(0,-1.12,.50),(.30,.30,.35)),
                                              (0,.4,0),6.6,7)),
        "transient":dict(motion=Motion(Volume("moving_box","box",(-1.26,.50,.475),(.025,.025,.04)),
                                      (0,-10.,0),6.6,.13)),
        "oncoming":dict(motion=Motion(Volume("moving_box","box",(1.65,0,.50),(.30,.30,.35)),
                                              (-.45,0,0),6.6,7)),
        "goal":dict(goal=(-.3,0,.45)),
        "zone":dict(zones=(Volume("virtual_cylinder","cylinder",(-.30,0,.70),(.3,.3,.7)),)),
        "boundary":dict(lower=(-2.,-3.9,0.)),
        "ground":dict(lower=(-5.75,-3.9,-1.0)),
        "timeout":dict(timeout_s=.5),
        "free":dict(timeout_s=3+index*.05,goal=(4,0,.45)),
        "near":dict(solids=(replace(box,center=(0,.35+.32+[.05,.10,.20,.30][index//5],.65)),),
                    timeout_s=5+index%5*.10),
    }
    if name == "free":
        start=(-1.5,index*.02-.2,.45)
    if name in ("boundary","ground","timeout","transient"):
        action={"boundary":(-.5,0,0,0),"ground":(0,0,-.5,0),"timeout":ZERO,"transient":ZERO}[name]
    else:
        action=FORWARD
    expected={"goal":"goal","zone":"restricted_zone","boundary":"flight_boundary",
              "timeout":"timeout","free":"timeout","near":"timeout"}.get(name,"physical_collision")
    return replace(Layout(name,"probe",index,start,goal,timeout_s=8),**specs[name]),action,expected


def live_trial(case):
    name,index,layout,action,expected=case
    diagnostics={}
    native_messages=[]
    result={"name":name,"index":index,"family":layout.family,"seed":layout.seed,"split":layout.split,
            "expected":expected,"diagnostics":diagnostics}
    try:
        with server(layout) as (partition,journal,diagnostics):
            result["diagnostics"]=diagnostics
            with open_control(partition) as control:
                if name=="box":
                    from gz.msgs10.contacts_pb2 import Contacts
                    from gz.transport13 import Node,NodeOptions
                    options=NodeOptions()
                    options.partition=partition
                    contact_node=Node(options)
                    for k in range(5):
                        if not contact_node.subscribe(Contacts,f"/functional_x3/contact/{k}",native_messages.append):
                            raise RuntimeError("Could not subscribe to stock Contact topic")
                ledger=Ledger(journal)
                try:
                    hover,ground=ready(control,ledger,0)
                    tracker=EpisodeTracker(layout,hover)
                    result["hover_m"]=hover.position
                    result["pre_episode_contact"]=ground.pairs if ground else None
                    first_analytic=first_sensor=after_contact=None
                    decision_window=None
                    minimum_analytic=None
                    while tracker.event is None:
                        decision=control.control_step(action,25)
                        ticks=ledger.read(epoch=0,before=decision.before,end=decision.after)
                        compare_pose(decision.observation.pose,ticks[-1])
                        if layout.solids or layout.motion:
                            for tick in ticks:
                                gaps=analytic_gaps(layout,tick)
                                closest=min(gaps.values())
                                minimum_analytic=closest if minimum_analytic is None else min(minimum_analytic,closest)
                                if first_analytic is None and closest <= 0:
                                    first_analytic={"time_ns":tick.time_ns,
                                                    "object":next(name for name,gap in gaps.items() if gap<=0)}
                        for tick in ticks:
                            if first_sensor is None and tick.pairs:
                                first_sensor=tick
                                after_contact=ticks[-1]
                                decision_window=(ticks[0].time_ns-STEP_NS,ticks[-1].time_ns)
                        tracker.consume(ticks,wall_s=decision.wall_seconds)
                    result["record"]=tracker.outcome()
                    result["matches_expected"]=tracker.event.kind==expected
                    result["first_analytic"]=first_analytic
                    result["minimum_analytic_obstacle_gap_m"]=minimum_analytic
                    if first_sensor:
                        result["first_contact"]={
                            "time_ns":first_sensor.time_ns,"pairs":first_sensor.pairs,"world_position_m":first_sensor.position,
                            "world_quaternion":first_sensor.orientation,"containing_batch_ns":decision_window,
                            "mid_batch":first_sensor.time_ns < decision_window[1],
                            "at_boundary_pairs": after_contact.pairs,
                            "boundary_position_m":after_contact.position,
                            "boundary_orientation":after_contact.orientation,
                        }
                        if first_analytic is not None:
                            result["sensor_minus_analytic_steps"]=(first_sensor.time_ns-first_analytic["time_ns"])/STEP_NS
                    if name=="box":
                        wait_until=time.monotonic()+.2
                        while time.monotonic()<wait_until:
                            if any(message.HasField("header") and message.header.HasField("stamp")
                                   and _time_ns(message.header.stamp)>=hover.time_ns for message in native_messages):
                                break
                            time.sleep(.003)
                        result["transport_contact_stamps_ns"]=sorted({
                            _time_ns(message.header.stamp) for message in native_messages
                            if message.HasField("header") and message.header.HasField("stamp")
                            and _time_ns(message.header.stamp)>hover.time_ns
                        })
                    if name=="near":
                        result["nominal_clearance_m"]=[.05,.10,.20,.30][index//5]
                finally:
                    ledger.close()
    except Exception as error:
        result["error"]=f"{type(error).__name__}: {error}"
        traceback.print_exc()
    print(name,index,result.get("record",{}).get("outcome",result.get("error")),flush=True)
    return result


def repeat_motion():
    layout=generate("oncoming","validation",200000)
    traces=[]
    with server(layout) as (partition,journal,diagnostics):
        ledger=None
        try:
            for epoch in range(6):
                if epoch:
                    request_reset(partition)
                with open_control(partition) as control:
                    if ledger is None:
                        ledger=Ledger(journal)
                    hover,_=ready(control,ledger,epoch)
                    trace=[(hover.time_ns,hover.position,hover.moving)]
                    for _ in range(20):
                        result=control.control_step(FORWARD,25)
                        ticks=ledger.read(epoch=epoch,before=result.before,end=result.after)
                        compare_pose(result.observation.pose,ticks[-1])
                        last=ticks[-1]
                        trace.append((last.time_ns,last.position,last.moving))
                    with GazeboTransportReader("functional_x3",partition=partition,timeout_s=4) as reader:
                        moving=next(item for item in reader.list_models(timeout_s=4) if item.name=="moving_box")
                        a=reader.read_pose(moving,timeout_s=2)
                        time.sleep(.15)
                        b=reader.read_pose(moving,timeout_s=2)
                        if a.timestamp!=b.timestamp or a.position!=b.position:
                            raise RuntimeError("Moving obstacle changed while paused")
                    traces.append(trace)
        finally:
            if ledger:
                ledger.close()
    corresponding = [(a, b) for trace in traces[1:] for a, b in zip(traces[0], trace, strict=True)]
    max_x3_m = max(math.dist(a[1], b[1]) for a, b in corresponding)
    max_obstacle_m = max(math.dist(a[2][:3], b[2][:3]) for a, b in corresponding)
    max_obstacle_quaternion_error = max(math.dist(a[2][3:], b[2][3:]) for a, b in corresponding)
    max_motion_error_m = max(math.dist(moving[:3], layout.motion.at(stamp).center)
                             for trace in traces for stamp, _, moving in trace)
    identical_timestamps = all(a[0] == b[0] for a, b in corresponding)
    return {"traces": traces, "resets": len(traces)-1, "max_x3_m": max_x3_m,
            "max_obstacle_m": max_obstacle_m, "max_motion_law_error_m": max_motion_error_m,
            "max_obstacle_quaternion_error": max_obstacle_quaternion_error,
            "identical_timestamps": identical_timestamps,
            "identical": identical_timestamps and not any((max_x3_m, max_obstacle_m, max_motion_error_m,
                                                           max_obstacle_quaternion_error)),
            "paused_stationary": True, "server": diagnostics}


def reset_contact():
    layout, action, _ = fixture("box")
    events = []
    with server(layout) as (partition, journal, diagnostics):
        ledger = None
        try:
            for epoch in range(2):
                if epoch:
                    request_reset(partition)
                with open_control(partition) as control:
                    if ledger is None:
                        ledger = Ledger(journal)
                    hover, _ = ready(control, ledger, epoch)
                    tracker = EpisodeTracker(layout, hover)
                    while tracker.event is None:
                        result = control.control_step(action, 25)
                        ticks = ledger.read(epoch=epoch, before=result.before, end=result.after)
                        compare_pose(result.observation.pose,ticks[-1])
                        tracker.consume(ticks, wall_s=result.wall_seconds)
                    events.append(tracker.outcome()["terminal"])
        finally:
            if ledger:
                ledger.close()
    return {"events":events,"identical":events[0]==events[1],"server":diagnostics}


def velocity_alternative():
    box=Volume("moving_box","box",(0,2,.6),(.3,.3,.3))
    layout=replace(Layout("velocity_option","probe",0,(-1.5,0,.45),(2,0,.45)),
                   motion=Motion(box,(0,0,0),0,0))

    def configure(path):
        tree=ET.parse(path)
        world=tree.find("world")
        ledger=world.find("./plugin[@name='uav_avoidance::FunctionalLedger']")
        ledger.remove(ledger.find("motion"))
        moving=world.find("./model[@name='moving_box']")
        moving.find("static").text="false"
        link=moving.find("link")
        ET.SubElement(link,"gravity").text="false"
        inertia=ET.SubElement(ET.SubElement(link,"inertial"),"inertia")
        for axis in ("ixx","iyy","izz"):
            ET.SubElement(inertia,axis).text="0.06"
        plugin=ET.SubElement(moving,"plugin",filename="gz-sim-velocity-control-system",
                             name="gz::sim::systems::VelocityControl")
        ET.SubElement(plugin,"initial_linear").text="0.5 0 0"
        tree.write(path,encoding="utf-8")

    with server(layout,transform=configure) as (partition,_,diag):
        samples=[]
        for epoch in range(2):
            if epoch:
                request_reset(partition)
            with open_control(partition) as control:
                control.pause()
                with GazeboTransportReader("functional_x3",partition=partition,timeout_s=4) as reader:
                    moving=next(m for m in reader.list_models(timeout_s=4) if m.name=="moving_box")
                    for _ in range(2):
                        control.step(250)
                        pose=reader.read_pose(moving,timeout_s=3)
                        samples.append({"epoch":epoch,"time_ns":pose.timestamp.nanoseconds,
                                        "position_m":(pose.position.x,pose.position.y,pose.position.z)})
    return {"samples":samples,"server":diag}


def scenario_pool(directory):
    data=catalog()
    manifest={"schema_version":1,"catalog_sha256":sha256(CATALOG.read_bytes()).hexdigest(),"families":{}}
    report={}
    for family in data["families"]:
        identifier=family["id"]
        report[identifier]={}
        for split,(first,last) in data["seed_ranges"].items():
            digest=sha256()
            desc=[]
            rejects=0
            specfile=None if split=="test" else (directory/f"specs-{identifier}-{split}.jsonl").open("xb")
            try:
                for seed in range(first,last+1):
                    layout=generate(identifier,split,seed,allow_test=split=="test")
                    if not feasible(layout):
                        raise RuntimeError("Generator accepted an infeasible layout")
                    payload=canonical(layout)
                    digest.update(payload)
                    rejects+=layout.rejected_candidates
                    if specfile is not None:
                        specfile.write(payload)
                        area=(layout.upper[0]-layout.lower[0])*(layout.upper[1]-layout.lower[1])
                        footprint=lambda obj: math.pi*obj.half[0]**2 if obj.shape=="cylinder" else 4*obj.half[0]*obj.half[1]
                        desc.append((sum(map(footprint,layout.solids))/area,sum(map(footprint,layout.zones))/area,
                                     min((obj.clearance(layout.start)-BODY_RADIUS for obj in layout.solids),default=None)))
            finally:
                if specfile is not None:
                    specfile.close()
            count=last-first+1
            info={"accepted":count,"rejected_candidates":rejects,"rejection_rate":rejects/(count+rejects),
                  "spec_sha256":digest.hexdigest()}
            if desc:
                info["mean_solid_footprint_fraction"]=statistics.fmean(x[0] for x in desc)
                info["mean_zone_footprint_fraction"]=statistics.fmean(x[1] for x in desc)
                info["minimum_start_obstacle_clearance_m"]=min((x[2] for x in desc if x[2] is not None),default=None)
            report[identifier][split]=info
            if split=="test":
                manifest["families"][identifier]={"seeds":list(range(first,last+1)),"spec_sha256":digest.hexdigest()}
    content=json.dumps(manifest,indent=2,sort_keys=True).encode()+b"\n"
    (directory/"sealed-test-manifest.json").write_bytes(content)
    hashes={}
    for family in data["families"]:
        identifier=family["id"]
        a=generate(identifier,"validation",200000)
        b=generate(identifier,"validation",200000)
        first=render_world(a,plugin=Path("/plugin.so"),ledger=Path("/tmp/ticks.tsv"))
        second=render_world(b,plugin=Path("/plugin.so"),ledger=Path("/tmp/ticks.tsv"))
        if first!=second:
            raise RuntimeError("World materialization is not byte-identical")
        hashes[identifier]=sha256(first).hexdigest()
        with tempfile.TemporaryDirectory() as directory_name:
            world=Path(directory_name)/"functional.sdf"
            world.write_bytes(first)
            subprocess.run(["gz","sdf","-k",str(world)],check=True,capture_output=True,timeout=10)
    return {"pool":report,"sealed_manifest_sha256":sha256(content).hexdigest(),"sdf_sha256":hashes}


def throughput_worker(index, barrier, queue, seconds, address):
    previous=runpy.run_path(str(ROOT/"tests/x3-throughput-v2.py"))
    layout=generate("mixed","validation",200000+index)
    try:
        with server(layout) as (partition,journal,diag):
            control=open_control(partition)
            ledger=Ledger(journal)
            client=Client(address,family="AF_UNIX")
            try:
                hover,_=ready(control,ledger,0)
                tracker=EpisodeTracker(layout,hover)
                observation=previous["position_row"](control.read_pose())
                count=epoch=0
                profiles=[0.,0.,0.,0.]
                terminal_counts={}
                barrier.wait(timeout=60)
                started=time.perf_counter()
                while time.perf_counter()-started<seconds:
                    t0=time.perf_counter()
                    action=previous["command_from"](client,observation)
                    t1=time.perf_counter()
                    result=control.control_step(action,25)
                    t2=time.perf_counter()
                    ticks=ledger.read(epoch=epoch,before=result.before,end=result.after)
                    compare_pose(result.observation.pose,ticks[-1])
                    t3=time.perf_counter()
                    event=tracker.consume(ticks,wall_s=result.wall_seconds)
                    observation=previous["position_row"](result.observation)
                    t4=time.perf_counter()
                    for k,value in enumerate((t1-t0,t2-t1,t3-t2,t4-t3)):
                        profiles[k]+=value
                    count+=1
                    if event:
                        terminal_counts[event.kind]=terminal_counts.get(event.kind,0)+1
                        control.close()
                        request_reset(partition)
                        epoch+=1
                        control=open_control(partition)
                        hover,_=ready(control,ledger,epoch)
                        tracker=EpisodeTracker(layout,hover)
                        observation=previous["position_row"](control.read_pose())
                    if not index and count%500==0:
                        print(f"Throughput worker 0: {count} decisions, {epoch} resets",flush=True)
                ended=time.perf_counter()
            finally:
                control.close()
                ledger.close()
                client.close()
        queue.put({"index":index,"decisions":count,"resets":epoch,"outcomes":terminal_counts,
                   "start":started,"end":ended,"profile_totals_s":dict(zip(
                       ("inference","control","ledger","tracker"),profiles,strict=True)), "server":diag})
    except Exception as error:
        traceback.print_exc()
        barrier.abort()
        queue.put({"index":index,"error":f"{type(error).__name__}: {error}"})


def throughput(seconds,address):
    ctx=multiprocessing.get_context("spawn")
    barrier,queue=ctx.Barrier(10),ctx.Queue()
    workers=[ctx.Process(target=throughput_worker,args=(i,barrier,queue,seconds,address)) for i in range(10)]
    for item in workers:
        item.start()
        time.sleep(.1)
    try:
        results=[queue.get(timeout=seconds+85) for _ in workers]
    finally:
        for item in workers:
            item.join(timeout=6)
            if item.is_alive():
                item.terminate()
                item.join(timeout=3)
    if any("error" in row for row in results):
        return {"error":"A functional throughput worker failed","workers":results}
    elapsed=max(r["end"] for r in results)-min(r["start"] for r in results)
    total=sum(r["decisions"] for r in results)
    return {"seconds":elapsed,"decisions":total,"decisions_s":total/elapsed,
            "resets":sum(r["resets"] for r in results),"workers":results,
            "mean_components_ms":{component:1000*sum(r["profile_totals_s"][component] for r in results)/total
                                   for component in results[0]["profile_totals_s"]}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase",choices=("pool","fixture","validation","repeat","throughput","pilot","reset_contact","velocity_alternative"))
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--seconds",type=float,default=180)
    parser.add_argument("--policy-socket",default="/ipc/policy.sock")
    args=parser.parse_args()
    name=args.phase
    try:
        if name=="pool":
            result=scenario_pool(args.output.parent)
        elif name=="repeat":
            result=repeat_motion()
        elif name=="throughput":
            result=throughput(args.seconds,args.policy_socket)
        elif name=="reset_contact":
            result=reset_contact()
        elif name=="velocity_alternative":
            result=velocity_alternative()
        else:
            if name in ("fixture","pilot"):
                kinds=("box","cylinder","wall","crossing_collision","glance","ground","goal",
                       "zone","boundary","timeout","transient","oncoming")
                examples=[(kind,0,*fixture(kind)) for kind in kinds]
                if name=="fixture":
                    examples.extend((kind,i,*fixture(kind,i)) for kind in ("near","free") for i in range(20))
                else:
                    examples=[examples[0],examples[3],examples[-1]]
            else:
                examples=[("family",i,generate(family["id"],"validation",i),FORWARD,
                           "physical_collision" if family["motion"]=="oncoming" else "goal")
                          for family in catalog()["families"] for i in range(200000,200003)]
            with ProcessPoolExecutor(max_workers=6,mp_context=multiprocessing.get_context("spawn")) as executor:
                trials=list(executor.map(live_trial,examples))
            result={"trials":trials,"completed":sum("record" in trial for trial in trials),
                    "expected_matches":sum(trial.get("matches_expected",False) for trial in trials)}
    except Exception as error:
        traceback.print_exc()
        result={"error":f"{type(error).__name__}: {error}"}
    write_json(args.output,result)
    mismatches = any(not trial.get("matches_expected") for trial in result.get("trials", []))
    return int("error" in result or mismatches or result.get("identical") is False)


if __name__=="__main__":
    raise SystemExit(main())
