#!/usr/bin/env bash
# Run in Ubuntu WSL with the existing Task 13.9 offline runtime.
set -euo pipefail
if [[ ${1:-} == --inside ]]; then
    cd /workspace
    exec >>/evidence/launcher.log 2>&1
    phase() {
        printf '%s %s\n' "$(date -Iseconds)" "$*" >>/evidence/events.log
    }
    runner=(/usr/bin/python3 -Bu tests/task13-10-sweep.py)
    "${runner[@]}" plan >/evidence/plan.tmp
    mv -T /evidence/plan.tmp /evidence/plan.json
    configs=$(/usr/bin/python3 -c 'import json; print(*json.load(open("/evidence/plan.json"))["configs"])')
    seeds=$(/usr/bin/python3 -c 'import json; print(*json.load(open("/evidence/plan.json"))["seeds"])')
    for config in $configs; do
        for seed in $seeds; do
            out="/evidence/$config/seed-$seed"
            if [[ -s "$out/complete.json" ]]; then
                phase "skip $config $seed"
                continue
            fi
            mkdir -p "$out"
            phase "replica $config $seed"
            if "${runner[@]}" one --config "$config" --seed "$seed" --output "$out" >>"$out/replica.log" 2>&1; then
                phase "done $config $seed"
            else
                status=$?
                phase "failed $config $seed $status"
                exit "$status"
            fi
        done
    done
    if "${runner[@]}" export --output /evidence >>/evidence/export.log 2>&1; then
        phase "complete"
    else
        status=$?
        phase "export_failed $status"
        exit "$status"
    fi
    exit
fi

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
name=uav-task13-10-sweep
out="$root/results/task13-10-sweep"
runtime="$root/results/task13-9-detached/runtime"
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
        bash scripts/run_task13_10_sweep.sh --inside
fi
printf 'Logs: %s\n' "$out"
