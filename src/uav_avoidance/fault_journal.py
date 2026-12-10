"""Persist simulator failures before recovery, cleanup, or budget abort."""

from datetime import datetime, timezone
import json
import os


def write_fault(path, stage, reason, **details):
    if path is None:
        return
    row = {
        "utc": datetime.now(timezone.utc).isoformat(),
        "pid": os.getpid(),
        "stage": stage,
        "reason": str(reason),
        **details,
    }
    with path.open("ab", buffering=0) as stream:
        stream.write((json.dumps(row, allow_nan=False) + "\n").encode())
        os.fsync(stream.fileno())
