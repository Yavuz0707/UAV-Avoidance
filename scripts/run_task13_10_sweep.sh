#!/usr/bin/env bash
# Run in Ubuntu WSL with the existing Task 13.9 offline runtime.
set -euo pipefail
round=1
if [[ ${1:-} == --round ]]; then
    round=${2:-}
    [[ "$round" == 1 || "$round" == 2 ]] || exit 2
    shift 2
fi
if [[ ${1:-} == --inside ]]; then
    cd /workspace
    exec >>/evidence/launcher.log 2>&1
    runner=(/usr/bin/python3 -Bu tests/task13-10-sweep.py)
    "${runner[@]}" schedule --round "$round" --output /evidence
    if "${runner[@]}" export --round "$round" --output /evidence >>/evidence/export.log 2>&1; then
        printf '%s complete\n' "$(date -Iseconds)" >>/evidence/events.log
    else
        status=$?
        printf '%s export_failed %s\n' "$(date -Iseconds)" "$status" >>/evidence/events.log
        exit "$status"
    fi
    exit
fi

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
name=uav-task13-10-sweep
if [[ "$round" == 2 ]]; then name="$name-r2"; fi
out="$root/results/${name#uav-}"
runtime="$root/results/task13-9-detached/runtime"
if [[ ${1:-} == --stop ]]; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$name" 2>/dev/null || :) == true ]]; then
        docker stop --timeout 30 "$name"
    fi
    exit
fi
if [[ $# != 0 ]]; then
    printf 'Usage: %s [--round {1,2}] [--stop]\n' "$0" >&2
    exit 2
fi
mkdir -p "$out"
exec 9>"$out/launch.lock"
flock -n 9 || { printf 'A launcher already holds the startup lock.\n' >&2; exit 1; }
if [[ -f "$out/events.log" ]] && tail -1 "$out/events.log" | grep -q ' complete$'; then
    printf 'Already finished. Logs: %s\n' "$out"
    exit
fi
if docker inspect "$name" >/dev/null 2>&1; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$name") != true ]]; then
        docker start "$name"
    fi
else
    test -s "$runtime/libfunctional-ledger.so"
    test -d "$runtime/site-packages"
    docker run -d --init --name "$name" --network none --pull never --user "$(id -u):$(id -g)" \
        -v "$root:/workspace:ro" -v "$out:/evidence" \
        -v "$runtime/libfunctional-ledger.so:/plugin.so:ro" -v "$runtime/site-packages:/rl:ro" \
        -e PYTHONPATH=/workspace/src:/rl -e GZ_IP=127.0.0.1 -e OMP_NUM_THREADS=1 \
        -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 -w /workspace uav-avoidance-dev:task1 \
        bash scripts/run_task13_10_sweep.sh --round "$round" --inside
fi
printf 'Logs: %s\n' "$out"
