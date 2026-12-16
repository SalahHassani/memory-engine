"""Best-effort secure deletion. On SSDs and copy-on-write filesystems overwriting
cannot be guaranteed to destroy old blocks; data is encrypted, so destroying the
key (keyfile + keyring) is what really makes it unreadable."""

from __future__ import annotations

import os
import shutil
from pathlib import Path


def secure_delete(path: Path) -> None:
    if not path.exists():
        return
    try:
        size = path.stat().st_size
        with open(path, "r+b", buffering=0) as fh:
            fh.write(os.urandom(min(size, 64 * 1024 * 1024)))
            fh.flush()
            os.fsync(fh.fileno())
    except OSError:
        pass
    path.unlink(missing_ok=True)


def secure_delete_tree(root: Path) -> None:
    if not root.exists():
        return
    for p in sorted(root.rglob("*"), reverse=True):
        if p.is_file() or p.is_symlink():
            secure_delete(p)
    shutil.rmtree(root, ignore_errors=True)
