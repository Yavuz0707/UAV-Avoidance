#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
out="$root/results/task13-13-s5-rerun"
original="$root/results/task13-12-main"
name=uav-task13-13-s5
if [[ ${1:-} == --stop ]]; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$name" 2>/dev/null || :) == true ]]; then
        docker stop --timeout 30 "$name"
    fi
    exit
fi
if [[ $# != 0 ]]; then
    printf 'Usage: %s [--stop]\n' "$0" >&2
    exit 2
fi
mkdir -p "$out/S5/seed-1"
exec 9>"$out/launch.lock"
flock -n 9 || exit 1
record="$out/launch.json"
if [[ ! -f "$record" ]]; then
    [[ -z $(git status --porcelain) ]] || { printf 'Commit the recovery runner before archiving.\n' >&2; exit 1; }
    revision=$(git rev-parse HEAD)
    base=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["snapshot"])' "$original/launch.json")
    image=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["image"])' "$original/launch.json")
    store_dir="$HOME/.local/state/uav-avoidance/task13-13"
    mkdir -p "$store_dir"
    snapshot=$(mktemp -d "$store_dir/$revision.XXXXXXXX")
    git archive "$revision" src tests configs scenarios assets | tar -x -C "$snapshot"
    mkdir "$snapshot/stage-start" "$snapshot/predecessor"
    cp -a --reflink=auto "$base/runtime" "$snapshot/runtime"
    cp -a "$original/S5/seed-1/checkpoint-000000" "$snapshot/stage-start/"
    cp -a "$original/S4/seed-1/checkpoint-100000" "$snapshot/predecessor/"
    chmod -R a-w "$snapshot"
    python3 - "$snapshot" "$revision" "$image" "$record" <<'PY'
from hashlib import sha256
import json,os,sys
from pathlib import Path

snapshot,commit,image,record=sys.argv[1:]
root=Path(snapshot)
def verify(folder,expected):
    manifest=json.loads((folder/"manifest.json").read_text())
    assert manifest["decisions"]==expected
    for kind in ("ppo","vecnormalize","resume"):
        item=manifest[kind]
        assert sha256((folder/Path(item["file"]).name).read_bytes()).hexdigest()==item["sha256"]
    return manifest
start=verify(root/"stage-start/checkpoint-000000",0)
prior=verify(root/"predecessor/checkpoint-100000",100000)
assert start["curriculum"]=={
    "stage":"S5","training_seed":1,"stage_budget":100000,
    "families":["s1_static","s2_narrow_passage","s3_encounter","s4_side_crossing","s5_multiple_threat"],
    "weights":[.125,.125,.125,.125,.5],"source_sha256":prior["ppo"]["sha256"]}
tmp=Path(record).with_suffix(".tmp")
tmp.write_text(json.dumps({"snapshot":snapshot,"source_commit":commit,"image":image,
                           "stage_start_manifest":start},indent=2)+"\n")
os.replace(tmp,record)
PY
fi
snapshot=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["snapshot"])' "$record")
image=$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["image"])' "$record")
if [[ ! -d "$out/S5/seed-1/checkpoint-000000" ]]; then
    test -z "$(find "$out/S5/seed-1" -maxdepth 1 -name 'checkpoint-*' -print -quit)"
    pending=$(mktemp -d "$out/S5/seed-1/.origin.XXXXXXXX")
    cp -a "$snapshot/stage-start/checkpoint-000000" "$pending/"
    chmod u+w "$pending/checkpoint-000000"
    mv -T -- "$pending/checkpoint-000000" "$out/S5/seed-1/checkpoint-000000"
fi
if [[ -f "$out/S5/seed-1/complete.json" ]]; then
    printf 'Completed. Logs: %s\n' "$out"
    exit
fi
if docker inspect "$name" >/dev/null 2>&1; then
    [[ $(docker inspect --format '{{.State.Running}}' "$name") == true ]] || docker start "$name"
else
    docker run -d --init --name "$name" --network none --pull never --user "$(id -u):$(id -g)" \
      -v "$snapshot:/workspace:ro" -v "$out:/evidence" \
      -v "$snapshot/runtime/libfunctional-ledger.so:/plugin.so:ro" \
      -e PYTHONPATH=/workspace/src:/workspace/runtime/site-packages -e GZ_IP=127.0.0.1 \
      -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
      -w /workspace "$image" bash -c '
          set -o pipefail
          /usr/bin/python3 -Bu tests/task13-12-main.py --stage S5 --seed 1 --predecessor /workspace/predecessor 2>&1 |
              tee -a /evidence/S5/seed-1/replica.log
      '
fi
printf 'Snapshot: %s\nLogs: %s\n' "$snapshot" "$out"
