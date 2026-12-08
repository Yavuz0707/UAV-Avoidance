#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
name=uav-task13-9-smoke
out="$root/results/task13-9-detached"
if ! docker info >/dev/null 2>&1; then
    state=unavailable
else
    state=$(docker inspect --format '{{.State.Status}} (exit {{.State.ExitCode}})' "$name" 2>/dev/null || printf 'absent')
fi
printf 'Container: %s\n' "$state"
python3 - "$out" <<'PY'
import json
import sys
from pathlib import Path

folder = Path(sys.argv[1])
events = folder / "events.log"
active = events.read_text().splitlines()[-1] if events.is_file() and events.stat().st_size else "none"
print("Active or last phase:", active)

def last(path):
    if path.is_file():
        for line in reversed(path.read_bytes().splitlines()):
            try:
                return json.loads(line)
            except (json.JSONDecodeError, UnicodeDecodeError):
                continue
    return {}

for option in ("a", "b"):
    run = folder / f"ppo-{option}"
    row = last(run / "rollouts.jsonl")
    snapshot = sorted(run.glob("checkpoint-[0-9]*"))
    validation = last(run / "validation.jsonl")
    print(f"{option.upper()}: last timestep={row.get('decisions', '—')} "
          f"checkpoint={snapshot[-1].name if snapshot else '—'} "
          f"faults={row.get('run_faults', '—')} complete={(run / 'complete').is_file()}")
    print("  Last validation:", json.dumps(validation)
          if validation else "none")
PY
if [[ "$state" == running* ]]; then
    count=$(docker top "$name" -eo pid,ppid,comm | awk '
        NR==2 { init=$1 }
        NR>1 && ($2==1 || $2==init) && $3 ~ /^(gz|gz-sim|gz-sim-server|ruby)$/ {n++}
        END {print n+0}')
elif [[ "$state" == unavailable ]]; then
    count=unknown
else
    count=0
fi
printf 'Orphan Gazebo processes in Task 13.9 container: %s\n' "$count"
