"""Restartable SB3 VecEnv for isolated simulator processes."""

from dataclasses import dataclass
import multiprocessing as mp
from pathlib import Path
import signal
import tempfile
import time

import gymnasium as gym
import numpy as np
from stable_baselines3.common.vec_env import VecEnv

from .environment import FaultBudget, SimulationFault, make_observation_space
from .environment_session import signal_group
from .environment_prefetch import PreparationSlots
from .environment_worker import run_worker
from .fault_journal import write_fault


@dataclass(slots=True)
class _Worker:
    process: object
    pipe: object
    pid_file: Path


class _Disconnected(Exception):
    pass


class IsolatedVecEnv(VecEnv):
    """One Python process and one private Gazebo episode per vector index."""

    def __init__(self,config,n_workers,*,seed=None,reply_timeout_s=25.0,repeat_selected_layout=False):
        if type(n_workers) is not int or n_workers<1:
            raise ValueError("At least one worker is required")
        self.config=config
        self._repeat_selected_layout = repeat_selected_layout
        self._reset_layouts = [None] * n_workers
        self.timeout=reply_timeout_s
        self._reset_reply_timeout = reply_timeout_s + (22 if config.retry_startup else 0)
        self.fault_budget=FaultBudget(config.fault_fraction_limit)
        self._last_fault = None
        self.restart_count=0
        self.metrics_last=[]
        self._ctx=mp.get_context("spawn")
        self._scratch=tempfile.TemporaryDirectory(prefix="task138-workers-")
        self._preparation_slots=(PreparationSlots(tuple(Path(self._scratch.name)/f"prepare-{i}.lock"
                                                        for i in range(min(n_workers,4)))) if config.prefetch else None)
        self._workers=[]
        self._closed=False
        self._pending=False
        self._last_obs=[]
        self._resume_pending=False
        self._seed_base=[None]*n_workers
        self._episode_counts=[0]*n_workers
        try:
            for index in range(n_workers):
                self._workers.append(self._spawn(index))
            super().__init__(n_workers,make_observation_space(config),
                             gym.spaces.Box(-1.,1.,(3,),dtype=np.float32))
            self.seed(seed)
        except BaseException:
            self.close()
            raise

    @property
    def worker_pids(self):
        return tuple(slot.process.pid for slot in self._workers)

    def seed_workers(self,seeds):
        if len(seeds)!=len(self._workers):
            raise ValueError("Provide one seed per worker")
        self._seeds=list(seeds)

    def episode_cursor(self):
        """Describe the layouts and seed counters at a completed vector step."""
        if self._pending:
            raise RuntimeError("Cannot checkpoint while a vector step is pending")
        return {
            "base_seeds": self._seed_base.copy(),
            "episode_indices": self._episode_counts.copy(),
            "layouts": [info.copy() for info in self.reset_infos],
            "faults": self.fault_budget.faults,
            "episodes": self.fault_budget.episodes,
            "restarts": self.restart_count,
        }

    def resume_episode_cursor(self, cursor):
        """Start at the next distinct episode per worker after a restart."""
        if self._last_obs:
            raise RuntimeError("The cursor can only be restored before reset")
        self._seed_base = list(cursor["base_seeds"])
        self._episode_counts = [index + 1 for index in cursor["episode_indices"]]
        self.seed_workers([None] * len(self._workers))
        self._resume_pending=True
        self.fault_budget.faults = cursor["faults"]
        self.fault_budget.episodes = cursor["episodes"]
        self.restart_count = cursor["restarts"]
        self.fault_budget.begin_attempt()

    def _spawn(self,index):
        a,b=self._ctx.Pipe()
        path=Path(self._scratch.name)/f"{index}.pid"
        child=self._ctx.Process(target=run_worker,args=(b,self.config,path,self._preparation_slots),daemon=not self.config.prefetch)
        child.start()
        b.close()
        return _Worker(child,a,path)

    @staticmethod
    def _send(slot,operation,data):
        try:
            slot.pipe.send((operation,data))
        except (BrokenPipeError,EOFError,OSError) as error:
            raise _Disconnected(str(error)) from error

    def _recv(self,slot,deadline):
        try:
            if not slot.pipe.poll(max(0,deadline-time.monotonic())):
                raise _Disconnected("worker reply timed out")
            kind,data=slot.pipe.recv()
        except (EOFError,OSError) as error:
            raise _Disconnected("worker connection closed") from error
        if kind=="sim_error":
            raise SimulationFault(data)
        if kind=="error":
            raise RuntimeError(f"Worker {data[0]}: {data[1]}")
        return data

    @staticmethod
    def _stop_worker(slot,*,graceful=True):
        if graceful and slot.process.is_alive():
            try:
                slot.pipe.send(("close",None))
            except (OSError,EOFError):
                pass
        slot.process.join(timeout=0.8 if graceful else 0.0)
        if slot.process.is_alive():
            slot.process.terminate()
            slot.process.join(timeout=1)
        if slot.process.is_alive():
            slot.process.kill()
            slot.process.join(timeout=2)
        paths=(slot.pid_file,*slot.pid_file.parent.glob(f"{slot.pid_file.name}.*"))
        groups=[]
        for path in paths:
            try:
                pid=int(path.read_text(encoding="ascii"))
            except (ValueError,FileNotFoundError):
                continue
            groups.append(pid)
            signal_group(pid,signal.SIGCONT)
            signal_group(pid,signal.SIGINT)
            path.unlink(missing_ok=True)
        if groups:
            time.sleep(.12)
            for pid in groups:
                signal_group(pid,signal.SIGKILL)
        slot.pipe.close()

    def _count_fault(self, index, stage, reason, layout):
        self.fault_budget.record(True, episode=stage in ("vector_step", "vector_disconnected"))
        self._last_fault = {"worker": index, "origin": stage, "layout_id": layout.get("layout_id"),
                            "reason": str(reason)}
        write_fault(self.config.fault_log, stage, reason, worker=index,
                    worker_pid=self._workers[index].process.pid, layout_id=layout.get("layout_id"),
                    split=self.config.split, scored=False,
                    faults=self.fault_budget.faults, episodes=self.fault_budget.episodes)

    def _check_fault_budget(self):
        if not self.fault_budget.exceeded:
            return
        message = (f"Fault threshold exceeded: {self.fault_budget.attempt_faults}/"
                   f"{self.fault_budget.attempt_episodes} episodes in this attempt")
        if self._last_fault is not None:
            last = self._last_fault
            message += (f"; last fault in {last['origin']} on worker {last['worker']} "
                        f"({last['layout_id']}): {last['reason']}")
        write_fault(self.config.fault_log, "fault_budget", message, triggering_fault=self._last_fault)
        raise SimulationFault(message)

    def _restart(self,index):
        self._stop_worker(self._workers[index],graceful=False)
        self._workers[index]=self._spawn(index)
        self.restart_count+=1

    def _episode_seed(self,index,offset):
        base=self._seed_base[index]
        if base is None:
            return None
        return int(np.random.SeedSequence([base,self._episode_counts[index]+offset]).generate_state(1)[0])

    def _next_seed(self,index):
        self._episode_counts[index]+=1
        return self._episode_seed(index,0)

    def _reset_worker(self,index,seed,options):
        slot=self._workers[index]
        self._send(slot,"reset",{"seed":seed,"options":options,"prepare_seed":self._episode_seed(index,1),
                                      "prepare_options":self._reset_layouts[index]})
        return self._recv(slot,time.monotonic()+self._reset_reply_timeout)

    def reset(self):
        if self._pending:
            raise RuntimeError("Wait for the active vector step before resetting")
        for i,value in enumerate(self._seeds):
            if value is not None:
                self._seed_base[i]=int(value)
                self._episode_counts[i]=0
        reset_seeds = ([self._episode_seed(i, 0) for i in range(len(self._workers))]
                       if self._resume_pending else self._seeds)
        self._resume_pending=False
        if self._repeat_selected_layout:
            if any(not options or "layout_seed" not in options or "family" not in options
                   for options in self._options):
                raise ValueError("Pinned validation requires an explicit layout for each worker")
            self._reset_layouts = [options.copy() for options in self._options]
        failed=set()
        for i,slot in enumerate(self._workers):
            try:
                self._send(slot,"reset",{"seed":reset_seeds[i],"options":self._options[i],"prepare_seed":self._episode_seed(i,1),
                                              "prepare_options":self._reset_layouts[i]})
            except _Disconnected:
                failed.add(i)
        deadline=time.monotonic()+self._reset_reply_timeout
        observations=[]
        metrics=[]
        for i,slot in enumerate(self._workers):
            try:
                if i in failed:
                    raise _Disconnected("worker unavailable at reset")
                obs,info,timing=self._recv(slot,deadline)
            except (_Disconnected,SimulationFault) as error:
                self._count_fault(i, "vector_reset", error, self.reset_infos[i])
                self._restart(i)
                obs,info,timing=self._reset_worker(i,reset_seeds[i],self._options[i])
            observations.append(obs)
            metrics.append(timing)
            if "prefetch_fault" in timing:
                self._count_fault(i, "vector_prefetch", timing["prefetch_fault"], info)
            if "startup_retry" in timing:
                self._count_fault(i, "vector_startup_retry", timing["startup_retry"], info)
            self.reset_infos[i]=info
        self.metrics_last=metrics
        self._last_obs=observations
        self._reset_seeds()
        self._reset_options()
        return np.stack(observations)

    def step_async(self,actions):
        if self._pending or not self._last_obs:
            raise RuntimeError("Reset the vector and wait for any previous step")
        self._check_fault_budget()
        if len(actions)!=len(self._workers):
            raise ValueError("Expected one action per worker")
        self._faulted={}
        # Sending an episode seed on every step does not advance the next
        # episode number. The worker uses it only when an episode ends.
        for i,(slot,action) in enumerate(zip(self._workers,actions,strict=True)):
            seed=self._episode_seed(i,1)
            try:
                self._send(slot,"step",(action,seed,self._episode_seed(i,2),self._reset_layouts[i]))
            except _Disconnected as error:
                self._faulted[i]=str(error)
        self._pending=True

    def step_wait(self):
        if not self._pending:
            raise RuntimeError("No vector step is pending")
        self._pending=False
        deadline=time.monotonic()+self._reset_reply_timeout
        observations,rewards,dones,infos,metrics=[],[],[],[],[]
        for i,slot in enumerate(self._workers):
            try:
                if i in self._faulted:
                    raise _Disconnected(self._faulted[i])
                obs,reward,done,info,reset_info,timing=self._recv(slot,deadline)
            except _Disconnected as error:
                self._count_fault(i, "vector_disconnected", error, self.reset_infos[i])
                self._restart(i)
                obs,reset_info,timing=self._reset_worker(i,self._next_seed(i),self._reset_layouts[i])
                reward,done=0.0,True
                info=self.reset_infos[i] | {"sim_fault":True,"fault_reason":str(error),
                                            "worker_restarted":True,"TimeLimit.truncated":True,
                                            "terminal_observation":self._last_obs[i].copy()}
            else:
                if done:
                    self._episode_counts[i]+=1
                    if info.get("sim_fault", False):
                        self._count_fault(i, "vector_step", info["fault_reason"], info)
                    else:
                        self.fault_budget.record(False)
                    if "reset_sim_fault" in info:
                        self._count_fault(i, "vector_autoreset", info["reset_sim_fault"], info)
                        self._restart(i)
                        obs,reset_info,timing=self._reset_worker(i,self._next_seed(i),self._reset_layouts[i])
            if "prefetch_fault" in timing:
                self._count_fault(i, "vector_prefetch", timing["prefetch_fault"], reset_info or info)
                info["prefetch_fault"]=timing["prefetch_fault"]
            if "startup_retry" in timing:
                self._count_fault(i, "vector_startup_retry", timing["startup_retry"], reset_info or info)
            if done:
                self.reset_infos[i]=reset_info
            observations.append(obs)
            rewards.append(reward)
            dones.append(done)
            infos.append(info)
            metrics.append(timing)
        self._last_obs=observations
        self.metrics_last=metrics
        return np.stack(observations),np.asarray(rewards,dtype=np.float32),np.asarray(dones,dtype=bool),infos

    def _query(self,operation,value,indices=None):
        selected=[self._workers[i] for i in self._get_indices(indices)]
        for slot in selected:
            self._send(slot,operation,value)
        deadline=time.monotonic()+self.timeout
        return [self._recv(slot,deadline) for slot in selected]

    def get_attr(self,attr_name,indices=None):
        return self._query("get_attr",attr_name,indices)

    def has_attr(self,attr_name):
        return all(self._query("has_attr",attr_name))

    def set_attr(self,attr_name,value,indices=None):
        self._query("set_attr",(attr_name,value),indices)

    def env_method(self,method_name,*method_args,indices=None,**method_kwargs):
        return self._query("env_method",(method_name,method_args,method_kwargs),indices)

    def env_is_wrapped(self,wrapper_class,indices=None):
        return self._query("is_wrapped",None,indices)

    def close(self):
        if self._closed:
            return
        self._closed=True
        for slot in self._workers:
            self._stop_worker(slot,graceful=not self._pending)
        self._scratch.cleanup()


def make_vec_env(config,n_workers=10,*,seed=None,reply_timeout_s=25.0,repeat_selected_layout=False):
    return IsolatedVecEnv(config,n_workers,seed=seed,reply_timeout_s=reply_timeout_s,
                          repeat_selected_layout=repeat_selected_layout)
