"""Linux host resource samples at simulator startup boundaries."""

from pathlib import Path
import time
from uuid import uuid4

from .fault_journal import write_fault


def startup_sample(path, identity, layout, boundary, **details):
    if path is None:
        return
    cpu = Path("/proc/stat").read_text().splitlines()[0].split()[1:9]
    memory = Path("/proc/meminfo").read_text().splitlines()
    available = next(int(line.split()[1]) for line in memory if line.startswith("MemAvailable:"))
    write_fault(path, "startup_telemetry", boundary, startup_id=identity,
                monotonic_ns=time.monotonic_ns(), cpu_ticks=[int(value) for value in cpu],
                mem_available_kib=available, family=layout.family, split=layout.split,
                layout_seed=layout.seed, **details)


def measured_start(start, spec, path):
    if path is None:
        return start(spec)
    identity = uuid4().hex
    startup_sample(path, identity, spec.layout, "begin")
    began = time.monotonic()
    try:
        session = start(spec)
    except BaseException as error:
        startup_sample(path, identity, spec.layout, "error",
                       elapsed_s=time.monotonic()-began, error=f"{type(error).__name__}: {error}")
        raise
    startup_sample(path, identity, spec.layout, "ready", elapsed_s=time.monotonic()-began)
    return session
