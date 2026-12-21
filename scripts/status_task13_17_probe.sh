#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
name=uav-task13-17-probe
state=$(docker inspect --format '{{.State.Status}} (exit {{.State.ExitCode}})' "$name" 2>/dev/null || printf 'unavailable')
printf 'Container: %s\n' "$state"
python3 - "$root/results/task13-17-v2-probe" <<'PY'
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

root = Path(sys.argv[1])

def rows(path):
    records = []
    if path.is_file():
        for line in path.read_bytes().splitlines():
            try:
                records.append(json.loads(line))
            except (ValueError, UnicodeError):
                continue
    return records

phase_path = root / "phase.json"
phase = json.loads(phase_path.read_text()) if phase_path.is_file() else {"phase": "pending"}
print("Phase:", json.dumps(phase))
for family in ("S2", "S5"):
    for seed in (0, 1):
        replica = root / family / f"seed-{seed}"
        saved = sorted(replica.glob("checkpoint-[0-9]*"))
        rollouts = rows(replica / "rollouts.jsonl")
        checkpoint = saved[-1].name if saved else None
        faults = rows(replica / "worker-faults.jsonl")
        evaluation = rows(replica / "validation.jsonl")
        if (replica / "complete.json").is_file():
            status = "complete"
        elif (replica / "failed_twice.json").is_file():
            status = "failed_twice"
        else:
            status = "open" if replica.is_dir() else "pending"
        latest = rollouts[-1]["decisions"] if rollouts else 0
        print(f"{family} seed {seed}: {status}, last logged {latest}, checkpoint {checkpoint}, "
              f"vector faults {sum(r['stage'].startswith('vector_') for r in faults)}, "
              f"startup retries {sum(r['stage']=='startup_retry' for r in faults)}")
        if evaluation:
            print("  Last evaluation:", json.dumps({k: v for k, v in evaluation[-1].items() if k != "trials"}))
launch = root / "launch.json"
if phase["phase"] != "finished" and launch.is_file():
    created = datetime.fromisoformat(json.loads(launch.read_text())["created_utc"])
    print("Initial estimated finish:", (created + timedelta(hours=3)).astimezone(timezone.utc).isoformat(timespec="minutes"))
PY
if [[ "$state" == running* ]]; then
    orphans=$(docker top "$name" -eo pid,ppid,comm | awk '
        NR==2 {init=$1}
        NR>1 && ($2==1 || $2==init) && $3 ~ /^(gz|gz-sim|gz-sim-server|ruby)$/ {orphans++}
        END {print orphans+0}')
else
    orphans=0
fi
printf 'Orphan Gazebo processes in probe container: %s\n' "$orphans"
