#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
out="$root/results/task15-6-ood"
name=uav-task15-6-ood"
printf 'Container %s\n' "$(docker inspect --format '{{.State.Status}} (exit {{.State.ExitCode}})' "$name" 2>/dev/null || printf 'not created')"
python3 - "$out" <<'PY'
from pathlib import Path
import json
import sys

root = Path(sys.argv[1])
if not (root / "launch.json").is_file():
    print("No launch record")
    raise SystemExit
launch = json.loads((root / "launch.json").read_text())
phase = root / "phase.json"
if phase.is_file():
    print("Phase", json.loads(phase.read_text())["phase"])
scores = {"oracle": 0, "policy": 0}
startup_retries = failed = 0
for path in (root / "episodes").glob("*.json"):
    row = json.loads(path.read_text())
    if "outcome" in row:
        scores["oracle" if row["condition"] == "oracle" else "policy"] += 1
    failed += int("fault" in row)
    startup_retries += row["startup_retry_count"]
print(f'Scored oracle {scores["oracle"]}/100, policies {scores["policy"]}/700')
print(f"Faulted or interrupted attempts {failed}, recorded startup retries {startup_retries}")
print("Initial estimated finish", launch["estimated_finish_utc"])
print("Launcher log", root / "launcher.log")
PY
