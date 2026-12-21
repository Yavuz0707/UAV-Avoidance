#!/usr/bin/env bash
set -euo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)
name=uav-task13-13-s5
docker inspect --format 'Container {{.State.Status}} (exit {{.State.ExitCode}})' "$name" 2>/dev/null || printf 'Container unavailable\n'
python3 - "$root/results/task13-13-s5-rerun/S5/seed-1" <<'PY'
import json,sys
from pathlib import Path
base=Path(sys.argv[1])
print("S5, seed 1")
for name in ("rollouts.jsonl","validation.jsonl","worker-faults.jsonl"):
    p=base/name
    if not p.is_file():
        continue
    records=[]
    for line in p.read_text().splitlines():
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    if name=="worker-faults.jsonl":
        print("Counted vector faults",sum(r["stage"].startswith("vector_") for r in records),
              "startup retries",sum(r["stage"]=="startup_retry" for r in records))
    elif records:
        print(name,json.dumps({k:v for k,v in records[-1].items() if k!="trials"}))
checkpoints=sorted(base.glob("checkpoint-*"))
print("Latest checkpoint",checkpoints[-1].name if checkpoints else "none")
print("Complete",(base/"complete.json").exists())
PY
