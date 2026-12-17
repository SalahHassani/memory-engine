"""Phone inbox via Syncthing (Phase 4 spec 2.2): voice memos, notes and photos land in
`~/.memory-engine/inbox/phone/` by peer-to-peer sync. Every few seconds (also while the app
is locked) finished files are sealed into the encrypted inbox and the originals deleted, so
Syncthing removes them from the phone too. Reading still needs the unlocked app.

Partial files are ignored: Syncthing's temporary files, hidden files, and anything changed
in the last few seconds. Files we can't take (unknown type, too big) stay, and the app
warns when something has been waiting for more than 24 hours.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from app.capture import inbox
from app.security.wipe import secure_delete

log = logging.getLogger(__name__)

SETTLE_SECONDS = 10  # a file must be unchanged this long before we take it
STALE_SECONDS = 24 * 3600
TEXT_EXT = {".txt": "text/plain", ".md": "text/markdown"}
AUDIO_EXT = {
    ".m4a": "audio/mp4",
    ".mp4": "audio/mp4",
    ".aac": "audio/aac",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".opus": "audio/ogg",
    ".oga": "audio/ogg",
    ".wav": "audio/wav",
    ".webm": "audio/webm",
    ".amr": "audio/amr",
    ".3gp": "audio/3gpp",
}
PHOTO_EXT = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
    ".heic": "image/heic",
    ".heif": "image/heif",
}
SYNC_DIRS = {".stfolder", ".stversions", ".stignore"}


def phone_dir(home: Path) -> Path:
    return home / "inbox" / "phone"


def _ignored(p: Path, root: Path) -> bool:
    rel = p.relative_to(root)
    if any(part in SYNC_DIRS or part.startswith(".") for part in rel.parts):
        return True  # Syncthing's own files and temp files (.syncthing.*.tmp), hidden files
    name = p.name
    return name.startswith("~syncthing~") or name.endswith((".tmp", ".part", ".crdownload"))


def kind_of(p: Path) -> tuple[str, str] | None:
    ext = p.suffix.lower()
    if ext in TEXT_EXT:
        return "note", TEXT_EXT[ext]
    if ext in AUDIO_EXT:
        return "voice", AUDIO_EXT[ext]
    if ext in PHOTO_EXT:
        return "photo", PHOTO_EXT[ext]
    return None


def candidates(home: Path, now: float | None = None) -> list[Path]:
    root = phone_dir(home)
    if not root.is_dir():
        return []
    now = now or time.time()
    out = []
    for p in sorted(root.rglob("*")):
        if not p.is_file() or p.is_symlink() or _ignored(p, root):
            continue
        if now - p.stat().st_mtime < SETTLE_SECONDS:
            continue  # still being written / synced
        out.append(p)
    return out


def scan(home: Path, now: float | None = None) -> dict:
    """Seal every finished file into the inbox, then delete it. Needs no passphrase."""
    root = phone_dir(home)
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not inbox.pub_path(home).exists():
        return {"imported": 0, "skipped": 0}
    imported, skipped = 0, 0
    for p in candidates(home, now):
        kind = kind_of(p)
        if kind is None:
            skipped += 1
            continue
        k, mime = kind
        try:
            data = p.read_bytes()
            if k == "note":
                c = inbox.Capture("note", "phone", text=data.decode("utf-8", errors="replace").strip())
            else:
                c = inbox.Capture(k, "phone", data=data, mime=mime)
            inbox.write(home, c)
        except (inbox.InboxError, OSError) as exc:
            log.info("phone file not imported: %s", exc)
            skipped += 1
            continue
        secure_delete(p)  # only after the sealed copy is safely on disk
        imported += 1
    return {"imported": imported, "skipped": skipped}


def status(home: Path, now: float | None = None) -> dict:
    root = phone_dir(home)
    now = now or time.time()
    waiting, old = 0, 0
    if root.is_dir():
        for p in root.rglob("*"):
            if not p.is_file() or _ignored(p, root):
                continue
            waiting += 1
            if now - p.stat().st_mtime > STALE_SECONDS:
                old += 1
    return {
        "path": str(root),
        "exists": root.is_dir(),
        "syncthing": (root / ".stfolder").exists(),
        "waiting": waiting,
        "old_files": old,
    }
