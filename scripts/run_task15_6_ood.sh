#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
name=uav-task15-6-ood
out="$root/results/task15-6-ood"
mode=${1:-}
[[ $# -le 1 ]]
case "$mode" in
    --stop)
        if [[ $(docker inspect --format '{{.State.Running}}' "$name" 2>/dev/null || :) == true ]]; then
            docker stop --timeout 140 "$name"
        fi
        exit
        ;;
    ""|--verify) ;;
    *) printf 'Usage: %s [--verify|--stop]\n' "$0" >&2; exit 2 ;;
esac

mkdir -p "$out"
exec 9>"$out/launch.lock"
flock -n 9 || { printf 'An OOD launch is already in progress.\n' >&2; exit 1; }
if [[ -f "$out/summary.json" ]]; then
    printf 'Schedule ended. See %s/summary.json\n' "$out"
    exit
fi
record="$out/launch.json"
catalog=scenarios/ood_catalog_v1.json
if [[ ! -f "$record" ]]; then
    if docker inspect "$name" >/dev/null 2>&1; then
        printf 'An existing container has no matching OOD launch record.\n' >&2
        exit 1
    fi
    [[ -z $(git status --porcelain) ]] || { printf 'Commit the catalog and runner before archiving.\n' >&2; exit 1; }
    revision=$(git rev-parse HEAD)
    catalog_commit=$(git log -1 --format=%H -- "$catalog")
    [[ -n "$catalog_commit" ]]
    git diff --quiet "$catalog_commit" "$revision" -- "$catalog"
    state="$HOME/.local/state/uav-avoidance/task15-6"
    mkdir -p "$state"
    snapshot=$(mktemp -d "$state/$revision.XXXXXXXX")
    git archive "$revision" src tests scenarios assets configs scripts docs/task15-6-ood-protocol.md |
        tar -x -C "$snapshot"
    python3 - "$snapshot" "$revision" "$catalog_commit" "$out" <<'PY'
from datetime import datetime, timedelta, timezone
from hashlib import file_digest
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

snapshot, revision, catalog_commit, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4])
frozen = Path("results/task13-22-full-chain")
prior = json.loads((frozen / "launch.json").read_text())
runtime = Path(prior["snapshot"]) / "runtime"

def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()

if digest(runtime / "libfunctional-ledger.so") != prior["ledger_sha256"]:
    raise ValueError("Frozen runtime ledger checksum differs")
subprocess.run(["docker", "image", "inspect", prior["image"]], check=True, stdout=subprocess.DEVNULL)
subprocess.run(["cp", "-a", "--reflink=auto", runtime, snapshot], check=True)
models = {}
for seed in range(5):
    relative = Path("S5") / f"seed-{seed}" / "checkpoint-150000"
    source = frozen / relative
    manifest = json.loads((source / "manifest.json").read_text())
    curriculum = manifest["curriculum"]
    if (manifest["decisions"], curriculum["stage"], curriculum["training_seed"],
            curriculum["environment_version"], curriculum["observation_version"]) != (150000, "S5", seed, "v3", "v2"):
        raise ValueError(f"Wrong frozen checkpoint: {source}")
    target = snapshot / "models-frozen" / relative
    target.mkdir(parents=True)
    shutil.copy2(source / "manifest.json", target)
    models[str(seed)] = {"manifest": digest(target / "manifest.json")}
    for key in ("ppo", "vecnormalize"):
        field = manifest[key]
        path = frozen / relative.parent / field["file"]
        if path.parent != source or digest(path) != field["sha256"]:
            raise ValueError(f"Frozen checkpoint checksum differs: {path}")
        shutil.copy2(path, target)
        models[str(seed)][key] = field["sha256"]
started = datetime.now(timezone.utc)
data = {"scope": "out-of-distribution, descriptive, not part of the sealed test",
        "catalog_commit": catalog_commit, "source_commit": revision, "snapshot": str(snapshot), "image": prior["image"],
        "catalog_sha256": digest(snapshot / "scenarios/ood_catalog_v1.json"),
        "protocol_sha256": digest(snapshot / "docs/task15-6-ood-protocol.md"),
        "runtime_source": str(runtime), "ledger_sha256": prior["ledger_sha256"], "models": models,
        "created_utc": started.isoformat(), "planning_seconds": 3600,
        "estimated_finish_utc": (started + timedelta(hours=1)).isoformat()}
with (out / "launch.tmp").open("w", encoding="utf-8") as stream:
    json.dump(data, stream, indent=2)
    stream.write("\n")
    stream.flush()
    os.fsync(stream.fileno())
PY
    chmod -R a-w "$snapshot"
    mv "$out/launch.tmp" "$record"
fi

mapfile -t pinned < <(python3 - "$record" <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import sys

data = json.loads(Path(sys.argv[1]).read_text())
root = Path(data["snapshot"])
for path, key in (("scenarios/ood_catalog_v1.json", "catalog_sha256"),
                  ("docs/task15-6-ood-protocol.md", "protocol_sha256"),
                  ("runtime/libfunctional-ledger.so", "ledger_sha256")):
    if sha256((root / path).read_bytes()).hexdigest() != data[key]:
        raise ValueError(f"Snapshot checksum mismatch: {path}")
for seed, hashes in data["models"].items():
    folder = root / f"models-frozen/S5/seed-{seed}/checkpoint-150000"
    for filename, key in (("manifest.json", "manifest"), ("ppo.zip", "ppo"), ("vecnormalize.pkl", "vecnormalize")):
        if sha256((folder / filename).read_bytes()).hexdigest() != hashes[key]:
            raise ValueError(f"Model snapshot checksum mismatch: {folder / filename}")
for key in ("snapshot", "image", "catalog_commit", "estimated_finish_utc"):
    print(data[key])
PY
)
[[ ${#pinned[@]} -eq 4 ]]
snapshot=${pinned[0]}
image=${pinned[1]}
printf 'Catalog commit %s\nSnapshot %s\nEstimated finish %s\n' "${pinned[2]}" "$snapshot" "${pinned[3]}"
if docker inspect "$name" >/dev/null 2>&1; then
    [[ $(docker inspect --format '{{.State.Running}}' "$name") == true ]] || docker start "$name" >/dev/null
else
    docker run -d --init --name "$name" --network none --pull never --user "$(id -u):$(id -g)" \
        -v "$snapshot:/workspace:ro" -v "$out:/evidence" \
        -v "$snapshot/runtime/libfunctional-ledger.so:/plugin.so:ro" \
        -e PYTHONPATH=/workspace/src:/workspace/runtime/site-packages -e GZ_IP=127.0.0.1 \
        -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
        -w /workspace "$image" bash -c '
            exec /usr/bin/python3 -Bu tests/task15-6-ood.py >>/evidence/launcher.log 2>&1
        ' >/dev/null
fi
if [[ "$mode" == --verify ]]; then
    sleep 14
    [[ $(docker inspect --format '{{.State.Running}}' "$name") == true ]]
    test -s "$out/plan.json"
    grep -E '"phase": "(validating_sdf|oracle|policies)"' "$out/launcher.log" | tail -n 1
    printf 'One-time verification found the detached OOD evaluation running and logging.\n'
fi
