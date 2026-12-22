#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
name=uav-task13-20-probe
out="$root/results/task13-20-v3-probe"
case "${1:-}" in
    --stop)
        if [[ $(docker inspect --format '{{.State.Running}}' "$name" 2>/dev/null || :) == true ]]; then
            docker stop --timeout 30 "$name"
        fi
        exit
        ;;
    ""|--verify) ;;
    *) printf 'Usage: %s [--verify|--stop]\n' "$0" >&2; exit 2 ;;
esac
[[ $# -le 1 ]]
mkdir -p "$out"
exec 9>"$out/launch.lock"
flock -n 9 || { printf 'A launch is already in progress.\n' >&2; exit 1; }
if [[ -f "$out/summary.json" ]]; then
    printf 'Schedule finished. See %s/summary.json\n' "$out"
    exit
fi

record="$out/launch.json"
if [[ ! -f "$record" ]]; then
    [[ -z $(git status --porcelain) ]] || { printf 'Commit the protocol and launcher before archiving.\n' >&2; exit 1; }
    revision=$(git rev-parse HEAD)
    image=$(docker image inspect --format '{{.Id}}' uav-avoidance-dev:task1)
    state_dir="$HOME/.local/state/uav-avoidance/task13-20"
    runtime="$root/results/task13-9-detached/runtime"
    mkdir -p "$state_dir"
    snapshot=$(mktemp -d "$state_dir/$revision.XXXXXXXX")
    git archive "$revision" src tests configs scenarios assets scripts docs/task13-20-probe-protocol.md |
        tar -x -C "$snapshot"
    mkdir "$snapshot/runtime"
    cp -a --reflink=auto "$runtime/site-packages" "$runtime/libfunctional-ledger.so" "$snapshot/runtime/"
    chmod -R a-w "$snapshot"
    python3 - "$snapshot" "$revision" "$image" "$record" <<'PY'
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

snapshot, commit, image, record = sys.argv[1:]
root = Path(snapshot)
metadata = {
    "source_commit": commit,
    "snapshot": snapshot,
    "image": image,
    "created_utc": datetime.now(timezone.utc).isoformat(),
    "protocol_sha256": sha256((root/"docs/task13-20-probe-protocol.md").read_bytes()).hexdigest(),
    "ledger_sha256": sha256((root/"runtime/libfunctional-ledger.so").read_bytes()).hexdigest(),
}
temporary = Path(record).with_suffix(".tmp")
temporary.write_text(json.dumps(metadata, indent=2)+"\n")
os.replace(temporary, record)
PY
fi

mapfile -t launch < <(python3 - "$record" <<'PY'
import json
import sys

record = json.load(open(sys.argv[1]))
print(record["snapshot"])
print(record["image"])
print(record["source_commit"])
PY
)
snapshot="${launch[0]}"
image="${launch[1]}"
revision="${launch[2]}"
test -r "$snapshot/tests/task13-17-v2-probe.py"
if docker inspect "$name" >/dev/null 2>&1; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$name") != true ]]; then
        docker start "$name" >/dev/null
    fi
else
    docker run -d --init --name "$name" --network none --pull never --user "$(id -u):$(id -g)" \
        -v "$snapshot:/workspace:ro" -v "$out:/evidence" \
        -v "$snapshot/runtime/libfunctional-ledger.so:/plugin.so:ro" \
        -e PYTHONPATH=/workspace/src:/workspace/runtime/site-packages -e GZ_IP=127.0.0.1 \
        -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
        -w /workspace "$image" bash -c '
            exec /usr/bin/python3 -Bu tests/task13-17-v2-probe.py --environment-version v3 >>/evidence/launcher.log 2>&1
        ' >/dev/null
fi
printf 'Protocol commit: %s\nSnapshot: %s\nLogs: %s\n' "$revision" "$snapshot" "$out"
printf 'Estimated finish (3 h planning reserve): %s\n' "$(date -u -d '+3 hours' '+%Y-%m-%d %H:%M UTC')"
if [[ ${1:-} == --verify ]]; then
    sleep 10
    running=$(docker inspect --format '{{.State.Running}}' "$name")
    [[ "$running" == true ]]
    grep -q 'Task 13.20 scheduler started' "$out/launcher.log"
    grep -Eq '^(initialize|train|evaluate) ' "$out/S2/seed-0/replica.log"
    printf 'One-time launch verification: running, scheduler and replica are logging.\n'
fi
