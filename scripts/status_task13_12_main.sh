#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
name=uav-task13-12-main
state=$(docker inspect --format '{{.State.Status}} (exit {{.State.ExitCode}})' "$name" 2>/dev/null || printf 'unavailable')
printf 'Container: %s\n' "$state"
python3 - "$root/results/task13-12-main" "$state" <<'PY'
from datetime import datetime, timedelta
from pathlib import Path
import json
import sys

root, state = Path(sys.argv[1]), sys.argv[2]


def rows(path):
    if not path.is_file():
        return []
    result = []
    for line in path.read_bytes().splitlines():
        try:
            result.append(json.loads(line))
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue
    return result


events = root / "events.log"
history = events.read_text().splitlines() if events.is_file() else []
print("Latest event:", history[-1] if history else "none")
active = next((line.split() for line in reversed(history) if " replica " in line), None)
progress = 0
if active:
    _, _, stage, seed = active
    stage_path = root / stage / f"seed-{seed}"
    checkpoint = sorted(stage_path.glob("checkpoint-[0-9]*"))
    rollout = rows(stage_path / "rollouts.jsonl")
    latest = rollout[-1] if rollout else {}
    print(f"Stage {stage}, training seed {seed}")
    print("Stage timestep:", latest.get("decisions", 0),
          "latest checkpoint:", checkpoint[-1].name if checkpoint else "none")
    journal = rows(stage_path / "worker-faults.jsonl")
    print("Journal vector faults:", sum(row["stage"].startswith("vector_") for row in journal),
          "startup retries:", sum(row["stage"] == "startup_retry" for row in journal))
    if checkpoint and not any((stage_path / f"{name}.json").exists() for name in ("complete", "failed_twice")):
        progress = int(checkpoint[-1].name.rsplit("-", 1)[1]) / (50_000 if stage == "X1" else 100_000)
logs = sorted(root.glob("*/seed-*/validation.jsonl"), key=lambda path: path.stat().st_mtime_ns)
validation = rows(logs[-1]) if logs else []
print("Last evaluation:", json.dumps({key: value for key, value in validation[-1].items() if key != "trials"})
      if validation else "none")
completed = len(list(root.glob("*/seed-*/complete.json")))
failed = len(list(root.glob("*/seed-*/failed_twice.json")))
blocked = len([p for p in root.glob("*/seed-*/blocked.json") if not p.with_name("complete.json").exists()])
print(f"Completed stages: {completed}/25. Failed twice: {failed}. Blocked: {blocked}.")
if state.startswith("running"):
    plan = root / "plan.json"
    if plan.is_file():
        # Leave time for the pending evaluations even at the final checkpoint.
        remaining = max(0, 25 - completed - failed - blocked - .7 * progress)
        estimate = datetime.now().astimezone() + timedelta(seconds=17*3600*remaining/25)
        print("Estimated finish (planning reserve):", estimate.isoformat(timespec="minutes"))
PY
if [[ "$state" == running* ]]; then
    orphans=$(docker top "$name" -eo pid,ppid,comm | awk '
        NR==2 {init=$1}
        NR>1 && ($2==1 || $2==init) && $3 ~ /^(gz|gz-sim|gz-sim-server|ruby)$/ {orphans++}
        END {print orphans+0}')
elif [[ "$state" == unavailable ]]; then
    orphans=unknown
else
    orphans=0
fi
printf 'Orphan Gazebo processes in the main sweep container: %s\n' "$orphans"
