#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
name=${TASK15_STATUS_CONTAINER:-uav-task15-0-improvement}
state=$(docker inspect --format '{{.State.Status}} (exit {{.State.ExitCode}})' "$name" 2>/dev/null || printf unavailable)
printf 'Container: %s\n' "$state"
if [[ "$state" == running* ]]; then
    docker top "$name" -eo pid,ppid,stat,args | awk '
        NR>1 && $3 ~ /^Z/ && /gz|gazebo/ {print; ++count}
        END {printf "Exited Gazebo processes awaiting reaping: %d\n", count}'
fi
python3 - "$root/results/task15-0-improvement" "$state" <<'PY'
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sys

root, state = Path(sys.argv[1]), sys.argv[2]
phase = root/"phase.json"
if phase.is_file():
    print("Phase:", phase.read_text().strip())
done, latest = {}, {}
for track, cap in (("A",2160),("B",2400),("C",2400)):
    scored = faults = retries = 0
    for log in (root/track).rglob("episodes.jsonl"):
        for line in log.read_bytes().splitlines():
            try:
                row = json.loads(line)
            except (ValueError, UnicodeError):
                continue
            scored += "outcome" in row
            faults += "fault" in row
            retries += row["startup_retries"]
    done[track] = scored
    print(f"{track}: {scored}/{cap} scored, {faults} failed evaluation attempts, "
          f"{retries} evaluation startup retries")
    fail = sorted(str(p.relative_to(root)) for p in (root/track).rglob("failed_twice.json"))
    if fail:
        print("Failed twice:", ", ".join(fail))
    assessment = list((root/track).rglob("assessment.json"))
    if assessment:
        last = max(assessment, key=lambda p:p.stat().st_mtime)
        print("Latest assessment:", last.relative_to(root))
for replica in (root/"C").glob("*/*/seed-*"):
    saved = sorted(replica.glob("checkpoint-*"))
    if saved:
        latest[str(replica.relative_to(root/"C"))] = int(saved[-1].name.split("-")[-1])
if latest:
    print("PPO checkpointed decisions:", latest)
    for stage in ("startup_retry", "startup_not_retried", "vector_reset", "vector_prefetch", "environment_step"):
        count = 0
        for log in (root/"C").glob("*/*/seed-*/worker-faults.jsonl"):
            for line in log.read_bytes().splitlines():
                try:
                    count += json.loads(line).get("stage") == stage
                except (ValueError, UnicodeError):
                    continue
        if count:
            print(f"PPO training {stage}: {count}")
if state.startswith("running"):
    seconds = 6300*(1-done["A"]/2160) + 6300*(1-done["B"]/2400)
    seconds += 19800*(1-sum(latest.values())/1_000_000) + 7200*(1-done["C"]/2400)
    print(f"Estimated finish if the queue clears each stop rule: "
          f"{datetime.now(timezone.utc)+timedelta(seconds=max(0,seconds)):%Y-%m-%d %H:%M UTC}")
print("Log:", os.environ.get("TASK15_STATUS_LOG") or root/"launcher.log")
PY
