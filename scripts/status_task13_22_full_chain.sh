#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
name=${TASK13_CHAIN_CONTAINER:-uav-task13-22-full-chain}
results=${TASK13_CHAIN_RESULTS:-"$root/results/task13-22-full-chain"}
state=$(docker inspect --format '{{.State.Status}} (exit {{.State.ExitCode}})' "$name" 2>/dev/null || printf 'unavailable')
printf 'Container: %s\n' "$state"
python3 - "$results" "$state" <<'PY'
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys

root, state = Path(sys.argv[1]), sys.argv[2]

def read(path, default):
    return json.loads(path.read_text()) if path.is_file() else default

def rows(path):
    entries = []
    if path.is_file():
        for line in path.read_bytes().splitlines():
            try:
                entries.append(json.loads(line))
            except (ValueError, UnicodeError):
                continue
    return entries

phase = read(root / "phase.json", {"phase": "pending"})
print("Phase:", json.dumps(phase))
if "stage" in phase:
    active = root / phase["stage"] / f"seed-{phase['seed']}"
    run = rows(active / "rollouts.jsonl")
    checkpoints = sorted(active.glob("checkpoint-[0-9]*"))
    print("Timestep:", run[-1]["decisions"] if run else 0,
          "latest checkpoint:", checkpoints[-1].name if checkpoints else "none")

validations = sorted(root.glob("*/seed-*/validation.jsonl"), key=lambda file: file.stat().st_mtime_ns)
eval_rows = [entry for path in validations for entry in rows(path)]
print("Last evaluation:", json.dumps({k:v for k,v in eval_rows[-1].items() if k != "trials"})
      if eval_rows else "none")
faults = [entry for path in root.glob("*/seed-*/worker-faults.jsonl") for entry in rows(path)]
print("Counted vector faults:", sum(r["stage"].startswith("vector_") for r in faults),
      "startup retries:", sum(r["stage"] == "startup_retry" for r in faults))
complete = list(root.glob("*/seed-*/complete.json"))
failed = list(root.glob("*/seed-*/failed_twice.json"))
blocked = list(root.glob("*/seed-*/blocked.json"))
print(f"Complete: {len(complete)}/30. Failed twice: {[str(p.parent.relative_to(root)) for p in failed]}. "
      f"Blocked: {[str(p.parent.relative_to(root)) for p in blocked]}.")
plan = read(root / "plan.json", {})
if state.startswith("running") and plan:
    skipped = {p.parent for p in failed + blocked}
    spent_decisions = spent_groups = 0
    for stage, budget in plan["stage_budgets"].items():
        detail = plan["stages"][stage]
        for seed in plan["seeds"]:
            folder = root / stage / f"seed-{seed}"
            if folder in skipped:
                spent_decisions += budget
                spent_groups += len(detail["families"])*len(detail["evaluation_checkpoints"])
            else:
                saved = sorted(folder.glob("checkpoint-[0-9]*"))
                spent_decisions += int(saved[-1].name.rsplit("-",1)[1]) if saved else 0
                spent_groups += len({(r["family"],r["decisions"]) for r in rows(folder/"validation.jsonl")
                                     if r["complete_evaluation"]})
    remaining_training = max(0, plan["planned_decisions"]-spent_decisions)
    remaining_eval = max(0, plan["planned_validation_groups"]-spent_groups)*20
    seconds = remaining_training/55 + remaining_eval*3.91
    initial_raw = plan["planned_decisions"]/55 + plan["planned_validation_groups"]*20*3.91
    estimate = datetime.now(timezone.utc)+timedelta(seconds=seconds*plan["estimate_s"]/initial_raw)
    print("Estimated finish (planning reserve):", estimate.isoformat(timespec="minutes"))
PY
if [[ "$state" == running* ]]; then
    orphans=$(docker top "$name" -eo pid,ppid,comm | awk '
        NR==2 {init=$1}
        NR>1 && ($2==1 || $2==init) && $3 ~ /^(gz|gz-sim|gz-sim-server|ruby)$/ {orphans++}
        END {print orphans+0}')
else
    orphans=0
fi
printf 'Orphan Gazebo processes in chain container: %s\n' "$orphans"
