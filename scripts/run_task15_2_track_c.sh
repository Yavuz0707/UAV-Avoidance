#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
name=uav-task15-2-track-c
out="$root/results/task15-0-improvement"
review="$root/results/task15-2-track-b-closure"
mode=${1:-}
[[ $# -le 1 ]]
case "$mode" in
    --status)
        TASK15_STATUS_CONTAINER="$name" TASK15_STATUS_LOG="$out/track-c-launcher.log" \
            exec scripts/status_task15_0_improvement.sh
        ;;
    --stop)
        if [[ $(docker inspect --format '{{.State.Running}}' "$name" 2>/dev/null || :) == true ]]; then
            docker stop --timeout 30 "$name"
        fi
        exit
        ;;
    ""|--verify) ;;
    *) printf 'Usage: %s [--verify|--status|--stop]\n' "$0" >&2; exit 2 ;;
esac

exec 9>"$out/launch.lock"
flock -n 9 || { printf 'Another Task 15 launch is in progress.\n' >&2; exit 1; }
if [[ -f "$out/C/summary.json" ]]; then
    printf 'Track C reached a registered stop. See %s/C/summary.json\n' "$out"
    exit
fi
if [[ $(docker inspect --format '{{.State.Running}}' uav-task15-2-apf-confirm 2>/dev/null || :) == true ||
      $(docker inspect --format '{{.State.Running}}' uav-task15-0-improvement 2>/dev/null || :) == true ]]; then
    printf 'Wait for the APF confirmation and the original queue to finish.\n' >&2
    exit 1
fi
mapfile -t pinned < <(python3 - "$out" "$review" <<'PY'
from hashlib import file_digest
import json
from pathlib import Path
import sys

root, review = map(Path,sys.argv[1:])
load = lambda path: json.loads(path.read_text())
archive = load(root/"launch.json")
closing = load(review/"confirmation-run.json")
holdout = load(review/"confirmation/summary.json")
selected = load(review/"tuning-summary.json")
original = load(root/"summary.json")
assert original["tracks"]["A"]["phase"] == "finished_no_eligible"
assert original["tracks"]["B"]["phase"] == "paused_tie"
assert closing["complete"] and holdout["complete"] and holdout["valid"] == 300
assert selected["selected"] == closing["selected"] == holdout["selection"]["candidate"]
assert selected["original_source"] == archive["source_commit"]
with (review/"tuning-summary.json").open("rb") as stream:
    assert file_digest(stream, "sha256").hexdigest() == closing["selection_sha256"]
with (review/"confirmation/episodes.jsonl").open("rb") as stream:
    assert file_digest(stream, "sha256").hexdigest() == closing["episodes_sha256"]
phase = review/"track-b-original-phase.json"
if not phase.is_file():
    before = (root/"phase.json").read_bytes()
    row = json.loads(before)
    assert row["track"] == "B" and row["phase"] == "paused_tie"
    with phase.open("xb") as stream:
        stream.write(before)
for key in ("snapshot", "image", "source_commit"):
    print(archive[key])
PY
)
[[ ${#pinned[@]} -eq 3 ]]
snapshot="${pinned[0]}"
image="${pinned[1]}"
revision="${pinned[2]}"
cmp <(git show "$revision:tests/task15-0-improvement.py") "$snapshot/tests/task15-0-improvement.py"
printf 'Original Track C snapshot: %s\n' "$snapshot"
printf 'Track C planning estimate from launch: %s (about 7 h 30 min)\n' \
    "$(date -u -d '+450 minutes' '+%Y-%m-%d %H:%M UTC')"
if docker inspect "$name" >/dev/null 2>&1; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$name") != true ]]; then
        docker start "$name" >/dev/null
    fi
else
    docker run -d --init --name "$name" --network none --pull never --user "$(id -u):$(id -g)" \
        -v "$snapshot:/workspace:ro" -v "$out:/evidence" \
        -v "$snapshot/runtime/libfunctional-ledger.so:/plugin.so:ro" \
        -e PYTHONPATH=/workspace/src:/workspace/tests:/workspace/runtime/site-packages -e GZ_IP=127.0.0.1 \
        -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
        -w /workspace "$image" bash -c '
            exec /usr/bin/python3 -Bu -c "$1" >>/evidence/track-c-launcher.log 2>&1
        ' track-c '
from importlib import import_module
from time import monotonic

original = import_module("task15-0-improvement")
summary = original.OUT/"C"/"summary.json"
if not summary.exists():
    original.event("C", "resume_after_closed_track_b")
    start = monotonic()
    result = original.run_c()
    result["last_session_wall_s"] = monotonic()-start
    original.write_json(summary, result)
    original.event("C", result["phase"], candidate=result["selected"], scored=result["scored_new"])
' >/dev/null
fi
if [[ "$mode" == --verify ]]; then
    sleep 12
    [[ $(docker inspect --format '{{.State.Running}}' "$name") == true ]]
    grep -q '"phase": "resume_after_closed_track_b"' "$out/track-c-launcher.log"
    grep -Eq '"phase": "(train|evaluate)"' "$out/track-c-launcher.log"
    test -s "$out/C/plan.json"
    printf 'One-time verification: Track C is running and logging from the original snapshot.\n'
fi
