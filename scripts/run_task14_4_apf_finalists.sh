#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
name=uav-task14-4-apf-finalists
out="$root/results/task14-4-apf-finalists"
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
    state_dir="$HOME/.local/state/uav-avoidance/task14-4"
    runtime="$root/results/task13-9-detached/runtime"
    mkdir -p "$state_dir"
    snapshot="$state_dir/snapshot"
    pending=$(mktemp -d "$state_dir/.snapshot.XXXXXXXX")
    test ! -e "$snapshot"
    git archive "$revision" src tests configs scenarios assets scripts docs/task14-4-finalist-launch.md         docs/task14-1-apf-tuning-protocol.md |
        tar -x -C "$pending"
    git diff --quiet 769d38b "$revision" -- src scenarios assets
    test "$image" = "sha256:17fdd8ed9a115acc5d26238387f737371d08dc78c836ed6933a4550ee8f010b8"
    screening="$root/results/task14-2-apf-sweep"
    mkdir "$pending/runtime" "$pending/screening"
    cp -a "$screening/plan.json" "$screening/launch.json" "$screening/screening-ranking.json" "$pending/screening/"
    date -u -r "$screening/screening-ranking.json" --iso-8601=seconds > "$pending/screening/completed-utc.txt"
    for candidate in "$screening"/C[0-9][0-9]; do
        dest="$pending/screening/${candidate##*/}"
        mkdir "$dest"
        cp -a "$candidate"/{screen.json,episodes.jsonl} "$dest/"
    done
    cp -a --reflink=auto "$runtime/site-packages" "$runtime/libfunctional-ledger.so" "$pending/runtime/"
    cmp "$runtime/libfunctional-ledger.so" "$pending/runtime/libfunctional-ledger.so"
    cmp <(cd "$runtime/site-packages" && find . -type f -print0 | sort -z | xargs -0 sha256sum)         <(cd "$pending/runtime/site-packages" && find . -type f -print0 | sort -z | xargs -0 sha256sum)
    runtime_digest=$(cd "$pending/runtime/site-packages" && find . -type f -print0 | sort -z | xargs -0 sha256sum | sha256sum)
    chmod -R a-w "$pending"
    mv -T "$pending" "$snapshot"
    python3 - "$snapshot" "$revision" "$image" "$record" "$runtime_digest" <<'PY'
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

snapshot, commit, image, record, runtime_digest = sys.argv[1:]
root = Path(snapshot)
metadata = {
    "package_inventory_sha256": runtime_digest.split()[0],
    "registered_protocol_sha256": sha256((root/"docs/task14-1-apf-tuning-protocol.md").read_bytes()).hexdigest(),
    "screening_sha256": sha256((root/"screening/screening-ranking.json").read_bytes()).hexdigest(),
    "source_commit": commit,
    "snapshot": snapshot,
    "image": image,
    "created_utc": datetime.now(timezone.utc).isoformat(),
    "protocol_sha256": sha256((root/"docs/task14-4-finalist-launch.md").read_bytes()).hexdigest(),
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
test -r "$snapshot/tests/task14-4-apf-finalists.py"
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
            exec /usr/bin/python3 -Bu tests/task14-4-apf-finalists.py >>/evidence/launcher.log 2>&1
        ' >/dev/null
fi
printf 'Protocol commit: %s\nSnapshot: %s\nLogs: %s\n' "$revision" "$snapshot" "$out"
printf 'Estimated finish (1 h planning reserve): %s\n' "$(date -u -d '+60 minutes' '+%Y-%m-%d %H:%M UTC')"
if [[ ${1:-} == --verify ]]; then
    sleep 10
    running=$(docker inspect --format '{{.State.Running}}' "$name")
    [[ "$running" == true ]]
    grep -q 'Task 14.4 finalist scheduler started' "$out/launcher.log"
    grep -q '^full C08$' "$out/launcher.log"
    test -s "$out/plan.json"
    printf 'One-time launch verification: running, scheduler and finalist phase are logging.\n'
fi
