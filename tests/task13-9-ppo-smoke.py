#!/usr/bin/env python3
"""Bounded single-family PPO pipeline smoke, with separate validation replay."""

import argparse
from collections import Counter
from contextlib import closing
from uuid import uuid4
import json
from pathlib import Path
import time

import numpy as np

from task13_9_checkpoint import (
    append_row as append, checkpoints, load_state, read_rows, restore_rng,
    rng_state, save_checkpoint, verified, write_json as write,
)

FAMILY="s1_static"
SEEDS=tuple(range(200000,200020))
PLUGIN=Path("/plugin.so")
TOTAL=150_000
INTERVAL=25_000


def layouts(split,scale,prefetch=True,*,fault_limit=.005,options=None):
    from uav_avoidance.environment import EnvironmentConfig
    settings = {"families": (FAMILY,)} | (options or {})
    return EnvironmentConfig(PLUGIN,split=split,prefetch=prefetch,
                             z_action_scale=scale,fault_fraction_limit=fault_limit,**settings)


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
    out.mkdir(exist_ok=True)
    n=args.workers
    steps=250 if n==10 else 125
    total=args.decisions
    interval = args.checkpoint_every
    if min(total, interval) <= 0 or total % (n * steps) or interval % (n * steps):
        raise ValueError("The run and checkpoint period must contain complete vector rollouts")
    curriculum = getattr(args, "curriculum", None)
    segment_end = getattr(args, "segment_end", total)
    if not 0 <= segment_end <= total or segment_end % interval:
        raise ValueError("Training segment must end at a checkpoint boundary")
    tuning = getattr(args, "tuning", None)
    seed = tuning["seed"] if tuning else 0
    environment_options = dict(args.environment_options) if tuning or curriculum else {}
    if tuning or curriculum:
        environment_options["fault_log"] = out / "worker-faults.jsonl"
    families = environment_options.get("families", (FAMILY,))
    algorithm_options = getattr(args, "algorithm_options", {}) if tuning or curriculum else {}
    if curriculum:
        seed = curriculum["training_seed"]
    settings={"environment":"Gazebo functional v2","family":FAMILY,"split":"train","policy":"MlpPolicy",
              "layers":[64,64],"seed":seed,"total_decisions":total,"workers":n,"n_steps":steps,"batch_size":steps,
              "z_action_scale":args.scale,"prefetch":True,"torch":torch.__version__,"sb3":stable_baselines3.__version__,
              "normalization":{"observations":True,"reward":True},"evaluation_seeds":list(SEEDS),
              "checkpoints_every_decisions":interval,"validation_every_decisions":INTERVAL,
              "live_validation_workers":args.validation_workers,"tuning":False}
    if tuning:
        settings.update(tuning=tuning, evaluation_seeds=list(args.evaluation_seeds),
                        evaluation_checkpoints=[100000, 150000])
    if curriculum:
        settings.update(curriculum=curriculum, evaluation_seeds=list(args.evaluation_seeds),
                        evaluation_checkpoints=[step for step in (50000, 100000) if step <= total])
    if curriculum and curriculum.get("initialization") == "fresh":
        settings.update(family=families[0], observation_version=environment_options["observation_version"])
        if "environment_version" in environment_options:
            settings["environment_version"] = environment_options["environment_version"]
    if curriculum and "evaluation_checkpoints" in curriculum:
        settings.update(family=families[-1], observation_version=environment_options["observation_version"],
                        environment_version=environment_options["environment_version"],
                        evaluation_checkpoints=curriculum["evaluation_checkpoints"])
    config = out / "configuration.json"
    existing = json.loads(config.read_text()) if config.exists() else None
    if existing is not None and any(existing.get(k) != v for k, v in settings.items()):
        raise ValueError("Resume configuration differs from the saved experiment")
    saved = checkpoints(out)
    entry = saved[-1] if saved else None
    state = load_state(out, entry) if entry else None
    if state and (state["target"] != total or state.get("curriculum") != curriculum):
        raise ValueError("Resume target or curriculum differs from the checkpoint")
    if entry and entry["decisions"] > segment_end:
        raise ValueError("Latest checkpoint is beyond the requested segment")
    input_folder, input_entry = out, entry
    initial_checkpoint = getattr(args, "initial_checkpoint", None) if curriculum and entry is None else None
    if initial_checkpoint is not None:
        input_folder, input_entry = initial_checkpoint
        state = load_state(input_folder, input_entry)
    torch.set_num_threads(1)
    start = time.perf_counter()
    training_vec = make_vec_env(layouts("train", args.scale, options=environment_options), n, seed=seed)
    attempt = uuid4().hex
    if input_entry:
        try:
            wrapped = VecNormalize.load(verified(input_folder, input_entry, "vecnormalize"), training_vec)
        except BaseException:
            training_vec.close()
            raise
    else:
        wrapped = VecNormalize(training_vec, norm_obs=True, norm_reward=True)
    with closing(wrapped):
        if input_entry:
            model = PPO.load(verified(input_folder, input_entry, "ppo"), env=wrapped, device="cpu")
            if model.num_timesteps != state["decisions"]:
                raise ValueError("PPO model and resume state disagree on timestep")
            if model.num_timesteps or (curriculum and any(state["cursor"]["layouts"])):
                training_vec.resume_episode_cursor(state["cursor"])
            if initial_checkpoint is not None:
                model.num_timesteps = 0
                # Persist the already-adopted cursor and RNG before the new stage takes its first action.
                restore_rng(torch, state["rng"])
        else:
            model = PPO("MlpPolicy", wrapped, n_steps=steps, batch_size=steps, seed=seed, device="cpu", verbose=0,
                        policy_kwargs={"net_arch":{"pi":[64,64],"vf":[64,64]}}, **algorithm_options)
        settings["ppo"] = {name: getattr(model, name) for name in
                           ("n_epochs", "gamma", "gae_lambda", "ent_coef", "vf_coef", "max_grad_norm")}
        settings["ppo"].update({"learning_rate":model.lr_schedule(1.0),"clip_range":model.clip_range(1.0)})
        write(config, settings)
        if entry is None:
            entry = save_checkpoint(model, wrapped, training_vec, out, torch, total, INTERVAL,
                                    curriculum=curriculum, initial_cursor=state["cursor"] if initial_checkpoint is not None else None)
        start_step = model.num_timesteps
        append(out / "attempts.jsonl", {"attempt": attempt, "start_decisions": start_step,
                                        "restarted_episodes": n if start_step else 0})
        if start_step == segment_end:
            write(out / "training-summary.json", {"actual_decisions": start_step, "complete": start_step == total,
                   "last_attempt": attempt, "last_attempt_wall_s": time.perf_counter() - start,
                   "faults": training_vec.fault_budget.faults, "restarts": training_vec.restart_count})
            return

        def validate_snapshot(snapshot):
            if not args.validation_workers or not snapshot["validation"]:
                return
            # Validation loads a policy and can reseed the parent process.
            random_state = rng_state(torch)
            try:
                replay_snapshot(out, snapshot, args.validation_workers, args.scale)
            finally:
                restore_rng(torch, random_state)

        # This also covers a crash after a checkpoint was saved but before its validation.
        for snapshot in checkpoints(out):
            validate_snapshot(snapshot)

        class Health(BaseCallback):
            def __init__(self):
                super().__init__()
                self.last_end=start_step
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
                self.episode_faults=0
                self.family_decisions = Counter()
                self.prefetch_faults=0
                self.max_altitude=None
                self.min_altitude=None

            def _on_training_start(self):
                if state is not None:
                    restore_rng(torch, state["rng"])

            def _on_rollout_start(self):
                if self.num_timesteps > self.last_end:
                    self.report()
                    self.checkpoint()
                self.reset_rollout()

            def _on_step(self):
                dones=self.locals["dones"]
                for k,(info,done) in enumerate(zip(self.locals["infos"],dones,strict=True)):
                    if info.get("split")!="train" or info.get("family") not in families:
                        raise RuntimeError("PPO received an out-of-scope rollout layout")
                    self.prefetch_faults+=int("prefetch_fault" in info)
                    self.family_decisions[info["family"]] += 1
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
                        if record:
                            self.outcomes[record["outcome"]]+=1
                            self.z_min+=record["terminal"]["identifier"]=="z_min"
                            self.goals+=bool(record["safe_success_strict"])
                            self.returns.append(float(self.episode_returns[k]))
                            self.lengths.append(record["decisions"])
                        else:
                            self.episode_faults+=1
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
                row={"attempt":attempt,"decisions":current,"rollout_decisions":executed,"elapsed_s":wall,"fps":executed/wall,
                     "episodes":self.outcomes.total(),"outcomes":dict(self.outcomes),"episode_faults":self.episode_faults,
                     "lower_boundary":self.z_min,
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
                if curriculum:
                    row["family_decisions"] = dict(self.family_decisions)
                for label in ("entropy_loss","value_loss","approx_kl","clip_fraction","explained_variance"):
                    row[label]=_value(values,label)
                row["entropy"]=-row["entropy_loss"] if row["entropy_loss"] is not None else None
                append(out/"rollouts.jsonl",row)
                print(f"z={args.scale} decisions={current} fps={row['fps']:.1f} episodes={row['episodes']}",flush=True)

            def checkpoint(self):
                current = self.num_timesteps
                if current == segment_end or current % interval == 0 or current % INTERVAL == 0:
                    snapshot = save_checkpoint(model, wrapped, training_vec, out, torch, total, INTERVAL,
                                    curriculum=curriculum)
                    validate_snapshot(snapshot)

            def _on_training_end(self):
                self.report()
                if self.num_timesteps > start_step:
                    self.checkpoint()

        callback = Health()
        complete = False
        try:
            model.learn(total_timesteps=segment_end - start_step, reset_num_timesteps=not bool(start_step),
                        callback=callback, progress_bar=False)
            if model.num_timesteps != segment_end:
                raise RuntimeError(f"Training ended at {model.num_timesteps} decisions")
            complete = segment_end == total
        finally:
            write(out / "training-summary.json",
                  {"actual_decisions": model.num_timesteps, "complete": complete,
                   "last_attempt": attempt, "last_attempt_wall_s": time.perf_counter() - start,
                   "faults": training_vec.fault_budget.faults, "restarts": training_vec.restart_count})



def evaluate_group(folder, entry, workers, *, reference=False, scale=1.0, seeds=SEEDS,
                   diagnostics_band=None, environment_options=None, trace_sink=None, family=FAMILY, fault_limit=1.0):
    from stable_baselines3 import PPO
    from stable_baselines3.common.vec_env import VecNormalize
    from uav_avoidance.environment_vec import make_vec_env

    traced = diagnostics_band is not None
    options = {"families": (family,)} | (environment_options or {})
    if traced:
        options["goal_diagnostics_band"] = diagnostics_band
    raw = make_vec_env(layouts("validation",scale,fault_limit=fault_limit,options=options),workers,
                       seed=99,repeat_selected_layout=traced)
    env=raw
    model=None
    if not reference:
        try:
            env = VecNormalize.load(verified(folder, entry, "vecnormalize"), raw)
            env.training = False
            env.norm_reward = False
            model = PPO.load(verified(folder, entry, "ppo"), env=env, device="cpu")
        except BaseException:
            raw.close()
            raise
    started=time.perf_counter()
    trials=[]
    with closing(env):
        for begin in range(0,len(seeds),workers):
            selected=list(seeds[begin:begin+workers])
            options=[{"layout_seed":s,"family":family} for s in selected]
            raw.set_options(options+[options[-1]]*(workers-len(options)))
            obs=env.reset()
            for slot,seed in enumerate(selected):
                info=raw.reset_infos[slot]
                if (info["split"],info["family"],info["layout_seed"])!=("validation",family,seed):
                    raise RuntimeError(f"Validation seed mismatch for seed {seed}")
            if traced:
                from task13_10_diagnostics import EpisodeTrace
                traces = [EpisodeTrace(seed, raw.reset_infos[i]["goal_diagnostics"])
                          for i, seed in enumerate(selected)]
            if reference:
                cmd=np.zeros((workers,3),dtype=np.float32)
                cmd[:,:2]=obs[:,:2]/np.linalg.norm(obs[:,:2],axis=1)[:,None]
            done_seen=set()
            rewards=np.zeros(workers)
            action_sum=np.zeros(workers)
            actions=np.zeros(workers)
            for step in range(300):
                step_clock = time.perf_counter()
                act=cmd if reference else model.predict(obs,deterministic=True)[0]
                obs,rew,dones,info=env.step(act)
                latency_s = time.perf_counter() - step_clock
                rewards+=rew
                for i in range(len(selected)):
                    if i in done_seen:
                        continue
                    action_sum[i]+=float(np.mean(np.abs(act[i])))
                    actions[i]+=1
                    if traced:
                        traces[i].observe(info[i], latency_s)
                    if dones[i]:
                        value=info[i].get("episode_outcome")
                        trials.append({"seed":selected[i],"outcome":value["outcome"] if value else "fault",
                                       "strict_success":bool(value and value["safe_success_strict"]),
                                       "lower_boundary":bool(value and value["terminal"]["identifier"]=="z_min"),
                                       "return":float(rewards[i]),"mean_abs_proposed_action":float(action_sum[i]/actions[i]),
                                       "path_length_m":value["path_length_m"] if value else None,
                                       "decisions":value["decisions"] if value else None,
                                       "fault_reason":info[i].get("fault_reason")})
                        if traced:
                            traces[i].finish(trials[-1], value, trace_sink)
                        done_seen.add(i)
                if len(done_seen)==len(selected):
                    break
            if len(done_seen)!=len(selected):
                raise RuntimeError(f"Some validation cases did not end for group {selected}")
    counts=Counter(t["outcome"] for t in trials)
    fault_count = counts.pop("fault", 0)
    valid=len(trials)-fault_count
    return {"decisions":entry["decisions"] if entry else None,"target":entry["target"] if entry else None,
            "mode":"straight" if reference else "ppo","z_action_scale":scale,"wall_s":time.perf_counter()-started,
            "episodes":len(trials),"valid":valid,"counts":dict(counts),"faults":fault_count,
            "infrastructure_faults":raw.fault_budget.faults,
            "strict_success":sum(t["strict_success"] for t in trials),
            "lower_boundary":sum(t["lower_boundary"] for t in trials),
            "mean_return":float(np.mean([t["return"] for t in trials if t["outcome"]!="fault"])) if valid else None,
            "mean_abs_proposed_action":float(np.mean([t["mean_abs_proposed_action"] for t in trials])),
            "mean_path_length_m":float(np.mean([t["path_length_m"] for t in trials if t["outcome"]!="fault"])) if valid else None,
            "trials":sorted(trials,key=lambda r:r["seed"])}


def replay_snapshot(out, entry, workers, scale):
    log = out / "validation.jsonl"
    mode = "ppo" if entry else "straight"
    step = entry["decisions"] if entry else None
    if any((row["mode"], row["decisions"]) == (mode, step) for row in read_rows(log)):
        return
    print(f"Validation {mode} at checkpoint {step}, scale {scale}", flush=True)
    data = evaluate_group(out, entry, workers, reference=entry is None, scale=scale)
    append(log, data)
    print({key: value for key, value in data.items() if key != "trials"}, flush=True)


def evaluate(args):
    out = args.output
    entries = checkpoints(out)
    if entries:
        entries = [entry for entry in entries if entry["validation"]]
    else:
        entries = read_rows(out / "checkpoints.jsonl")  # Initial Task 13.9 format.
    if not entries:
        raise ValueError("No completed checkpoints to evaluate")
    for entry in entries:
        replay_snapshot(out, entry, args.workers, args.scale)
    replay_snapshot(out, None, args.workers, args.scale)


def chart(args):
    from task13_9_report import export_tables

    export_tables(args.output, args.runs)
    try:
        import matplotlib
    except ModuleNotFoundError as error:
        if error.name != "matplotlib":
            raise
        print("PNG unavailable: matplotlib is missing. Wrote learning-curve CSV and text tables.")
        return
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig,axes=plt.subplots(2,2,figsize=(9,6),layout="constrained")
    for folder,label in zip(args.runs,("A  z = 1.0","B  z = 0.25"),strict=True):
        by_step = {row["decisions"]: row for row in read_rows(folder / "rollouts.jsonl")}
        roll = [by_step[step] for step in sorted(by_step)]
        val = sorted((row for row in read_rows(folder / "validation.jsonl") if row["mode"] == "ppo"),
                     key=lambda row: row["decisions"])
        steps=[r["decisions"] for r in roll]
        axes[0,0].plot(steps,[r["mean_episode_return"] for r in roll],label=label,alpha=.8)
        axes[0,1].plot(steps,[r["lower_boundary_fraction"] for r in roll],label=label,alpha=.8)
        axes[1,0].plot([r["decisions"] for r in val],[r["strict_success"]/max(1,r["valid"]) for r in val],marker="o",label=label)
        axes[1,1].plot([r["decisions"] for r in val],[r["lower_boundary"]/max(1,r["valid"]) for r in val],marker="o",label=label)
    for ax,title in zip(axes.ravel(),("Training return","Training lower-boundary fraction",
                                     "Validation strict success","Validation lower-boundary fraction"),strict=True):
        ax.set_title(title)
        ax.set_xlabel("Training decisions")
        ax.grid(alpha=.2)
        ax.legend()
    fig.suptitle("Task 13.9 pipeline smoke · fixed validation seed set")
    temporary = args.output.with_name(f".{args.output.name}.{uuid4().hex}.tmp")
    fig.savefig(temporary, dpi=160, format="png")
    temporary.replace(args.output)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("phase",choices=("train","evaluate","chart"))
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--workers",type=int,default=10,choices=(4,6,8,10))
    parser.add_argument("--scale",type=float,default=1.,choices=(1.,.25))
    parser.add_argument("--decisions",type=int,default=TOTAL)
    parser.add_argument("--checkpoint-every", type=int, default=5000)
    parser.add_argument("--validation-workers", type=int, default=0, choices=(0, 1, 2))
    parser.add_argument("--runs",type=Path,nargs=2)
    args=parser.parse_args()
    {"train":train,"evaluate":evaluate,"chart":chart}[args.phase](args)


if __name__=="__main__":
    main()
