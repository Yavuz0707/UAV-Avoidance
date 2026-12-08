#!/usr/bin/env python3
"""Measure the prepared-server pipeline and altitude option offline."""

import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
import json
import math
import multiprocessing as mp
import os
from pathlib import Path
import runpy
import signal
import statistics
import time

import numpy as np

from uav_avoidance.environment import EnvironmentConfig, UAVAvoidanceEnv
from uav_avoidance.functional_scenarios_v2 import catalog, generate

PLUGIN = Path("/plugin.so")
ROOT = Path(__file__).resolve().parent
FAMILIES = tuple(row["id"] for row in catalog()["families"])
CTX = mp.get_context("spawn")


def mean(values):
    return statistics.fmean(values) if values else None


def config(*, families=FAMILIES, prefetch=False, scale=1.0, fault_limit=.005):
    return EnvironmentConfig(PLUGIN, split="validation", families=families, prefetch=prefetch,
                             z_action_scale=scale, fault_fraction_limit=fault_limit)


def equivalent(job):
    family, seed = job
    options = {"family": family, "layout_seed": seed}
    traces = []
    metrics = []
    for prepared in (False, True):
        with closing(UAVAvoidanceEnv(config(families=(family,), prefetch=prepared))) as env:
            if prepared:
                env.prepare_next(seed=seed, options=options)
            obs, _ = env.reset(seed=seed, options=options)
            metrics.append(env.last_metrics)
            start = env._tick.position
            observations, rewards = [obs], []
            poses, ticks = [start], [env._tick.time_ns]
            for step in range(31):
                command = np.array((.3,.02,-.01), dtype=np.float32) if step>5 else np.zeros(3,dtype=np.float32)
                obs,reward,terminated,truncated,info = env.step(command)
                if terminated or truncated:
                    raise RuntimeError(f"Unexpected terminal event: {info}")
                observations.append(obs)
                rewards.append(reward)
                poses.append(env._tick.position)
                ticks.append(env._tick.time_ns)
            traces.append((np.array(observations), rewards, poses, ticks))
    observation_equal = np.array_equal(traces[0][0], traces[1][0])
    rewards_equal = traces[0][1] == traces[1][1]
    deviation = max(math.dist(a,b) for a,b in zip(traces[0][2],traces[1][2],strict=True))
    result = {"family":family,"seed":seed,"observations_equal":observation_equal,"rewards_equal":rewards_equal,
              "time_equal":traces[0][3]==traces[1][3],"max_deviation_m":deviation,
              "prefetched":metrics[1]["prefetched"],"samples":len(traces[0][0])}
    print(result,flush=True)
    return result


def equivalence():
    with ProcessPoolExecutor(max_workers=6,mp_context=CTX) as pool:
        rows=list(pool.map(equivalent,[(family,seed) for family in FAMILIES for seed in range(200000,200005)]))
    return {"cases":rows,"pass":all(r["observations_equal"] and r["rewards_equal"] and r["time_equal"]
                                    and r["max_deviation_m"]==0 and r["prefetched"] for r in rows)}


def orphan():
    from task138_vector_checks import current_gazebo
    from uav_avoidance.environment_vec import make_vec_env

    initial=current_gazebo()
    with closing(make_vec_env(config(prefetch=True,fault_limit=1.0),2,seed=101)) as vector:
        vector.reset()
        deadline=time.monotonic()+18
        while len(current_gazebo()-initial)<4 and time.monotonic()<deadline:
            time.sleep(.1)
        before=len(current_gazebo()-initial)
        old=vector.worker_pids[0]
        os.kill(old,signal.SIGKILL)
        obs,_,done,info=vector.step(np.zeros((2,3),dtype=np.float32))
        assert before>=4 and done[0] and info[0]["worker_restarted"] and obs.shape==(2,36)
        assert vector.fault_budget.faults==1
        restart=vector.restart_count
    deadline=time.monotonic()+5
    while current_gazebo()-initial and time.monotonic()<deadline:
        time.sleep(.1)
    leaked=len(current_gazebo()-initial)
    return {"owned_processes_before_crash":before,"orphan_processes":leaked,"restarts":restart,"pass":leaked==0}


def current_memory():
    values={}
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith(("MemTotal:","MemAvailable:")):
            key,rest=line.split(":",1)
            values[key]=int(rest.split()[0])*1024
    return values["MemTotal"],values["MemAvailable"]


def throughput(args):
    from task138_vector_checks import current_gazebo,rss
    from uav_avoidance.environment_vec import make_vec_env

    n=args.workers
    rng=np.random.default_rng(8128)
    outcomes=Counter()
    fault_reasons=[]
    reset_s=[]
    waits=[]
    memory=[]
    hits=ready=restart=fault=0
    finished=0
    initial=current_gazebo()
    _,available=current_memory()
    with closing(make_vec_env(config(prefetch=True,fault_limit=args.profile_fault_limit),n,seed=72)) as vector:
        vector.reset()
        started=time.perf_counter()
        next_sample=0
        while time.perf_counter()-started<args.seconds:
            mark=time.perf_counter()
            _,_,dones,infos=vector.step(rng.uniform(-1,1,(n,3)).astype(np.float32))
            elapsed=time.perf_counter()-started
            waits.append(elapsed)
            for done,info,metric in zip(dones,infos,vector.metrics_last,strict=True):
                for field in ("prefetch_fault","fault_reason","reset_sim_fault"):
                    if field in info:
                        fault_reasons.append({"elapsed_s":elapsed,"kind":field,"reason":info[field],
                                              "layout_id":info.get("layout_id")})
                if done:
                    record=info.get("episode_outcome")
                    outcomes[record["outcome"] if record else "fault"]+=1
                    if "reset_wall_s" in metric:
                        reset_s.append(metric["reset_wall_s"])
                    hits+=bool(metric.get("prefetched"))
                    ready+=bool(metric.get("prefetch_ready"))
            if elapsed>=next_sample:
                total,avail=current_memory()
                r=rss([os.getpid(),*vector.worker_pids])
                memory.append({"elapsed_s":elapsed,"rss_bytes":r,"available_bytes":avail,"total_bytes":total})
                print(f"N={n} {elapsed:.0f}s {len(waits)*n} decisions, memory {avail/2**30:.2f} GiB",flush=True)
                next_sample+=10
                if avail < .55*2**30:
                    break
            if vector.fault_budget.exceeded:
                break
        wall=time.perf_counter()-started
        restart=vector.restart_count
        fault=vector.fault_budget.faults
        finished=len(waits)*n
    leaks=len(current_gazebo()-initial)
    return {"workers":n,"elapsed_s":wall,"decisions":finished,"decisions_s":finished/wall,
            "episodes":outcomes.total(),"episodes_per_hour":3600*outcomes.total()/wall,"outcomes":dict(outcomes),
            "visible_reset_mean_s":mean(reset_s),"visible_reset_p95_s":sorted(reset_s)[math.ceil(.95*len(reset_s))-1] if reset_s else None,
            "prefetch_hits":hits,"prefetch_ready":ready,"faults":fault,"fault_reasons":fault_reasons,"restarts":restart,"orphan_processes":leaks,
            "peak_rss_bytes":max(m["rss_bytes"] for m in memory),"min_available_bytes":min(m["available_bytes"] for m in memory),
            "initial_available_bytes":available,"memory":memory,
            "profile_fault_fraction_limit":args.profile_fault_limit,"sustained":wall>=args.seconds,"headroom_met":min(m["available_bytes"] for m in memory)>=1.5*2**30,
            "first_minute_decisions_s":sum(s<=60 for s in waits)*n/60 if wall>=60 else None,
            "last_minute_decisions_s":sum(s>wall-60 for s in waits)*n/60 if wall>=60 else None}


class AltitudeEvidenceEnv(UAVAvoidanceEnv):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.altitude_range=None

    def step(self,action):
        out=super().step(action)
        z=out[4].get("altitude_m")
        if z is not None:
            if self.altitude_range is None:
                self.altitude_range=(z,z)
            else:
                self.altitude_range=(min(z,self.altitude_range[0]),max(z,self.altitude_range[1]))
        return out


def altitude_job(job):
    family,seed,mode,scale=job
    rr=runpy.run_path(str(ROOT/"task13-8-verification.py"))
    with closing(AltitudeEvidenceEnv(config(families=(family,),scale=scale,fault_limit=1.0))) as env:
        row=rr["run_episode"](env,family,seed,mode)
        row["observed_altitude_range_m"]=env.altitude_range
    row["z_action_scale"]=scale
    row.pop("observation_samples_s",None)
    print(f"{family} {seed} {mode} z={scale} {row['outcome']['outcome'] if row['outcome'] else row['fault_reason']}",
          flush=True)
    return row


def summarize_altitude(rows):
    summaries=[]
    for scale in (1.,.25):
        for family in FAMILIES:
            for mode in ("zero","random","straight"):
                samples=[x for x in rows if x["family"]==family and x["mode"]==mode and x["z_action_scale"]==scale]
                if not samples:
                    continue
                outcomes=[x["outcome"] for x in samples if x["outcome"]]
                counts=Counter(o["outcome"] for o in outcomes)
                counts["fault"]=sum(x["sim_fault"] for x in samples)
                summaries.append({"family":family,"mode":mode,"z_action_scale":scale,"episodes":len(samples),
                                  "outcomes":dict(counts),"z_min":sum(o["terminal"]["identifier"]=="z_min" for o in outcomes),
                                  "z_max":sum(o["terminal"]["identifier"]=="z_max" for o in outcomes),
                                  "mean_decisions":mean([x["decisions"] for x in samples]),
                                  "max_yaw_rad":max((x["max_yaw_drift_rad"] for x in samples if x["max_yaw_drift_rad"] is not None),default=None)})
    return summaries


def altitude(args):
    jobs=[(family,seed,mode,scale) for scale in args.scales for family in FAMILIES
          for mode in ("zero","random","straight") for seed in range(200000,200010)]
    with ProcessPoolExecutor(max_workers=args.workers,mp_context=CTX) as pool:
        rows=list(pool.map(altitude_job,jobs))
    heights={}
    for family in FAMILIES:
        sampled=[generate(family,"validation",seed).layout for seed in range(200000,200100)]
        solids=[v.center[2]+v.half[2] for lay in sampled for v in lay.solids]
        movers=[lay.motion.volume.center[2]+lay.motion.volume.half[2] for lay in sampled if lay.motion]
        zones=[v.center[2]+v.half[2] for lay in sampled for v in lay.zones]
        heights[family]={"physical_tops_m":sorted(set(solids+movers)),"zone_tops_m":sorted(set(zones)),
                         "goal_altitudes_m":sorted({lay.goal[2] for lay in sampled})}
    return {"trials":rows,"summary":summarize_altitude(rows),"heights":heights}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=("equivalence","orphan","throughput","altitude"))
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--seconds",type=float,default=300)
    parser.add_argument("--workers",type=int,default=10)
    parser.add_argument("--scales",type=float,nargs="+",default=[1.,.25])
    parser.add_argument("--profile-fault-limit",type=float,default=.005)
    args=parser.parse_args()
    operations={"equivalence":equivalence,"orphan":orphan,"throughput":lambda:throughput(args),"altitude":lambda:altitude(args)}
    t=time.perf_counter()
    result=operations[args.phase]()
    result["wall_s"]=time.perf_counter()-t
    with args.output.open("x") as out:
        json.dump(result,out,indent=2,allow_nan=False)
        out.write("\n")
    return int(result.get("pass") is False)


if __name__=="__main__":
    raise SystemExit(main())
