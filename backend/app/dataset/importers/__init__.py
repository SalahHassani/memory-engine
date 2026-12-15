"""Importers for my existing writing (Phase 2 spec section 4).

Parsers only turn bytes into plain records; they use the standard library only, never
execute anything from the file and never fetch links. They run in a separate, resource-
limited process (see sandbox.py). Turning records into entries happens in build.py.

A parsed import is a plain dict (so it can cross the process boundary):
    {"source": "whatsapp", "kind": "chat" | "docs",
     "messages": [{"conv": str, "sender": str, "text": str, "date": iso | None,
                   "type": "text" | "system" | "media" | "deleted", "quote": str | None}],
     "senders": {key: display name}, "owner_guess": key | None,
     "files": {"read": n, "skipped": n}}
"""

from __future__ import annotations

import io
import zipfile
from collections.abc import Callable

SOURCES = ("whatsapp", "telegram", "notes", "mbox", "keep")
MAX_UPLOAD_BYTES = 300 * 1024 * 1024  # all files of one import together
MAX_ZIP_MEMBERS = 20_000
MAX_UNZIPPED_BYTES = 1024 * 1024 * 1024
MAX_MEMBER_BYTES = 200 * 1024 * 1024
MAX_MESSAGES = 500_000


class ImportFormatError(ValueError):
    """The file isn't what the chosen importer expects (shown to the user)."""


Files = list[tuple[str, bytes]]


def expand_zips(files: Files, want: Callable[[str], bool]) -> tuple[Files, int]:
    """Flatten uploaded files: zip archives are opened in memory (never extracted to disk),
    with limits against zip bombs; nested zips are not followed. Returns (files, skipped)."""
    out: Files = []
    skipped = 0
    for name, data in files:
        if name.lower().endswith(".zip") or data[:4] == b"PK\x03\x04":
            try:
                zf = zipfile.ZipFile(io.BytesIO(data))
            except zipfile.BadZipFile as exc:
                raise ImportFormatError(f"{name}: not a valid zip file") from exc
            infos = [i for i in zf.infolist() if not i.is_dir()]
            if len(infos) > MAX_ZIP_MEMBERS:
                raise ImportFormatError(f"{name}: too many files in the archive")
            if sum(i.file_size for i in infos) > MAX_UNZIPPED_BYTES:
                raise ImportFormatError(f"{name}: the archive is too large when unpacked")
            for info in infos:
                inner = info.filename
                if not want(inner) or info.file_size > MAX_MEMBER_BYTES:
                    skipped += 1
                    continue
                with zf.open(info) as fh:
                    blob = fh.read(MAX_MEMBER_BYTES + 1)
                if len(blob) > MAX_MEMBER_BYTES:
                    skipped += 1
                    continue
                out.append((inner, blob))
        elif want(name):
            out.append((name, data))
        else:
            skipped += 1
    return out, skipped


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def parse(source: str, files: Files, owner_name: str | None = None) -> dict:
    from app.dataset.importers import keep, mbox, notes, telegram, whatsapp

    parsers = {
        "whatsapp": whatsapp.parse,
        "telegram": telegram.parse,
        "notes": notes.parse,
        "mbox": mbox.parse,
        "keep": keep.parse,
    }
    if source not in parsers:
        raise ImportFormatError(f"unknown source {source!r}")
    result = parsers[source](files, owner_name)
    if len(result["messages"]) > MAX_MESSAGES:
        raise ImportFormatError("too many messages for one import; split the export")
    return result


def guess_owner(senders: dict[str, str], owner_name: str | None) -> str | None:
    """The sender whose name matches my name in Settings (full name, else first name)."""
    if not owner_name or not owner_name.strip():
        return None
    mine = owner_name.strip().lower()
    first = mine.split()[0]
    exact = [k for k, n in senders.items() if n.strip().lower() == mine]
    if len(exact) == 1:
        return exact[0]
    firsts = [k for k, n in senders.items() if n.strip().lower().split()[:1] == [first]]
    return firsts[0] if len(firsts) == 1 else None
