"""Google Takeout → Keep notes (the Takeout .zip, or the .json files from Takeout/Keep/)."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from app.dataset.importers import Files, ImportFormatError, decode, expand_zips


def _want(name: str) -> bool:
    return name.lower().endswith(".json") and ("keep/" in name.lower() or "/" not in name)


def parse(files: Files, owner_name: str | None = None) -> dict:
    docs, skipped = expand_zips(files, _want)
    messages = []
    for name, data in docs:
        try:
            note = json.loads(decode(data))
        except json.JSONDecodeError:
            skipped += 1
            continue
        if not isinstance(note, dict) or not ("textContent" in note or "listContent" in note or "title" in note):
            skipped += 1
            continue
        parts = [str(note.get("title") or "").strip(), str(note.get("textContent") or "").strip()]
        raw_items = note.get("listContent")
        items: list = raw_items if isinstance(raw_items, list) else []
        parts += [f"- {i.get('text', '')}".rstrip() for i in items if isinstance(i, dict) and i.get("text")]
        text = "\n".join(p for p in parts if p)
        usec = note.get("createdTimestampUsec") or note.get("userEditedTimestampUsec") or ""
        try:
            date = datetime.fromtimestamp(int(usec) / 1e6, UTC).astimezone().isoformat(timespec="seconds")
        except (TypeError, ValueError, OverflowError, OSError):
            date = None
        kind = "deleted" if note.get("isTrashed") else "text" if text else "media"
        messages.append({"conv": name, "sender": "me", "text": text, "date": date, "type": kind, "quote": None})
    if not messages:
        raise ImportFormatError("No Keep notes found. Upload the Google Takeout .zip with Keep selected.")
    return {
        "source": "keep",
        "kind": "docs",
        "messages": messages,
        "senders": {"me": "me"},
        "owner_guess": "me",
        "files": {"read": len(docs), "skipped": skipped},
    }
