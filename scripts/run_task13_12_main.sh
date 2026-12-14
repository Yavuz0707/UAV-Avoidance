#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
out="$root/results/task13-12-main"
name=uav-task13-12-main
if [[ ${1:-} == --stop ]]; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$name" 2>/dev/null || :) == true ]]; then
        docker stop --timeout 30 "$name"
    fi
    exit
fi
if [[ $# != 0 ]]; then
    printf 'Usage: %s [--stop]\n' "$0" >&2; exit 2
fi

mkdir -p "$out"
exec 9>"$out/launch.lock"
flock -n 9 || { printf 'A launch is already in progress.\n' >&2; exit 1; }
record="$out/launch.json"
if [[ ! -f "$record" ]]; then
    [[ -z $(git status --porcelain) ]] || { printf 'Commit the plan and runner before snapshot creation.\n' >&2; exit 1; }
    revision=$(git rev-parse HEAD)
    image=$(docker image inspect --format '{{.Id}}' uav-avoidance-dev:task1)
    mkdir -p "$HOME/.local/state/uav-avoidance/task13-12"
    snapshot=$(mktemp -d "$HOME/.local/state/uav-avoidance/task13-12/$revision.XXXXXXXX")
    git archive "$revision" src tests configs scenarios assets scripts docs/task13-12-main-training-plan.md | tar -x -C "$snapshot"
    runtime="$root/results/task13-9-detached/runtime"
    mkdir -p "$snapshot/runtime" "$snapshot/frozen-c2"
    cp -a --reflink=auto "$runtime/libfunctional-ledger.so" "$runtime/site-packages" "$snapshot/runtime/"
    for seed in 0 1 2 3 4; do
        sweep=task13-10-sweep
        if ((seed >= 2)); then sweep+=-r2; fi
        source="$root/results/$sweep/C2/seed-$seed"
        test -s "$source/complete.json"
        mkdir "$snapshot/frozen-c2/seed-$seed"
        cp -a --reflink=auto "$source/checkpoint-150000" "$snapshot/frozen-c2/seed-$seed/"
    done
    chmod -R a-w "$snapshot"
    python3 - "$snapshot" "$revision" "$image" "$record" <<'PY'
import hashlib, json, os, sys
from pathlib import Path
snapshot, commit, image, record = sys.argv[1:]
root = Path(snapshot)
hashes = {}
for seed in range(5):
    origin = root / "frozen-c2" / f"seed-{seed}" / "checkpoint-150000"
    manifest = json.loads((origin / "manifest.json").read_text())
    assert manifest["decisions"] == 150_000
    for kind in ("ppo", "vecnormalize", "resume"):
        item = manifest[kind]
        actual = hashlib.sha256((origin / Path(item["file"]).name).read_bytes()).hexdigest()
        if actual != item["sha256"]:
            raise ValueError(f"Frozen input checksum mismatch for seed {seed}, {kind}")
    hashes[seed] = manifest["ppo"]["sha256"]
temporary = Path(record).with_suffix(".tmp")
temporary.write_text(json.dumps({"snapshot": snapshot, "source_commit": commit, "image": image,
                                 "start_model_hashes": hashes}, indent=2)+"\n")
os.replace(temporary, record)
PY
fi
snapshot=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["snapshot"])' "$record")
image=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["image"])' "$record")
test -r "$snapshot/tests/task13-12-main.py"
if docker inspect "$name" >/dev/null 2>&1; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$name") != true ]]; then
        if [[ -f "$out/complete" ]]; then
            printf 'Already finished. Logs: %s\n' "$out"
            exit
        fi
        docker start "$name"
    fi
else
    docker run -d --init --name "$name" --network none --pull never --user "$(id -u):$(id -g)" \
        -v "$snapshot:/workspace:ro" -v "$out:/evidence" \
        -v "$snapshot/runtime/libfunctional-ledger.so:/plugin.so:ro" \
        -e PYTHONPATH=/workspace/src:/workspace/runtime/site-packages -e GZ_IP=127.0.0.1 \
        -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
        -w /workspace "$image" bash -c '
            set -euo pipefail
            /usr/bin/python3 -Bu tests/task13-12-main.py 2>&1 | tee -a /evidence/launcher.log
            date -Iseconds > /evidence/complete
        '
fi
printf 'Snapshot: %s\nLogs: %s\n' "$snapshot" "$out"
