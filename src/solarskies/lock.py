"""One batch job at a time. The pipeline, maintenance and erasure all commit to the batch tables. A commit
is never lost when two of them race (storage.check_commit_guard), but conflicting ones fail: OPTIMIZE or an
erasure DELETE against a running MERGE makes one job stop with a conflict error. So they take this file
lock first. A second job waits (up to `timeout` seconds), then fails instead of racing.
"""

from __future__ import annotations

import fcntl
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from solarskies.config import ROOT

LOCK_FILE = Path(os.environ.get("SOLARSKIES_LOCK_FILE") or ROOT / "data" / ".batch.lock")


class LockTimeout(RuntimeError):
    pass


@contextmanager
def batch_lock(timeout: float = 3600, path: Path | None = None) -> Iterator[None]:
    path = path or LOCK_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise LockTimeout(f"another batch job holds {path}") from None
                time.sleep(1)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)
