"""Transactional checkpoint storage for the offline Task 13.9 runner."""

from hashlib import sha256
import json
import os
from pathlib import Path
import pickle
import random
import tempfile

import numpy as np


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def write_json(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False, mode="w", encoding="utf-8") as handle:
        print(json.dumps(data, allow_nan=False, indent=2), file=handle)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(handle.name, path)
    sync_directory(path.parent)


def append_row(path, data):
    # Single writer. Preserve a torn tail and isolate it from the next row.
    with path.open("a+b") as handle:
        if handle.seek(0, os.SEEK_END):
            handle.seek(-1, os.SEEK_END)
            if handle.read(1) != b"\n":
                handle.write(b"\n")
        handle.write((json.dumps(data, allow_nan=False) + "\n").encode())
        handle.flush()
        os.fsync(handle.fileno())


def read_rows(path):
    if not path.is_file():
        return []
    rows = []
    for line in path.read_bytes().splitlines():
        try:
            rows.append(json.loads(line))
        except (json.JSONDecodeError, UnicodeDecodeError):
            # A power loss may leave one incomplete row from an earlier attempt.
            continue
    return rows


def rng_state(torch):
    return random.getstate(), np.random.get_state(), torch.get_rng_state()


def restore_rng(torch, state):
    python, numpy, cpu = state
    random.setstate(python)
    np.random.set_state(numpy)
    torch.set_rng_state(cpu)


def checkpoints(folder):
    return [json.loads((entry / "manifest.json").read_text())
            for entry in sorted(folder.glob("checkpoint-[0-9]*"))]


def verified(folder, entry, kind):
    spec = entry[kind]
    path = folder / spec["file"]
    if sha256(path.read_bytes()).hexdigest() != spec["sha256"]:
        raise ValueError(f"Checkpoint checksum mismatch: {path}")
    return path


def save_checkpoint(model, env, raw, folder, torch, total, validation_interval, *, curriculum=None, initial_cursor=None):
    decisions = model.num_timesteps
    target = folder / f"checkpoint-{decisions:06d}"
    stage = Path(tempfile.mkdtemp(prefix=".pending-checkpoint-", dir=folder))
    model.save(stage / "ppo.zip")
    env.save(stage / "vecnormalize.pkl")
    state = {
        "decisions": decisions, "target": total, "cursor": raw.episode_cursor() if initial_cursor is None else initial_cursor,
        "rng": rng_state(torch), "normalization_returns": env.returns.copy(),
    }
    if curriculum is not None:
        state["curriculum"] = curriculum
    with (stage / "resume.pkl").open("wb") as stream:
        pickle.dump(state, stream)
    row = {"decisions": decisions, "target": decisions,
           "validation": decisions % validation_interval == 0 or decisions == total}
    if curriculum is not None:
        row["curriculum"] = curriculum
    for key, name in (("ppo", "ppo.zip"), ("vecnormalize", "vecnormalize.pkl"), ("resume", "resume.pkl")):
        with (stage / name).open("rb") as handle:
            row[key] = {"file": f"{target.name}/{name}", "sha256": sha256(handle.read()).hexdigest()}
            os.fsync(handle.fileno())
    write_json(stage / "manifest.json", row)
    # A reader only sees a completed directory after all component writes.
    stage.rename(target)
    sync_directory(folder)
    saved = checkpoints(folder)
    archive = folder / "older-checkpoints"
    for old in saved[:-3]:
        if not old["validation"]:
            archive.mkdir(exist_ok=True)
            directory = folder / Path(old["ppo"]["file"]).parent
            directory.rename(archive / directory.name)
            sync_directory(archive)
            sync_directory(folder)
    return row


def load_state(folder, entry):
    # Only load checkpoints produced by this local experiment.
    with verified(folder, entry, "resume").open("rb") as handle:
        state = pickle.load(handle)
    if state["decisions"] != entry["decisions"]:
        raise ValueError("Resume state and checkpoint disagree on timestep")
    return state
