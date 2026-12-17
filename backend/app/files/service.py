"""Watched folders: add, change, remove, list (Phase 5 step 1)."""

from __future__ import annotations

from pathlib import Path

from app.db.store import now_iso
from app.files.folders import FolderError, check_folder, scan

SUGGESTED = ("Documents", "Dokumente", "Desktop", "Schreibtisch", "Downloads")
PREVIEW_LIMIT = 20_000


def sync_guard(store, home: Path) -> None:
    """The guard process can't read the database, so it gets the folder list as a plain file."""
    from app.guard.config import save_config

    save_config(home, folders=[str(p) for p in roots(store, "guard")])


def list_folders(store) -> list[dict]:
    return store.q("SELECT * FROM watched_folders ORDER BY path")


def roots(store, purpose: str = "index") -> list[Path]:
    col = "index_content" if purpose == "index" else "include_guard"
    return [Path(r["path"]) for r in store.q(f"SELECT path FROM watched_folders WHERE {col}=1")]


def suggestions(store, home: Path | None = None) -> list[str]:
    home = home or Path.home()
    have = {r["path"] for r in list_folders(store)}
    return [str(home / n) for n in SUGGESTED if (home / n).is_dir() and str(home / n) not in have]


def add_folder(store, raw: str, home: Path | None = None) -> dict:
    path = check_folder(raw, home)
    for r in list_folders(store):
        other = Path(r["path"])
        if other == path or other in path.parents:
            raise FolderError("This folder is already covered by a watched folder.")
    fid = store.x("INSERT INTO watched_folders (path, added_at) VALUES (?, ?)", (str(path), now_iso()))
    store.audit("files.folder.add", f"folder:{fid}")
    return store.one("SELECT * FROM watched_folders WHERE id=?", (fid,))


def update_folder(store, fid: int, index_content: bool | None = None, include_guard: bool | None = None) -> dict:
    if not store.one("SELECT id FROM watched_folders WHERE id=?", (fid,)):
        raise FolderError("Unknown folder.")
    if index_content is not None:
        store.x("UPDATE watched_folders SET index_content=? WHERE id=?", (int(index_content), fid))
    if include_guard is not None:
        store.x("UPDATE watched_folders SET include_guard=? WHERE id=?", (int(include_guard), fid))
    store.audit("files.folder.update", f"folder:{fid}")
    return store.one("SELECT * FROM watched_folders WHERE id=?", (fid,))


def remove_folder(store, fid: int) -> None:
    """Forget a folder. Its index is removed too (files table, from step 2 on)."""
    row = store.one("SELECT * FROM watched_folders WHERE id=?", (fid,))
    if not row:
        raise FolderError("Unknown folder.")
    if store.one("SELECT name FROM sqlite_master WHERE type='table' AND name='files'"):
        store.x("DELETE FROM files WHERE folder_id=?", (fid,))
    store.x("DELETE FROM watched_folders WHERE id=?", (fid,))
    store.audit("files.folder.remove", f"folder:{fid}")


def preview(path: Path) -> dict:
    """How many readable files a folder holds (capped), by type."""
    n, size = 0, 0
    by_type: dict[str, int] = {}
    for f in scan(path):
        n += 1
        size += f.size
        ext = f.path.suffix.lower()
        by_type[ext] = by_type.get(ext, 0) + 1
        if n >= PREVIEW_LIMIT:
            break
    return {"files": n, "capped": n >= PREVIEW_LIMIT, "bytes": size, "by_type": by_type}
