#!/usr/bin/env python3
"""Bounded single-family PPO pipeline smoke, with separate validation replay."""

import argparse
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import time

import numpy as np

FAMILY="s1_static"
SEEDS=tuple(range(200000,200020))
PLUGIN=Path("/plugin.so")
TOTAL=150_000
INTERVAL=25_000


def append(path,data):
    with path.open("a",encoding="utf-8") as file:
        print(json.dumps(data, allow_nan=False), file=file)


def write(path,data):
    path.write_text(json.dumps(data,allow_nan=False,indent=2)+"\n",encoding="utf-8")


def layouts(split,scale,prefetch=True,*,fault_limit=.005):
    from uav_avoidance.environment import EnvironmentConfig
    return EnvironmentConfig(PLUGIN,split=split,families=(FAMILY,),prefetch=prefetch,
                             z_action_scale=scale,fault_fraction_limit=fault_limit)


def save_checkpoint(model, env, folder, decisions, target):
    tag=f"{decisions:06d}"
    model.save(folder/f"ppo-{tag}.zip")
    env.save(folder/f"vecnormalize-{tag}.pkl")
    info={"decisions":decisions,"target":target}
    for kind in ("ppo","vecnormalize"):
        suffix="zip" if kind=="ppo" else "pkl"
        name=f"{kind}-{tag}.{suffix}"
        info[kind]={"file":name,"sha256":sha256((folder/name).read_bytes()).hexdigest()}
    append(folder/"checkpoints.jsonl",info)


def _value(values,name):
    x=values.get("train/"+name)
    return float(x) if x is not None and np.isfinite(x) else None


def train(args):
    import stable_baselines3
    import torch
    from stable_baselines3 import PPO
    from stable_baselines3.common.callbacks import BaseCallback
    from stable_baselines3.common.vec_env import VecNormalize
    from uav_avoidance.environment_vec import make_vec_env

    out=args.output
    out.mkdir()
    n=args.workers
    steps=250 if n==10 else 125
    total=args.decisions
    if total%n or total%(n*steps):
        raise ValueError("The requested run must contain complete vector rollouts")
    settings={"environment":"Gazebo functional v2","family":FAMILY,"split":"train","policy":"MlpPolicy",
              "layers":[64,64],"seed":0,"total_decisions":total,"workers":n,"n_steps":steps,"batch_size":steps,
              "z_action_scale":args.scale,"prefetch":True,"torch":torch.__version__,"sb3":stable_baselines3.__version__,
              "normalization":{"observations":True,"reward":True},"evaluation_seeds":list(SEEDS),
              "checkpoints_every_decisions":INTERVAL,"tuning":False}
    write(out/"configuration.json",settings)
    torch.set_num_threads(1)
    start=time.perf_counter()
    training_vec=make_vec_env(layouts("train",args.scale),n,seed=0)
    with closing(VecNormalize(training_vec,norm_obs=True,norm_reward=True)) as wrapped:
        model=PPO("MlpPolicy",wrapped,n_steps=steps,batch_size=steps,seed=0,device="cpu",verbose=0,
                  policy_kwargs={"net_arch":{"pi":[64,64],"vf":[64,64]}})
        settings["ppo"]={name:getattr(model,name) for name in ("n_epochs","gamma","gae_lambda","ent_coef","vf_coef","max_grad_norm")}
        settings["ppo"].update({"learning_rate":model.lr_schedule(1.0),"clip_range":model.clip_range(1.0)})
        write(out/"configuration.json",settings)
        save_checkpoint(model,wrapped,out,0,0)

        class Health(BaseCallback):
            def __init__(self):
                super().__init__()
                self.next_target=INTERVAL
                self.last_end=0
                self.prev=np.zeros((n,3))
                self.episode_returns=np.zeros(n)
                self.reset_rollout()

            def reset_rollout(self):
                self.started=time.perf_counter()
                self.outcomes=Counter()
                self.reward_sum=Counter()
                self.reward_abs=Counter()
                self.returns=[]
                self.lengths=[]
                self.z_min=0
                self.goals=0
                self.samples=0
                self.saturation=0
                self.action_change=0.
                self.prefetch_faults=0
                self.max_altitude=None
                self.min_altitude=None

            def _on_rollout_start(self):
                if self.num_timesteps:
                    self.report()
                    self.checkpoint()
                self.reset_rollout()

            def _on_step(self):
                dones=self.locals["dones"]
                for k,(info,done) in enumerate(zip(self.locals["infos"],dones,strict=True)):
                    if info.get("split")!="train" or info.get("family")!=FAMILY:
                        raise RuntimeError("PPO received an out-of-scope rollout layout")
                    self.prefetch_faults+=int("prefetch_fault" in info)
                    if "reward_terms" in info:
                        pieces=info["reward_terms"]
                        self.samples+=1
                        self.reward_sum.update(pieces)
                        self.reward_abs.update({x:abs(y) for x,y in pieces.items()})
                        self.episode_returns[k]+=sum(pieces.values())
                        action=np.asarray(info["applied_action"])
                        self.action_change+=float(np.mean(np.abs(action-self.prev[k])))
                        self.saturation+=int(np.count_nonzero(np.abs(info["proposed_action"])>=.99))
                        self.prev[k]=action
                        alt=info["altitude_m"]
                        self.max_altitude=alt if self.max_altitude is None else max(self.max_altitude,alt)
                        self.min_altitude=alt if self.min_altitude is None else min(self.min_altitude,alt)
                    if done:
                        record=info.get("episode_outcome")
                        self.outcomes[record["outcome"] if record else "fault"]+=1
                        if record:
                            self.z_min+=record["terminal"]["identifier"]=="z_min"
                            self.goals+=bool(record["safe_success_strict"])
                            self.returns.append(float(self.episode_returns[k]))
                            self.lengths.append(record["decisions"])
                        self.episode_returns[k]=0.
                        self.prev[k]=0.
                return True

            def report(self):
                current=self.num_timesteps
                executed=current-self.last_end
                if not executed:
                    return
                self.last_end=current
                wall=time.perf_counter()-self.started
                values=self.model.logger.name_to_value
                row={"decisions":current,"rollout_decisions":executed,"elapsed_s":wall,"fps":executed/wall,
                     "episodes":self.outcomes.total(),"outcomes":dict(self.outcomes),"lower_boundary":self.z_min,
                     "lower_boundary_fraction":self.z_min/len(self.lengths) if self.lengths else None,
                     "strict_goals":self.goals,"mean_episode_return":float(np.mean(self.returns)) if self.returns else None,
                     "mean_episode_length":float(np.mean(self.lengths)) if self.lengths else None,
                     "mean_reward_components":{k:v/max(1,self.samples) for k,v in self.reward_sum.items()},
                     "mean_abs_reward_components":{k:v/max(1,self.samples) for k,v in self.reward_abs.items()},
                     "action_saturation_fraction":self.saturation/max(1,self.samples*3),
                     "mean_abs_applied_action_change":self.action_change/max(1,self.samples),
                     "min_altitude_m":self.min_altitude,"max_altitude_m":self.max_altitude,
                     "prefetch_faults":self.prefetch_faults,"run_faults":training_vec.fault_budget.faults,
                     "run_restarts":training_vec.restart_count}
                for label in ("entropy_loss","value_loss","approx_kl","clip_fraction","explained_variance"):
                    row[label]=_value(values,label)
                row["entropy"]=-row["entropy_loss"] if row["entropy_loss"] is not None else None
                append(out/"rollouts.jsonl",row)
                print(f"z={args.scale} decisions={current} fps={row['fps']:.1f} episodes={row['episodes']}",flush=True)

            def checkpoint(self):
                if self.num_timesteps>=self.next_target:
                    save_checkpoint(model,wrapped,out,self.num_timesteps,self.next_target)
                    self.next_target+=INTERVAL

            def _on_training_end(self):
                self.report()
                self.checkpoint()
                if self.num_timesteps < self.next_target-INTERVAL or not (out/f"ppo-{self.num_timesteps:06d}.zip").exists():
                    save_checkpoint(model,wrapped,out,self.num_timesteps,self.num_timesteps)

        callback=Health()
        try:
            model.learn(total_timesteps=total,callback=callback,progress_bar=False)
        finally:
            write(out/"training-summary.json",{"actual_decisions":model.num_timesteps,"wall_s":time.perf_counter()-start,
                                                "faults":training_vec.fault_budget.faults,"restarts":training_vec.restart_count})
        if model.num_timesteps!=total:
            raise RuntimeError(f"Training ended at {model.num_timesteps} decisions")


def evaluate_group(folder, entry, workers, *, reference=False, scale=1.0):
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import VecNormalize
    from uav_avoidance.environment_vec import make_vec_env

    raw=make_vec_env(layouts("validation",scale,fault_limit=1.0),workers,seed=99)
    env=raw
    model=None
    if not reference:
        for kind in ("ppo","vecnormalize"):
            filed=folder/entry[kind]["file"]
            if sha256(filed.read_bytes()).hexdigest()!=entry[kind]["sha256"]:
                raw.close()
                raise ValueError(f"Checkpoint checksum mismatch: {filed.name}")
        env=VecNormalize.load(folder/entry["vecnormalize"]["file"],raw)
        env.training=False
        env.norm_reward=False
        model=PPO.load(folder/entry["ppo"]["file"],env=env,device="cpu")
    started=time.perf_counter()
    trials=[]
    with closing(env):
        for begin in range(0,len(SEEDS),workers):
            selected=list(SEEDS[begin:begin+workers])
            options=[{"layout_seed":s,"family":FAMILY} for s in selected]
            raw.set_options(options+[options[-1]]*(workers-len(options)))
            obs=env.reset()
            for slot,seed in enumerate(selected):
                info=raw.reset_infos[slot]
                if (info["split"],info["family"],info["layout_seed"])!=("validation",FAMILY,seed):
                    raise RuntimeError(f"Validation seed mismatch for seed {seed}")
            if reference:
                cmd=np.zeros((workers,3),dtype=np.float32)
                cmd[:,:2]=obs[:,:2]/np.linalg.norm(obs[:,:2],axis=1)[:,None]
            done_seen=set()
            rewards=np.zeros(workers)
            action_sum=np.zeros(workers)
            actions=np.zeros(workers)
            for step in range(300):
                act=cmd if reference else model.predict(obs,deterministic=True)[0]
                obs,rew,dones,info=env.step(act)
                rewards+=rew
                for i in range(len(selected)):
                    if i in done_seen:
                        continue
                    action_sum[i]+=float(np.mean(np.abs(act[i])))
                    actions[i]+=1
                    if dones[i]:
                        value=info[i].get("episode_outcome")
                        trials.append({"seed":selected[i],"outcome":value["outcome"] if value else "fault",
                                       "strict_success":bool(value and value["safe_success_strict"]),
                                       "lower_boundary":bool(value and value["terminal"]["identifier"]=="z_min"),
                                       "return":float(rewards[i]),"mean_abs_proposed_action":float(action_sum[i]/actions[i]),
                                       "path_length_m":value["path_length_m"] if value else None,
                                       "decisions":value["decisions"] if value else None,
                                       "fault_reason":info[i].get("fault_reason")})
                        done_seen.add(i)
                if len(done_seen)==len(selected):
                    break
            if len(done_seen)!=len(selected):
                raise RuntimeError(f"Some validation cases did not end for group {selected}")
    counts=Counter(t["outcome"] for t in trials)
    valid=len(trials)-counts["fault"]
    return {"decisions":entry["decisions"] if entry else None,"target":entry["target"] if entry else None,
            "mode":"straight" if reference else "ppo","z_action_scale":scale,"wall_s":time.perf_counter()-started,
            "episodes":len(trials),"valid":valid,"counts":dict(counts),"faults":counts["fault"],
            "strict_success":sum(t["strict_success"] for t in trials),
            "lower_boundary":sum(t["lower_boundary"] for t in trials),
            "mean_return":float(np.mean([t["return"] for t in trials if t["outcome"]!="fault"])) if valid else None,
            "mean_abs_proposed_action":float(np.mean([t["mean_abs_proposed_action"] for t in trials])),
            "mean_path_length_m":float(np.mean([t["path_length_m"] for t in trials if t["outcome"]!="fault"])) if valid else None,
            "trials":sorted(trials,key=lambda r:r["seed"])}


def evaluate(args):
    out=args.output
    entries=[json.loads(line) for line in (out/"checkpoints.jsonl").read_text().splitlines()]
    log=out/"validation.jsonl"
    modes=set()
    if log.exists():
        modes={(r["mode"],r["decisions"]) for r in map(json.loads,log.read_text().splitlines())}
    for entry in entries:
        if ("ppo",entry["decisions"]) in modes:
            continue
        data=evaluate_group(out,entry,args.workers,scale=args.scale)
        append(log,data)
        rates={k:v for k,v in data.items() if k!="trials"}
        print(rates,flush=True)
    if ("straight",None) not in modes:
        data=evaluate_group(out,None,args.workers,reference=True,scale=args.scale)
        append(log,data)
        print({k:v for k,v in data.items() if k!="trials"},flush=True)


def chart(args):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig,axes=plt.subplots(2,2,figsize=(9,6),layout="constrained")
    for folder,label in zip(args.runs,("A  z = 1.0","B  z = 0.25"),strict=True):
        roll=[json.loads(line) for line in (folder/"rollouts.jsonl").read_text().splitlines()]
        val=[d for d in map(json.loads,(folder/"validation.jsonl").read_text().splitlines()) if d["mode"]=="ppo"]
        steps=[r["decisions"] for r in roll]
        axes[0,0].plot(steps,[r["mean_episode_return"] for r in roll],label=label,alpha=.8)
        axes[0,1].plot(steps,[r["lower_boundary_fraction"] for r in roll],label=label,alpha=.8)
        axes[1,0].plot([r["decisions"] for r in val],[r["strict_success"]/r["valid"] for r in val],marker="o",label=label)
        axes[1,1].plot([r["decisions"] for r in val],[r["lower_boundary"]/r["valid"] for r in val],marker="o",label=label)
    for ax,title in zip(axes.ravel(),("Training return","Training lower-boundary fraction",
                                     "Validation strict success","Validation lower-boundary fraction"),strict=True):
        ax.set_title(title)
        ax.set_xlabel("Training decisions")
        ax.grid(alpha=.2)
        ax.legend()
    fig.suptitle("Task 13.9 pipeline smoke · fixed validation seed set")
    fig.savefig(args.output,dpi=160)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=("train","evaluate","chart"))
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--workers",type=int,default=10,choices=(4,6,8,10))
    parser.add_argument("--scale",type=float,default=1.,choices=(1.,.25))
    parser.add_argument("--decisions",type=int,default=TOTAL)
    parser.add_argument("--runs",type=Path,nargs=2)
    args=parser.parse_args()
    {"train":train,"evaluate":evaluate,"chart":chart}[args.phase](args)


if __name__=="__main__":
    main()
