"""Evidence helpers for the Task 13.8 VecEnv runner."""

from collections import Counter
from contextlib import closing
import math
import os
from pathlib import Path
import signal
import statistics
import time

import numpy as np
from stable_baselines3.common.vec_env import VecNormalize

from uav_avoidance.environment import EnvironmentConfig
from uav_avoidance.environment_vec import make_vec_env


def all_processes():
    states={}
    for p in Path("/proc").iterdir():
        if not p.name.isdigit():
            continue
        try:
            line=(p/"stat").read_text()
            fields=line[line.rfind(")")+2:].split()
            states[int(p.name)]=(fields[0],int(fields[1]),int(fields[2]),int(fields[21])*os.sysconf("SC_PAGE_SIZE"))
        except (OSError,ValueError,IndexError):
            pass
    return states


def descendants(roots,table):
    known=set(roots)
    while True:
        more={pid for pid,(_,parent,_,_) in table.items() if parent in known}-known
        if not more:
            return known
        known.update(more)


def rss(roots):
    table=all_processes()
    return sum(table[k][3] for k in descendants(roots,table) if k in table)


def current_gazebo():
    active=set()
    for pid,(state,_,_,_) in all_processes().items():
        if state=="Z":
            continue
        try:
            args=(Path("/proc")/str(pid)/"cmdline").read_bytes()
            if b"/tmp/task138-world-" in args and b"functional.sdf" in args:
                active.add(pid)
        except OSError:
            pass
    return active


def vector_check(args):
    n=args.workers
    config=EnvironmentConfig(Path("/plugin.so"),split="validation",fault_fraction_limit=1.0)
    before=current_gazebo()
    with closing(make_vec_env(config,n,seed=42)) as vector:
        vector.seed_workers([12]*n)
        vector.set_options({"family":"s3_encounter","layout_seed":200005})
        observations=vector.reset()
        reset_equal=all(np.array_equal(observations[0],row) for row in observations)
        partitions=[m["partition"] for m in vector.metrics_last]
        same_positions=[]
        for i in range(12):
            action=np.tile(np.array([.32,.05,.03],dtype=np.float32),(n,1))
            s,r,dones,info=vector.step(action)
            same_positions.append(all(np.array_equal(s[0],q) for q in s) and bool(np.all(r==r[0])))
            if np.any(dones):
                raise RuntimeError("Isolation trajectory unexpectedly stopped")

        expected_peer_times=[m["simulation_time_ns"] for m in info]
        old_worker=vector.worker_pids[0]
        old_partition=partitions[0]
        os.kill(old_worker,signal.SIGKILL)
        actions=np.zeros((n,3),dtype=np.float32)
        s,r,dones,info=vector.step(actions)
        peers=[m["simulation_time_ns"] for m in info[1:]]
        crash={"fault":bool(info[0].get("sim_fault")),"truncated":bool(info[0]["TimeLimit.truncated"]),
               "restarted":bool(info[0].get("worker_restarted")),
               "old_pid":old_worker,"new_pid":vector.worker_pids[0],"old_partition":old_partition,
               "new_partition":vector.metrics_last[0]["partition"],
               "peers_advanced_exactly":all(x-y==100_000_000 for x,y in zip(peers,expected_peer_times[1:],strict=True))}
        assert crash["fault"] and crash["truncated"] and crash["restarted"]
        assert crash["old_pid"]!=crash["new_pid"] and crash["old_partition"]!=crash["new_partition"]
        assert crash["peers_advanced_exactly"] and vector.fault_budget.faults==1
        assert vector.restart_count==1 and np.sum(dones)==1 and reset_equal and all(same_positions)
        assert len(set(partitions))==n

    # Validate the standard VecNormalize wrapper without training or saving statistics.
    with closing(VecNormalize(make_vec_env(config,1,seed=4),training=False,norm_reward=False)) as normalized:
        obs=normalized.reset()
        result=normalized.step(np.zeros((1,3),dtype=np.float32))
        compatible=obs.shape==(1,36) and result[0].shape==(1,36)
    deadline=time.monotonic()+8
    while current_gazebo()-before and time.monotonic()<deadline:
        time.sleep(.1)
    remaining=current_gazebo()-before
    if remaining:
        raise RuntimeError(f"Leaked Gazebo processes: {sorted(remaining)}")
    return {"workers":n,"partitions":partitions,"reset_equal":reset_equal,"identical_steps":sum(same_positions),
            "crash":crash,"vecnormalize_smoke":compatible,"orphans":len(remaining)}


def throughput_check(args):
    n=args.workers
    config=EnvironmentConfig(Path("/plugin.so"),split="validation",
                             families=("s1_static","s2_narrow_passage","s3_encounter","s4_side_crossing",
                                       "s5_multiple_threat","x1_restricted_zone"))
    rng=np.random.default_rng(8128)
    before=current_gazebo()
    decisions=[]
    resets=[]
    obs_times=[]
    counts=Counter()
    memory=[]
    with closing(make_vec_env(config,n,seed=72)) as vector:
        vector.reset()
        started=time.perf_counter()
        second=0
        while time.perf_counter()-started<args.seconds:
            obs,rewards,dones,infos=vector.step(rng.uniform(-1,1,size=(n,3)).astype(np.float32))
            elapsed=time.perf_counter()-started
            decisions.append(elapsed)
            for done,info,time_info in zip(dones,infos,vector.metrics_last,strict=True):
                if "observation_wall_s" in time_info:
                    obs_times.append(time_info["observation_wall_s"])
                if done:
                    if "reset_wall_s" in time_info:
                        resets.append(time_info["reset_wall_s"])
                    record=info.get("episode_outcome")
                    counts[record["outcome"] if record else "fault"]+=1
            if elapsed>=second:
                memory.append((elapsed,rss([os.getpid(),*vector.worker_pids])))
                second+=10
            if vector.fault_budget.exceeded:
                break
        wall=time.perf_counter()-started
        faults=vector.fault_budget.faults
        restarts=vector.restart_count
    deadline=time.monotonic()+8
    while current_gazebo()-before and time.monotonic()<deadline:
        time.sleep(.1)
    remaining=current_gazebo()-before
    n_decisions=n*len(decisions)
    reset_mean=statistics.fmean(resets) if resets else None
    return {"workers":n,"elapsed_s":wall,"decisions":n_decisions,
            "decisions_s":n_decisions/wall,"episodes":counts.total(),"episodes_hour":counts.total()*3600/wall,
            "outcomes":dict(counts),"faults":faults,"restarts":restarts,
            "first_minute_decisions_s":sum(t<=60 for t in decisions)*n/60 if wall>=60 else None,
            "last_minute_decisions_s":sum(t>wall-60 for t in decisions)*n/60 if wall>=60 else None,
            "reset_mean_s":reset_mean,"observation_mean_s":statistics.fmean(obs_times) if obs_times else None,
            "observation_p95_s":sorted(obs_times)[math.ceil(.95*len(obs_times))-1] if obs_times else None,
            "rss_samples_bytes":memory,"rss_growth_bytes":memory[-1][1]-memory[0][1] if memory else None,
            "orphans":len(remaining),"fault_abort":wall<args.seconds}


def no_reset_comparison(args):
    n=args.workers
    config=EnvironmentConfig(Path("/plugin.so"),split="validation",families=("s1_static",))
    with closing(make_vec_env(config,n,seed=72)) as vector:
        vector.set_options({"layout_seed":200009})
        vector.reset()
        actions=np.zeros((n,3),dtype=np.float32)
        started=time.perf_counter()
        for _ in range(120):
            _,_,dones,_=vector.step(actions)
            if np.any(dones):
                raise RuntimeError("No-reset comparison ended an episode")
        elapsed=time.perf_counter()-started
    return {"workers":n,"elapsed_s":elapsed,"decisions":n*120,"decisions_s":n*120/elapsed,
            "resets":0,"faults":0,"probe":"fixed validation layout and zero action; initial reset excluded"}


def vec_evidence(args):
    if args.phase=="vec":
        return vector_check(args)
    if args.phase=="no_reset":
        return no_reset_comparison(args)
    return throughput_check(args)
