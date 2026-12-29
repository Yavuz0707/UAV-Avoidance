#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
name=uav-task15-4-p02-chain
out="$root/results/task15-4-p02-chain"
mode=${1:-}
[[ $# -le 1 ]]
case "$mode" in
    --stop)
        if [[ $(docker inspect --format '{{.State.Running}}' "$name" 2>/dev/null || :) == true ]]; then
            docker stop --timeout 30 "$name"
        fi
        exit
        ;;
    ""|--verify) ;;
    *) printf 'Usage: %s [--verify|--stop]\n' "$0" >&2; exit 2 ;;
esac

mkdir -p "$out"
exec 9>"$out/launch.lock"
flock -n 9 || { printf 'A P02 chain launch is already in progress.\n' >&2; exit 1; }
if [[ -f "$out/summary.json" ]]; then
    printf 'Schedule finished. See %s/summary.json\n' "$out"
    exit
fi

protocol=docs/task15-4-p02-chain-protocol.md
record="$out/launch.json"
if [[ ! -f "$record" ]]; then
    [[ -z $(git status --porcelain) ]] || { printf 'Commit the protocol and launcher before archiving.\n' >&2; exit 1; }
    protocol_commit=$(git log -1 --format=%H -- "$protocol")
    revision=$(git rev-parse HEAD)
    [[ -n "$protocol_commit" && "$protocol_commit" == "$revision" ]]
    image=$(docker image inspect --format '{{.Id}}' uav-avoidance-dev:task1)
    previous="$root/results/task15-0-improvement/launch.json"
    runtime=$(python3 - "$previous" "$image" <<'PY'
import json
from pathlib import Path
import sys
previous, image = sys.argv[1:]
record = json.loads(Path(previous).read_text())
assert image == record["image"]
print(Path(record["snapshot"])/"runtime")
PY
)
    state="$HOME/.local/state/uav-avoidance/task15-4"
    mkdir -p "$state"
    snapshot=$(mktemp -d "$state/$revision.XXXXXXXX")
    git archive "$revision" src tests configs scenarios assets scripts "$protocol" |
        tar -x -C "$snapshot"
    cp -a --reflink=auto "$runtime" "$snapshot/"
    python3 - "$snapshot" "$revision" "$protocol" "$image" "$previous" "$record" <<'PY'
from datetime import datetime, timezone
from hashlib import file_digest
import csv
import json
import os
from pathlib import Path
import sys

snapshot, revision, protocol, image, previous, record = sys.argv[1:]
root = Path(snapshot)
parent = json.loads(Path(previous).read_text())
baseline = Path("results/task13-23-full-chain-closing/tuning-per-seed-family.csv")

def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()

ledger = digest(root/"runtime/libfunctional-ledger.so")
assert ledger == parent["ledger_sha256"]
expected = {"S1":5, "S2":1, "S3":5, "S4":5, "S5":0}
with baseline.open(newline="") as stream:
    endpoints = {(row["stage"], int(row["seed"])): int(row["strict_success"])
                 for row in csv.DictReader(stream)
                 if row["stage"] in expected and row["current"] == "True"
                 and row["stage_end"] == "True" and row["valid"] == "20"}
assert len(endpoints) == 25
assert {stage:sum(endpoints[stage,seed] >= 10 for seed in range(5)) for stage in expected} == expected
data = {"chain":"P02 chain", "snapshot":snapshot, "source_commit":revision,
        "protocol_commit":revision, "protocol_sha256":digest(root/protocol), "image":image,
        "runtime_source":parent["snapshot"], "ledger_sha256":ledger,
        "frozen_chain_tuning_table_sha256":digest(baseline), "frozen_chain_solves":expected,
        "created_utc":datetime.now(timezone.utc).isoformat(), "planning_s":23*3600}
pending = Path(record).with_suffix(".tmp")
with pending.open("w") as stream:
    json.dump(data,stream,indent=2)
    stream.write("\n")
    stream.flush()
    os.fsync(stream.fileno())
PY
    chmod -R a-w "$snapshot"
    mv "$out/launch.tmp" "$record"
fi

mapfile -t pinned < <(python3 - "$record" "$protocol" <<'PY'
from hashlib import sha256
import json
from pathlib import Path
import sys
record, protocol = sys.argv[1:]
data = json.loads(Path(record).read_text())
assert sha256((Path(data["snapshot"])/protocol).read_bytes()).hexdigest() == data["protocol_sha256"]
for key in ("snapshot","image","protocol_commit"):
    print(data[key])
PY
)
[[ ${#pinned[@]} -eq 3 ]]
snapshot="${pinned[0]}"
image="${pinned[1]}"
test -r "$snapshot/tests/task13-22-full-chain.py"
printf 'Protocol commit: %s\nSnapshot: %s\n' "${pinned[2]}" "$snapshot"
printf 'Estimated finish (23 h uninterrupted planning reserve): %s\n' "$(date -u -d '+23 hours' '+%Y-%m-%d %H:%M UTC')"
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
            exec /usr/bin/python3 -Bu tests/task13-22-full-chain.py --p02-chain >>/evidence/launcher.log 2>&1
        ' >/dev/null
fi
if [[ "$mode" == --verify ]]; then
    sleep 12
    [[ $(docker inspect --format '{{.State.Running}}' "$name") == true ]]
    grep -qF 'Task 15.4 P02 chain scheduler started' "$out/launcher.log"
    grep -q '^train S1 seed 0 to 50000' "$out/S1/seed-0/replica.log"
    test -s "$out/plan.json"
    printf 'One-time verification: detached P02 chain running and S1 seed 0 logging.\n'
fi
