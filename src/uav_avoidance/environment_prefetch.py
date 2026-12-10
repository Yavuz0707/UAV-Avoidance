"""One bounded, disposable next-episode simulator per worker."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
import fcntl
from pathlib import Path
import time

from .fault_journal import write_fault


class PreparedServer:
    def __init__(self, create, *, fault_log=None):
        self._create = create
        self._fault_log = fault_log
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="gazebo-prepare")
        self._future = None
        self._key = None

    def prepare(self, key, spec):
        if self._future is not None:
            if self._key == key:
                return
            self.discard()
        self._key = key
        self._future = self._executor.submit(self._create, spec)

    def take(self, key):
        if self._future is None:
            return None, None, False
        if self._key != key:
            self.discard()
            return None, None, False
        future, self._future = self._future, None
        self._key = None
        ready = future.done()
        try:
            return future.result(), None, ready
        except Exception as error:
            return None, f"{type(error).__name__}: {error}", ready

    def discard(self):
        if self._future is None:
            return
        future, self._future = self._future, None
        key, self._key = self._key, None
        if future.cancel():
            return
        try:
            session = future.result()
        except Exception as error:
            family, split, seed = key
            write_fault(self._fault_log, "startup_not_retried", f"{type(error).__name__}: {error}",
                        scored=False, family=family, split=split, layout_seed=seed)
            return
        session.close()

    def close(self):
        try:
            self.discard()
        finally:
            self._executor.shutdown(wait=True, cancel_futures=True)


@dataclass(frozen=True,slots=True)
class PreparationSlots:
    paths: tuple[Path,...]

    @contextmanager
    def claim(self):
        # The kernel releases flock on worker death, including SIGKILL.
        while True:
            for path in self.paths:
                with path.open("a") as handle:
                    try:
                        fcntl.flock(handle,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    except BlockingIOError:
                        continue
                    yield
                    return
            time.sleep(.02)
