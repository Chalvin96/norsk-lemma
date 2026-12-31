from __future__ import annotations

import fcntl
import os
import tempfile
from contextlib import contextmanager
from pathlib import Path


@contextmanager
def file_lock(path: Path, *, nonblocking: bool = False, error_prefix: str = "lock busy"):
    path.parent.mkdir(parents=True, exist_ok=True)
    flags = fcntl.LOCK_EX | (fcntl.LOCK_NB if nonblocking else 0)
    with path.open("a") as handle:
        try:
            fcntl.flock(handle.fileno(), flags)
        except OSError as exc:
            raise ValueError(f"{error_prefix} {path}: {exc}") from exc
        yield


def write_text_atomically(path: Path, content: str, *, sync: bool = True) -> None:
    """Write content beside path and replace path atomically.

    A uniquely named sibling temp file keeps the operation on one filesystem;
    os.replace also replaces an existing destination on Windows.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temp_path = Path(temp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="") as handle:
            handle.write(content)
            handle.flush()
            if sync:
                os.fsync(handle.fileno())
        os.replace(temp_path, path)
    except BaseException:
        temp_path.unlink(missing_ok=True)
        raise
