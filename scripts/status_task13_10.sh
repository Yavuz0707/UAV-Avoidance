#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
name=uav-task13-10-sweep
case "${*:-}" in
    ""|"--round 1") ;;
    "--round 2") name="$name-r2" ;;
    *) printf 'Usage: %s [--round {1,2}]\n' "$0" >&2; exit 2 ;;
esac
if ! docker info >/dev/null 2>&1; then
    state=unavailable
else
    state=$(docker inspect --format '{{.State.Status}} (exit {{.State.ExitCode}})' "$name" 2>/dev/null || printf 'absent')
fi
printf 'Container: %s\n' "$state"
python3 - "$root/results/${name#uav-}" "$state" <<'PY'
from datetime import datetime, timedelta
import json
from pathlib import Path
import sys

folder, state = Path(sys.argv[1]), sys.argv[2]
events = folder / "events.log"
lines = events.read_text().splitlines() if events.is_file() else []
active = next((line.split() for line in reversed(lines) if " replica " in line), None)
print("Latest phase:", lines[-1] if lines else "none")
completed = len(list(folder.glob("C*/seed-*/complete.json")))
failed = len(list(folder.glob("C*/seed-*/failed_twice.json")))
if active:
    started, _, config, seed = active
    replica = folder / config / f"seed-{seed}"

    def last(path):
        if path.is_file():
            for raw in reversed(path.read_bytes().splitlines()):
                try:
                    return json.loads(raw)
                except (json.JSONDecodeError, UnicodeDecodeError):
                    continue
        return {}

    rollout = last(replica / "rollouts.jsonl")
    validation = last(replica / "validation.jsonl")
    latest_path = replica / "validation.jsonl"
    if not validation:
        logs = list(folder.glob("C*/seed-*/validation.jsonl"))
        if logs:
            latest_path = max(logs, key=lambda path: path.stat().st_mtime)
            validation = last(latest_path)
    checkpoints = sorted(replica.glob("checkpoint-[0-9]*"))
    label = "Active" if state.startswith("running") and not (replica / "complete.json").exists() else "Last"
    print(f"{label} replica: {config} seed={seed}")
    print("Last timestep:", rollout.get("decisions", 0),
          "checkpoint:", checkpoints[-1].name if checkpoints else "none")
    summary_path = replica / "training-summary.json"
    summary = json.loads(summary_path.read_text()) if summary_path.is_file() else {}
    attempt = last(replica / "attempts.jsonl")
    training_faults = (summary.get("faults") if summary.get("last_attempt") == attempt.get("attempt")
                       and summary else rollout.get("run_faults"))
    print("Faults:", training_faults if training_faults is not None else "—", "training,",
          validation.get("faults", "—"), "in latest evaluation")
    fault = last(replica / "worker-faults.jsonl")
    if fault:
        print("Latest worker fault record:",
              json.dumps({k: v for k, v in fault.items() if k != "gazebo_log_tail"}))
    print("Last evaluation row:",
          json.dumps({"replica": str(latest_path.parent.relative_to(folder)),
                      **{k: v for k, v in validation.items() if k != "trials"}})
          if validation else "none")

plan_path = folder / "plan.json"
if plan_path.is_file():
    plan = json.loads(plan_path.read_text())
    remaining_replicas = len(plan["configs"]) * len(plan["seeds"]) - completed - failed
    remaining_s = remaining_replicas * plan["estimate_s"]
    now = datetime.now().astimezone()
    if active and state.startswith("running") and remaining_replicas:
        if not (replica / "complete.json").exists():
            elapsed_s = (now - datetime.fromisoformat(started)).total_seconds()
            remaining_s -= min(elapsed_s, plan["estimate_s"])
    remaining = timedelta(seconds=max(0, round(remaining_s)))
    print(f"Completed replicas: {completed}. Failed twice: {failed}. Estimated remaining: {remaining}.")
    if state.startswith("running"):
        print("Estimated finish:", (now + remaining).isoformat(timespec="minutes"))
PY
if [[ "$state" == running* ]]; then
    count=$(docker top "$name" -eo pid,ppid,comm | awk '
        NR==2 {init=$1}
        NR>1 && ($2==1 || $2==init) && $3 ~ /^(gz|gz-sim|gz-sim-server|ruby)$/ {orphans++}
        END {print orphans+0}')
elif [[ "$state" == unavailable ]]; then
    count=unknown
else
    count=0
fi
printf 'Orphan Gazebo processes in Task 13.10 container: %s\n' "$count"
