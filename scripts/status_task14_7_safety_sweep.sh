#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
name=uav-task14-7-safety-sweep
state=$(docker inspect --format '{{.State.Status}} (exit {{.State.ExitCode}})' "$name" 2>/dev/null || printf 'unavailable')
printf 'Container: %s\n' "$state"
if [[ "$state" == running* ]]; then
    # Gazebo is confined to this container. Print zombie entries if any.
    docker top "$name" -eo pid,ppid,stat,args | awk '
        NR > 1 && $3 ~ /^Z/ && /gz|gazebo/ {print; ++orphans}
        END {printf "Exited Gazebo processes awaiting reaping: %d\n", orphans}'
fi
python3 - "$root/results/task14-7-safety-sweep" "$state" <<'PY'
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

root, state = Path(sys.argv[1]), sys.argv[2]
def rows(path):
    for line in path.read_bytes().splitlines():
        try:
            yield json.loads(line)
        except (ValueError, UnicodeError):
            continue

status = root/"summary.json"
if not status.is_file():
    status = root/"phase.json"
if status.is_file():
    data = json.loads(status.read_text())
    print("Phase:", data["phase"], data.get("candidate") or data.get("selected") or "")
else:
    print("Phase: waiting for launch")
scored = faults = retries = 0
for log in sorted(root.glob("L*/episodes.jsonl")):
    entries = list(rows(log))
    good = {(r["family"], r["layout"], r["policy"]) for r in entries if "outcome" in r}
    failed = sum("fault" in r for r in entries)
    recovered = sum(r["startup_retries"] for r in entries)
    scored += len(good)
    faults += failed
    retries += recovered
    print(f"{log.parent.name}: {len(good)}/360 scored, {failed} failed attempts, {recovered} startup retries")
print(f"Total: {scored}/1080 scored, {faults} failed attempts, {retries} startup retries")
sanity = root/"L00/sanity.json"
if state.startswith("running") and sanity.is_file():
    measured = json.loads(sanity.read_text())["elapsed_this_session_s"]
    remaining = max(0, 1080-scored)
    seconds = max(2700/960, 1.25*measured/120)*remaining
    estimate = datetime.now(timezone.utc)+timedelta(seconds=seconds)
    print(f"Estimated finish: {estimate:%Y-%m-%d %H:%M UTC}")
print("Log:", root/"launcher.log")
PY
