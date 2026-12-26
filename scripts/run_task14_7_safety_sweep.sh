#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
mode=${1:-}
[[ $# -le 1 ]]
name=uav-task14-7-safety-sweep
out="$root/results/task14-7-safety-sweep"
case "$mode" in
    --stop)
        if [[ $(docker inspect --format '{{.State.Running}}' "$name" 2>/dev/null || :) == true ]]; then
            docker stop --timeout 30 "$name"
        fi
        exit
        ;;
    ""|--sanity|--verify) ;;
    *) printf 'Usage: %s [--sanity|--verify|--stop]\n' "$0" >&2; exit 2 ;;
esac
mkdir -p "$out"
exec 9>"$out/launch.lock"
flock -n 9 || { printf 'A Task 14.7 launch is already in progress.\n' >&2; exit 1; }
if [[ -f "$out/summary.json" ]]; then
    printf 'Scheduler has stopped. Review %s/summary.json\n' "$out"
    exit
fi

record="$out/launch.json"
registered=$(git log -1 --format=%H -- docs/task14-7-safety-layer-protocol.md)
[[ -n "$registered" ]]
if [[ ! -f "$record" ]]; then
    [[ -z $(git status --porcelain) ]] || { printf 'Commit the protocol and implementation before archiving.\n' >&2; exit 1; }
    revision=$(git rev-parse HEAD)
    image=$(docker image inspect --format '{{.Id}}' uav-avoidance-dev:task1)
    test "$image" = "sha256:17fdd8ed9a115acc5d26238387f737371d08dc78c836ed6933a4550ee8f010b8"
    state_dir="$HOME/.local/state/uav-avoidance/task14-7"
    snapshot="$state_dir/snapshot"
    runtime="$HOME/.local/state/uav-avoidance/task14-4/snapshot/runtime"
    mkdir -p "$state_dir"
    pending=$(mktemp -d "$state_dir/.snapshot.XXXXXXXX")
    test ! -e "$snapshot"
    git archive "$revision" src tests configs scenarios assets scripts docs/task14-7-safety-layer-protocol.md |
        tar -x -C "$pending"
    mkdir "$pending/runtime" "$pending/models-frozen"
    cp -a --reflink=auto "$runtime/site-packages" "$runtime/libfunctional-ledger.so" "$pending/runtime/"
    training="$root/results/task13-22-full-chain"
    for stage in S5 X1; do
        checkpoint=checkpoint-150000
        [[ "$stage" != X1 ]] || checkpoint=checkpoint-050000
        for seed in {0..4}; do
            folder="$training/$stage/seed-$seed/$checkpoint"
            dest="$pending/models-frozen/$stage/seed-$seed/$checkpoint"
            mkdir -p "$dest"
            cp -a --reflink=auto "$folder"/{manifest.json,ppo.zip,vecnormalize.pkl} "$dest/"
        done
    done
    /usr/bin/python3 - "$pending" "$snapshot" "$revision" "$registered" "$image" "$record" <<'PY'
from datetime import datetime, timezone
from hashlib import file_digest
import json
import os
from pathlib import Path
import sys

pending, snapshot, source_commit, protocol_commit, image, record = sys.argv[1:]
pending = Path(pending)
def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()

models = {}
for manifest in sorted((pending/"models-frozen").glob("*/*/*/manifest.json")):
    entry = json.loads(manifest.read_text())
    for kind in ("ppo", "vecnormalize"):
        member = manifest.parent.parent/entry[kind]["file"]
        actual = digest(member)
        if actual != entry[kind]["sha256"]:
            raise SystemExit(f"Unexpected {kind} hash in {manifest}")
        models[str(member.relative_to(pending))] = actual
data = {"created_utc": datetime.now(timezone.utc).isoformat(), "snapshot": snapshot,
        "source_commit": source_commit, "protocol_commit": protocol_commit, "image": image,
        "protocol_sha256": digest(pending/"docs/task14-7-safety-layer-protocol.md"),
        "ledger_sha256": digest(pending/"runtime/libfunctional-ledger.so"), "inference_hashes": models}
if len(models) != 20:
    raise SystemExit("Expected twenty archived checkpoint and VecNormalize members")
temporary = Path(record).with_suffix(".tmp")
with temporary.open("w") as stream:
    json.dump(data, stream, indent=2)
    stream.write("\n")
    stream.flush()
    os.fsync(stream.fileno())
PY
    chmod -R a-w "$pending"
    mv -T "$pending" "$snapshot"
    mv "$out/launch.tmp" "$record"
fi

mapfile -t launch < <(python3 - "$record" <<'PY'
import json
import sys

record = json.load(open(sys.argv[1]))
for key in ("snapshot", "image", "source_commit", "protocol_commit"):
    print(record[key])
PY
)
snapshot="${launch[0]}"
image="${launch[1]}"
revision="${launch[2]}"
test "${launch[3]}" = "$registered"
test -r "$snapshot/tests/task14-7-safety-sweep.py"

options=(--init --network none --pull never --user "$(id -u):$(id -g)"
    -v "$snapshot:/workspace:ro" -v "$out:/evidence"
    -v "$snapshot/runtime/libfunctional-ledger.so:/plugin.so:ro"
    -e PYTHONPATH=/workspace/src:/workspace/runtime/site-packages -e GZ_IP=127.0.0.1
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 -w /workspace)
if [[ "$mode" == --sanity ]]; then
    docker run --rm --name uav-task14-7-sanity "${options[@]}" "$image" bash -c '
        exec /usr/bin/python3 -Bu tests/task14-7-safety-sweep.py --sanity >>/evidence/sanity.log 2>&1
    '
    exit
fi
python3 - "$out/L00/sanity.json" <<'PY'
import json
import sys

with open(sys.argv[1]) as stream:
    sanity = json.load(stream)
if not sanity["complete"] or sanity["scored"] != 120:
    raise SystemExit("Run the registered default sanity first")
PY
if docker inspect "$name" >/dev/null 2>&1; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$name") != true ]]; then
        docker start "$name" >/dev/null
    fi
else
    docker run -d --name "$name" "${options[@]}" "$image" bash -c '
        exec /usr/bin/python3 -Bu tests/task14-7-safety-sweep.py >>/evidence/launcher.log 2>&1
    ' >/dev/null
fi
printf 'Protocol commit: %s\nSnapshot commit: %s\nSnapshot: %s\n' "$registered" "$revision" "$snapshot"
printf 'Planning estimate before launch: '
python3 - "$out/L00/sanity.json" <<'PY'
from datetime import datetime, timedelta, timezone
import json
import sys

sanity = json.load(open(sys.argv[1]))
seconds = max(2700., 1.25*8*sanity["elapsed_this_session_s"])
finish = datetime.now(timezone.utc) + timedelta(seconds=seconds)
print(f"{finish:%Y-%m-%d %H:%M UTC} (about {round(seconds/60)} min)")
PY
if [[ "$mode" == --verify ]]; then
    sleep 8
    [[ $(docker inspect --format '{{.State.Running}}' "$name") == true ]]
    grep -q 'Task 14.7 safety TUNING scheduler started' "$out/launcher.log"
    test -s "$out/phase.json"
    printf 'One-time verification: container running and the scheduler is logging.\n'
fi
