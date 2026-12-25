"""Audit completed environment v3 probe artifacts without opening a simulator."""

import argparse
from collections import Counter
from datetime import datetime
from hashlib import sha256
import itertools
import json
from pathlib import Path
import pickle
from statistics import median
from zipfile import ZipFile

import numpy as np
from stable_baselines3 import PPO
import torch


JOBS = tuple(itertools.product(("S2", "S5"), (0, 1)))


def read(path):
    return json.loads(path.read_text())


def records(path):
    return [json.loads(line) for line in path.read_text().splitlines()] if path.is_file() else []


def verify_checkpoint(folder, directory, metadata):
    manifest = read(directory / "manifest.json")
    step = manifest["decisions"]
    assert directory.name == f"checkpoint-{step:06d}"
    assert manifest["target"] == step and manifest["curriculum"] == metadata
    files = {}
    for key in ("ppo", "vecnormalize", "resume"):
        item = manifest[key]
        filename = directory / Path(item["file"]).name
        assert sha256(filename.read_bytes()).hexdigest() == item["sha256"]
        files[key] = filename
    with ZipFile(files["ppo"]) as archive:
        assert archive.testzip() is None and {"policy.pth", "policy.optimizer.pth"} <= set(archive.namelist())
    model = PPO.load(files["ppo"], device="cpu")
    assert model.num_timesteps == step and model.observation_space.shape == (42,)
    parameters = tuple(model.policy.parameters())
    assert parameters and all(torch.isfinite(parameter).all() for parameter in parameters)
    assert bool(model.policy.optimizer.state) == bool(step or metadata.get("source_sha256"))
    for state in model.policy.optimizer.state.values():
        assert all(torch.isfinite(value).all() for value in state.values() if isinstance(value, torch.Tensor))
    with files["vecnormalize"].open("rb") as handle:
        norm = pickle.load(handle)
    assert norm.norm_obs and norm.norm_reward and norm.training
    assert np.shape(norm.obs_rms.mean) == (42,) and np.shape(norm.obs_rms.var) == (42,)
    for stats in (norm.obs_rms, norm.ret_rms):
        assert np.isfinite(stats.count) and stats.count > 0
        assert np.isfinite(stats.mean).all() and np.isfinite(stats.var).all() and np.all(stats.var >= 0)
    with files["resume"].open("rb") as handle:
        state = pickle.load(handle)
    assert (state["decisions"], state["target"], state["curriculum"]) == (step, metadata["stage_budget"], metadata)
    assert len(state["rng"]) == 3 and np.shape(state["normalization_returns"]) == (8,)
    assert np.isfinite(state["normalization_returns"]).all()
    assert len(state["cursor"]["episode_indices"]) == 8
    assert len(state["cursor"]["base_seeds"]) == 8
    assert all(l["split"] == "train" and l["family"] in metadata["families"] and l["environment_version"] == "v3"
               for l in state["cursor"]["layouts"] if l)
    return {"decisions": step, "relative_directory": str(directory.relative_to(folder)),
            "hashes": {kind: manifest[kind]["sha256"] for kind in files},
            "observation_count": float(norm.obs_rms.count), "reward_count": float(norm.ret_rms.count),
            "observation_variance_range": [float(np.min(norm.obs_rms.var)),float(np.max(norm.obs_rms.var))],
            "reward_variance": float(norm.ret_rms.var), "optimizer_states": len(model.policy.optimizer.state)}


def identity(trial):
    terminal = trial["diagnostics"]["terminal"]
    other = sorted({b.split("::", 1)[0] if a.startswith("x3::") else a.split("::", 1)[0]
                    for a, b in terminal["pairs"] if a.startswith("x3::") != b.startswith("x3::")})
    return "+".join(other) if other else terminal["identifier"]


def timeout_details(trials):
    fields = ("minimum_goal_distance_m", "goal_distance_m", "near_goal_s", "inside_goal_s", "altitude_m")
    rows = [{"layout_seed": trial["seed"], "path_length_m": trial["path_length_m"],
             **{field: trial["diagnostics"][field] for field in fields}}
            for trial in trials if trial["outcome"] == "timeout"]

    def bounds(field):
        values = [row[field] for row in rows]
        return [min(values), median(values), max(values)] if values else None

    return {"episodes": len(rows), "entered_near_band": sum(row["near_goal_s"] > 0 for row in rows),
            "ended_within_near_band": sum(row["goal_distance_m"] <= .60 for row in rows),
            "range_median": {field: bounds(field) for field in (*fields, "path_length_m")}, "rows":rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    torch.set_num_threads(1)
    root = args.root
    plan = read(root / "plan.json")
    layouts = list(range(200000, 200050))
    assert plan["validation_seeds"] == layouts and plan["observation_version"] == "v2"
    assert plan["environment_version"] == "v3" and plan["training_mix"] == "100% current family"
    assert read(root / "phase.json") == {"phase": "finished"}
    scheduler = read(root / "summary.json")
    assert scheduler["status"] == {"complete": 4}
    summary = []
    for family, seed in JOBS:
        folder = root / family / f"seed-{seed}"
        metadata = read(folder / "complete.json")
        cfg = read(folder / "configuration.json")
        train = read(folder / "training-summary.json")
        assert train["complete"] and train["actual_decisions"] == 100_000
        assert not (folder / "failed_twice.json").exists()
        assert metadata["stage"] == family and metadata["training_seed"] == seed
        assert metadata["environment_version"] == "v3" and metadata["observation_version"] == "v2"
        expected_family = {"S2": "s2_narrow_passage", "S5": "s5_multiple_threat"}[family]
        assert metadata["families"] == [expected_family] and metadata["weights"] == [1.0]
        assert metadata["initialization"] == "fresh" and metadata["stage_budget"] == 100_000
        assert cfg["environment_version"] == "v3" and cfg["observation_version"] == "v2"
        assert (cfg["n_steps"], cfg["batch_size"], cfg["workers"], cfg["z_action_scale"]) == (125,125,8,.25)
        assert cfg["curriculum"] == metadata and cfg["ppo"] == metadata["algorithm"]
        assert cfg["split"] == "train" and cfg["checkpoints_every_decisions"] == 5000
        directories = list(folder.glob("checkpoint-*")) + list((folder / "older-checkpoints").glob("checkpoint-*"))
        entries = sorted((verify_checkpoint(folder, directory, metadata) for directory in directories),
                         key=lambda row: row["decisions"])
        assert [row["decisions"] for row in entries] == list(range(0,100_001,5000))
        entry_by_step={row["decisions"]:row for row in entries}
        curve = []
        for row in records(folder / "validation.jsonl"):
            step = row["decisions"]
            assert row["complete_evaluation"] and row["valid"] == 50 and row["faults"] == 0
            assert row["subset"] == "TUNING" and row["environment_version"] == "v3"
            assert row["model_sha256"] == entry_by_step[step]["hashes"]["ppo"]
            trials=row["trials"]
            assert [trial["seed"] for trial in trials] == layouts
            assert dict(Counter(trial["outcome"] for trial in trials)) == row["counts"]
            assert sum(trial["strict_success"] for trial in trials) == row["strict_success"]
            assert sum(trial["lower_boundary"] for trial in trials) == row["lower_boundary"]
            historical_success, historical_violations = {
                ("S2",0):(11,39),("S2",1):(33,17),("S5",0):(3,45),("S5",1):(0,49)}[family,seed]
            total_violations = sum(row["counts"].get(kind,0) for kind in
                                   ("physical_collision","restricted_zone","flight_boundary"))
            assert total_violations == row["total_violations"]
            if step == 100_000:
                expected={"absolute_success_floor":row["strict_success"]>=25,
                          "historical_success_floor":row["strict_success"]>=historical_success,
                          "violation_ceiling":total_violations<=historical_violations}
                assert expected == row["gate_components"] and all(expected.values()) == row["gate_pass"]
            point={k:v for k,v in row.items() if k != "trials"}
            point["terminal_ids"] = dict(Counter(identity(trial) for trial in trials))
            point["timeout_diagnostics"] = timeout_details(trials)
            curve.append(point)
        assert [row["decisions"] for row in curve] == [0,50_000,100_000]
        digest=entries[-1]["hashes"]
        faults=records(folder / "worker-faults.jsonl")
        rollouts=records(folder / "rollouts.jsonl")
        assert sum(row["rollout_decisions"] for row in rollouts)==100_000
        summary.append({"family":family,"seed":seed,"complete":True,"final_hashes":digest,
                        "checkpoints":entries,"curve":curve,"training":train,
                        "rollout_elapsed_s":sum(row["elapsed_s"] for row in rollouts),
                        "fault_journal_stages":dict(Counter(row["stage"] for row in faults)),
                        "fault_reasons":dict(Counter(row["reason"] for row in faults)),
                        "attempt_start_decisions":[row["start_decisions"] for row in records(folder / "attempts.jsonl")]})
        print(f"PASS {family} seed {seed}: {len(entries)} checkpoints, model {digest['ppo']}",flush=True)
    events=(root/"events.log").read_text().splitlines()
    assert len(events)==8 and all(event.split()[1] in ("replica","done") for event in events)
    since=datetime.fromisoformat(events[0].split()[0])
    until=datetime.fromisoformat(events[-1].split()[0])
    audit={"replicas":summary,"checkpoint_count":sum(len(row["checkpoints"]) for row in summary),
           "scheduled_elapsed_s":(until-since).total_seconds(),"launch":read(root/"launch.json"),
           "effort":scheduler["effort"],"events":events}
    args.output.write_text(json.dumps(audit,indent=2,allow_nan=False)+"\n")
    print("PASS: all 84 checkpoints, 252 hashes and 600 logged TUNING observations")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
