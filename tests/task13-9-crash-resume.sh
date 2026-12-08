#!/usr/bin/env bash
# Offline integration test with the staged packages and ledger.
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
cd "$root"
runtime=${1:-"$root/results/task13-9-detached/runtime"}
test -s "$runtime/libfunctional-ledger.so"
if [[ -d "$runtime/site-packages" ]]; then
    packages="$runtime/site-packages"
else
    packages="$runtime/rl/site-packages"
fi
test -d "$packages"
folder=$(mktemp -d "$root/results/task13-9-crash-test-XXXXXXXX")
name="uav-${folder##*/}"
printf 'Crash test evidence: %s\n' "$folder"

command=(/usr/bin/python3 -Bu tests/task13-9-ppo-smoke.py train --workers 8 --scale 1.0 --decisions 2000 --checkpoint-every 1000 --output /evidence/ppo-a)
probe() {
    docker run "$@" --init --network none --pull never --user "$(id -u):$(id -g)" \
        -v "$PWD:/workspace:ro" -v "$folder:/evidence" \
        -v $runtime/libfunctional-ledger.so:/plugin.so:ro \
        -v $packages:/rl:ro -e PYTHONPATH=/workspace/src:/rl \
        -e GZ_IP=127.0.0.1 -e OPENBLAS_NUM_THREADS=1 -e OMP_NUM_THREADS=1 -e MKL_NUM_THREADS=1 \
        -w /workspace uav-avoidance-dev:task1 "${command[@]}"
}
probe -d --name "$name"
for delay in $(seq 1 1200); do
    [[ ! -f "$folder/ppo-a/checkpoint-001000/manifest.json" ]] || break
    [[ $(docker inspect --format '{{.State.Running}}' "$name") == true ]] || { docker logs "$name"; exit 1; }
    sleep 0.1
done
test -s "$folder/ppo-a/checkpoint-001000/manifest.json"
docker kill --signal=KILL "$name"
docker logs "$name" >"$folder/before-crash.log" 2>&1
docker inspect --format '{{.State.ExitCode}} {{.State.Running}}' "$name" | tee "$folder/killed.txt"
grep -qx '137 false' "$folder/killed.txt"
probe --rm 2>&1 | tee "$folder/resumed.log"
python3 - "$folder/ppo-a" <<'PY'
import json,sys
from pathlib import Path
folder=Path(sys.argv[1])
attempts=[json.loads(line) for line in (folder/'attempts.jsonl').read_text().splitlines()]
assert [a['start_decisions'] for a in attempts] == [0, 1000], attempts
assert attempts[1]['restarted_episodes']==8
summary=json.loads((folder/'training-summary.json').read_text())
assert summary['complete'] and summary['actual_decisions']==2000, summary
assert (folder/'checkpoint-002000/manifest.json').is_file()
print('PASS: SIGKILL at step 1,000, restored checkpoint and finished at step 2,000.')
PY
