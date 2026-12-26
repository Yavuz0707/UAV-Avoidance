#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
mode=${1:-}
[[ $# -le 1 ]]
name=uav-task15-0-improvement
out="$root/results/task15-0-improvement"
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
flock -n 9 || { printf 'Another Task 15.0 launch is in progress.\n' >&2; exit 1; }
if [[ -f "$out/summary.json" ]]; then
    printf 'Queue reached a registered stop. See %s/summary.json\n' "$out"
    exit
fi

record="$out/launch.json"
if [[ ! -f "$record" ]]; then
    [[ -z $(git status --porcelain) ]] || { printf 'Commit the registered protocol and launcher first.\n' >&2; exit 1; }
    protocol=docs/task15-0-improvement-round-protocol.md
    protocol_commit=$(git log -1 --format=%H -- "$protocol")
    test -n "$protocol_commit"
    source_commit=$(git rev-parse HEAD)
    previous="$HOME/.local/state/uav-avoidance/task14-7/snapshot"
    image=$(docker image inspect --format '{{.Id}}' uav-avoidance-dev:task1)
    [[ "$image" == sha256:17fdd8ed9a115acc5d26238387f737371d08dc78c836ed6933a4550ee8f010b8 ]]
    state="$HOME/.local/state/uav-avoidance/task15-0"
    mkdir -p "$state"
    snapshot=$(mktemp -d "$state/$source_commit.XXXXXXXX")
    git archive "$source_commit" src tests configs scenarios assets scripts "$protocol" | tar -x -C "$snapshot"
    cp -a --reflink=auto "$previous/runtime" "$previous/models-frozen" "$snapshot/"
    mkdir "$snapshot/references"
    python3 - "$snapshot" "$source_commit" "$protocol_commit" "$protocol" "$image" "$record" <<'PY'
from datetime import datetime, timezone
from hashlib import file_digest
import json
import os
from pathlib import Path
import sys

snapshot, source_commit, protocol_commit, protocol, image, record = sys.argv[1:]
base = Path(snapshot)
prior = json.loads(Path("results/task14-7-safety-sweep/launch.json").read_text())
known = json.loads(Path("results/task14-8-safety-closing/audit.json").read_text())["source_sha256"]

def digest(file):
    with file.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()

def capture(source, destination):
    source = Path(source)
    data = source.read_bytes()
    if digest(source) != known[str(source)]:
        raise ValueError(f"Saved TUNING reference changed: {source}")
    (base/"references"/destination).write_bytes(data)
    if digest(base/"references"/destination) != known[str(source)]:
        raise ValueError(f"Snapshot reference differs: {source}")

assert image == prior["image"]
assert digest(base/"runtime/libfunctional-ledger.so") == prior["ledger_sha256"]
for file, expected in prior["inference_hashes"].items():
    assert digest(base/file) == expected, file
for stage in ("S5", "X1"):
    for i in range(5):
        capture(f"results/task13-22-full-chain/{stage}/seed-{i}/validation.jsonl", f"{stage}-{i}.jsonl")
capture("results/task14-4-apf-finalists/C04/episodes.jsonl", "C04.jsonl")
for label in ("L00", "L01", "L02"):
    capture(f"results/task14-7-safety-sweep/{label}/episodes.jsonl", f"{label}-apf10.jsonl")
contents = {
    "snapshot": snapshot, "source_commit": source_commit, "protocol_commit": protocol_commit,
    "protocol_sha256": digest(base/protocol), "image": image, "ledger_sha256": prior["ledger_sha256"],
    "inference_hashes": prior["inference_hashes"],
    "reference_sha256": {p.name: digest(p) for p in sorted((base/"references").iterdir())},
    "created_utc": datetime.now(timezone.utc).isoformat(), "planning_s": 39600,
}
temporary = Path(record).with_suffix(".tmp")
with temporary.open("w") as stream:
    json.dump(contents, stream, indent=2)
    stream.write("\n")
    stream.flush()
    os.fsync(stream.fileno())
PY
    chmod -R a-w "$snapshot"
    mv "$out/launch.tmp" "$record"
fi

mapfile -t pinned < <(python3 - "$record" <<'PY'
import json
import sys
record = json.load(open(sys.argv[1]))
for key in ("snapshot", "image", "protocol_commit"):
    print(record[key])
PY
)
snapshot="${pinned[0]}"
image="${pinned[1]}"
test -r "$snapshot/tests/task15-0-improvement.py"
printf 'Protocol commit: %s\nSnapshot: %s\n' "${pinned[2]}" "$snapshot"
printf 'Uninterrupted planning estimate: %s (about 11 h)\n' "$(date -u -d '+11 hours' '+%Y-%m-%d %H:%M UTC')"
if docker inspect "$name" >/dev/null 2>&1; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$name") != true ]]; then
        docker start "$name" >/dev/null
    fi
else
    docker run -d --init --name "$name" --network none --pull never --user "$(id -u):$(id -g)" \
        -v "$snapshot:/workspace:ro" -v "$out:/evidence" \
        -v "$snapshot/runtime/libfunctional-ledger.so:/plugin.so:ro" \
        -e PYTHONPATH=/workspace/src:/workspace/runtime/site-packages -e GZ_IP=127.0.0.1 \
        -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 -w /workspace "$image" bash -c '
            exec /usr/bin/python3 -Bu tests/task15-0-improvement.py >>/evidence/launcher.log 2>&1
        ' >/dev/null
fi
if [[ "$mode" == --verify ]]; then
    sleep 10
    [[ $(docker inspect --format '{{.State.Running}}' "$name") == true ]]
    grep -q 'Task 15.0 registered TUNING queue started' "$out/launcher.log"
    grep -q '"phase": "evaluate"' "$out/launcher.log"
    test -s "$out/plan.json"
    printf 'One-time verification: detached queue running and logging evaluation dispatch.\n'
fi
