#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
name=uav-task14-4-apf-finalists
state=$(docker inspect --format '{{.State.Status}} (exit {{.State.ExitCode}})' "$name" 2>/dev/null || printf 'unavailable')
printf 'Container: %s\n' "$state"
python3 - "$root/results/task14-4-apf-finalists" "$state" <<'PY'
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

phase = root/"phase.json"
print("Phase:",phase.read_text().strip() if phase.is_file() else "pending")
scored = faults = retries = 0
for log in sorted(root.glob("C*/episodes.jsonl")):
    entries = list(rows(log))
    n = len({(r["family"],r["seed"]) for r in entries if "outcome" in r})
    failed = sum("fault" in r for r in entries)
    recovered = sum(bool(r.get("startup_retry")) for r in entries)
    scored += n
    faults += failed
    retries += recovered
    print(f"{log.parent.name}: {n} unique scored, {failed} failed attempts, {recovered} startup recoveries")
added = max(0, scored-120*len(list(root.glob("C*/episodes.jsonl"))))
print(f"Finalist results: {added}/1080 additional scored, {faults} failed attempts, {retries} startup recoveries")
confirm = root/"confirmation/episodes.jsonl"
if confirm.is_file():
    print("Confirmation scored:",sum("outcome" in r for r in rows(confirm)),"/ 300")
if state.startswith("running"):
    estimate = datetime.now(timezone.utc)+timedelta(seconds=3600*max(0,1080-added)/1080)
    print("Estimated finish (planning reserve):",estimate.isoformat(timespec="minutes"))
print("Evidence:",root)
PY
