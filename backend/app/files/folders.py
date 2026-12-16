"""Which files may be read (Phase 5 spec section 3).

I choose the folders. Inside them, some places are **never** read, whatever the settings
say (keys, password stores, browser profiles, this app's own data); others are skipped by
default (Git internals, dependency folders, caches, hidden files, big files)."""

from __future__ import annotations

import fnmatch
import os
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

MAX_BYTES = 50 * 1024 * 1024
SUPPORTED = {
    ".pdf", ".docx", ".odt", ".txt", ".md", ".markdown", ".rtf", ".csv", ".eml",
    ".jpg", ".jpeg", ".png",
}  # fmt: skip

# Never read, can't be turned on. Matched against every path component / the file name.
HARD_DIRS = {
    ".ssh", ".gnupg", ".password-store", ".memory-engine", "keyrings", ".pki",
    ".mozilla", "google-chrome", "chromium", "BraveSoftware", ".thunderbird", ".aws", ".kube", ".docker",
}  # fmt: skip
HARD_FILES = [
    "*.kdbx", "*.kdb", "*.1pux", "*.opvault", "*.keychain*", ".env", ".env.*", "*.pem", "*.key",
    "id_rsa*", "id_ed25519*", "id_ecdsa*", "*.p12", "*.pfx", "credentials*", ".netrc", ".pgpass",
]  # fmt: skip
# Skipped by default (a folder can opt in later; not in this phase).
DEFAULT_DIRS = {
    ".git", "node_modules", ".venv", "venv", "__pycache__", ".cache", "cache", "build", "dist",
    ".tox", ".mypy_cache", ".pytest_cache", ".idea", ".vscode", "target", ".Trash", ".local",
}  # fmt: skip


class FolderError(ValueError):
    pass


def hard_excluded(path: Path) -> bool:
    if any(p in HARD_DIRS for p in path.parts):
        return True
    return any(fnmatch.fnmatch(path.name, pat) for pat in HARD_FILES)


def default_excluded(path: Path, root: Path) -> bool:
    rel = path.relative_to(root).parts if path != root else ()
    if any(p in DEFAULT_DIRS or p.startswith(".") for p in rel):
        return True
    return False


def check_folder(raw: str, home: Path | None = None) -> Path:
    """Validate a folder I want to add. Returns its resolved path."""
    home = (home or Path.home()).resolve()
    p = Path(os.path.expanduser(raw.strip())).resolve()
    if not p.is_dir():
        raise FolderError("That folder doesn't exist.")
    if hard_excluded(p):
        raise FolderError("This folder holds keys or passwords and can never be read.")
    if p == home or p == Path("/") or home not in p.parents:
        raise FolderError("Pick a folder inside your home folder (not the home folder itself).")
    return p


@dataclass
class FoundFile:
    path: Path
    size: int
    mtime: float


def scan(root: Path) -> Iterator[FoundFile]:
    """Every readable, supported file under `root`, honoring all exclusions. Never follows
    symlinks (so a link can't lead into an excluded place)."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        d = Path(dirpath)
        dirnames[:] = [n for n in dirnames if not hard_excluded(d / n) and not default_excluded(d / n, root)]
        for name in filenames:
            p = d / name
            if p.suffix.lower() not in SUPPORTED or hard_excluded(p) or default_excluded(p, root):
                continue
            try:
                st = p.lstat()
            except OSError:
                continue
            if not p.is_file() or p.is_symlink() or st.st_size == 0 or st.st_size > MAX_BYTES:
                continue
            yield FoundFile(p, st.st_size, st.st_mtime)


def allowed(path: Path, roots: list[Path]) -> bool:
    """Is this single path inside a watched folder and not excluded?"""
    path = path.resolve()
    for root in roots:
        if root == path or root in path.parents:
            return path.suffix.lower() in SUPPORTED and not hard_excluded(path) and not default_excluded(path, root)
    return False
