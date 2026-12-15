"""Plain text / Markdown notes: a folder (uploaded as files or one .zip)."""

from __future__ import annotations

import re
from datetime import datetime

from app.dataset.importers import Files, ImportFormatError, decode, expand_zips

FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.S)
DATE_IN = re.compile(r"(\d{4})[-_.](\d{2})[-_.](\d{2})")


def _want(name: str) -> bool:
    base = name.rsplit("/", 1)[-1]
    return base.lower().endswith((".txt", ".md", ".markdown")) and not base.startswith(".") and "__MACOSX" not in name


def _date(name: str, meta: str) -> str | None:
    for src in (meta, name):
        m = DATE_IN.search(src)
        if m:
            try:
                return datetime(int(m[1]), int(m[2]), int(m[3]), 12).astimezone().isoformat(timespec="seconds")
            except ValueError:
                continue
    return None


def parse(files: Files, owner_name: str | None = None) -> dict:
    docs, skipped = expand_zips(files, _want)
    if not docs:
        raise ImportFormatError("No .txt or .md notes found.")
    messages = []
    for name, data in docs:
        text = decode(data).replace("\r\n", "\n")
        meta = ""
        fm = FRONT_MATTER.match(text)
        if fm:
            meta, text = fm.group(1), text[fm.end() :]
        date_line = next((ln for ln in meta.splitlines() if ln.lower().startswith(("date:", "created:"))), "")
        messages.append(
            {"conv": name, "sender": "me", "text": text.strip(), "date": _date(name, date_line),
             "type": "text" if text.strip() else "media", "quote": None}
        )  # fmt: skip
    return {
        "source": "notes",
        "kind": "docs",
        "messages": messages,
        "senders": {"me": "me"},
        "owner_guess": "me",
        "files": {"read": len(docs), "skipped": skipped},
    }
