#!/usr/bin/env bash
# Run from Ubuntu WSL. Docker, rather than the calling shell, owns the run.
set -euo pipefail

if [[ ${1:-} == --inside ]]; then
    cd /workspace
    exec >>/evidence/launcher.log 2>&1
    timestamp() { date -Iseconds; }
    phase() {
        printf '%s %s\n' "$(timestamp)" "$*" | tee -a /evidence/events.log
    }
    runner=(/usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py)
    for option in a b; do
        out="/evidence/ppo-$option"
        if [[ -f "$out/complete" ]]; then
            phase "skip $option"
            continue
        fi
        mkdir -p "$out"
        scale=1.0
        [[ "$option" != b ]] || scale=0.25
        phase "train $option"
        "${runner[@]}" train --workers 8 --scale "$scale" --decisions 150000 \
            --checkpoint-every 5000 --validation-workers 2 --output "$out" >>"$out/train.log" 2>&1
        phase "evaluate $option"
        "${runner[@]}" evaluate --workers 8 --scale "$scale" --output "$out" >>"$out/evaluate.log" 2>&1
        date -Iseconds >"$out/complete.tmp"
        mv -T "$out/complete.tmp" "$out/complete"
    done
    "${runner[@]}" chart --runs /evidence/ppo-a /evidence/ppo-b \
        --output /evidence/learning-curves.png >>/evidence/chart.log 2>&1
    phase "complete all"
    exit
fi

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
name=uav-task13-9-smoke
out="$root/results/task13-9-detached"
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
if [[ -f "$out"/ppo-a/complete && -f "$out"/ppo-b/complete && ( -s "$out"/learning-curves.png || -s "$out"/learning-curves.txt ) ]]; then
    printf 'Already finished. Logs: %s\n' "$out"
    exit
fi
if docker inspect "$name" >/dev/null 2>&1; then
    if [[ $(docker inspect --format '{{.State.Running}}' "$name") != true ]]; then
        docker start "$name"
    fi
    printf 'Logs: %s\n' "$out"
    exit
fi

mkdir -p "$out/runtime"
exec 9>"$out/runtime/launch.lock"
flock -n 9 || { printf 'A launcher already holds the startup lock.\n' >&2; exit 1; }
if [[ ! -s "$out/runtime/libfunctional-ledger.so" ]]; then
    if [[ -s /tmp/task139-work/libfunctional-ledger.so ]]; then
        cp -- /tmp/task139-work/libfunctional-ledger.so "$out/runtime/libfunctional-ledger.so"
    else
        bash tests/build-functional-ledger.sh "$out/runtime/libfunctional-ledger.so" >>"$out/setup.log" 2>&1
    fi
fi
if [[ ! -d "$out/runtime/site-packages" ]]; then
    if [[ -d /tmp/task139-work/rl/site-packages ]]; then
        # Persist the already extracted dependency tree in WSL across reboots.
        stage=$(mktemp -d "$out/runtime/packages.XXXXXXXX")
        cp -a -- /tmp/task139-work/rl/site-packages "$stage/"
        mv -T "$stage/site-packages" "$out/runtime/site-packages"
    else
        stage=$(mktemp -d "$out/runtime/packages.XXXXXXXX")
        docker run --rm --network none --pull never uav-avoidance-rl-cpu:task6.2 \
            tar -C /opt/rl-venv/lib/python3.12 -cf - site-packages | tar -C "$stage" -xf -
        mv -T "$stage/site-packages" "$out/runtime/site-packages"
    fi
fi
docker run -d --init --name "$name" --network none --pull never --user "$(id -u):$(id -g)" \
    -v "$root:/workspace:ro" -v "$out:/evidence" \
    -v "$out/runtime/libfunctional-ledger.so:/plugin.so:ro" -v "$out/runtime/site-packages:/rl:ro" \
    -e PYTHONPATH=/workspace/src:/rl -e GZ_IP=127.0.0.1 \
    -e OMP_NUM_THREADS=1 -e OPENBLAS_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
    -w /workspace uav-avoidance-dev:task1 bash scripts/run_task13_9_smoke.sh --inside
printf 'Logs: %s\n' "$out"
