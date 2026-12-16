"""Private temp dirs (0700, in RAM when /dev/shm exists) that are wiped after use."""

from __future__ import annotations

import os
import shutil
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path


def wipe_dir(path: Path) -> None:
    """Overwrite file contents with zeros, then delete. Best effort on SSDs/copy-on-write."""
    if not path.exists():
        return
    for p in sorted(path.rglob("*"), reverse=True):
        try:
            if p.is_file() and not p.is_symlink():
                size = p.stat().st_size
                with p.open("r+b") as fh:
                    fh.write(b"\0" * min(size, 64 << 20))
                    fh.flush()
                    os.fsync(fh.fileno())
        except OSError:
            pass
    shutil.rmtree(path, ignore_errors=True)


@contextmanager
def private_tempdir(prefix: str = "me-train-") -> Iterator[Path]:
    base = "/dev/shm" if os.path.isdir("/dev/shm") and os.access("/dev/shm", os.W_OK) else None
    d = Path(tempfile.mkdtemp(prefix=prefix, dir=base))
    os.chmod(d, 0o700)
    try:
        yield d
    finally:
        wipe_dir(d)
