"""Entries, files, key dates and guard alerts on one line, newest first.

Read-only and local. Secret entries show as "secret" without their text, so the timeline
never puts secret text on screen by accident (the Journal still opens them).
"""

from __future__ import annotations

from datetime import date, timedelta

KINDS = ("entry", "file", "date", "guard")
SNIPPET = 140


def _snippet(text: str) -> str:
    text = " ".join((text or "").split())
    return text if len(text) <= SNIPPET else text[: SNIPPET - 1].rstrip() + "…"


def default_range(today: str) -> tuple[str, str]:
    d = date.fromisoformat(today)
    return (d - timedelta(days=30)).isoformat(), (d + timedelta(days=30)).isoformat()


def timeline(store, start: str, end: str, kinds: set[str] | None = None, limit: int = 300) -> list[dict]:
    kinds = (kinds or set(KINDS)) & set(KINDS)
    span = (start, end)
    items: list[dict] = []
    if "entry" in kinds:
        for r in store.q(
            "SELECT id, created_at, date(created_at,'localtime') day, kind, text, mood, sensitivity FROM entries "
            "WHERE date(created_at,'localtime') BETWEEN ? AND ?",
            span,
        ):
            secret = r["sensitivity"] == "secret"
            items.append(
                {
                    "kind": "entry",
                    "id": r["id"],
                    "at": r["created_at"],
                    "day": r["day"],
                    "type": r["kind"],
                    "title": "" if secret else _snippet(r["text"]),
                    "mood": r["mood"],
                    "secret": secret,
                }
            )
    if "file" in kinds:
        for r in store.q(
            "SELECT id, indexed_at, date(indexed_at,'localtime') day, name, title, doc_type, sensitivity FROM files "
            "WHERE indexed_at IS NOT NULL AND date(indexed_at,'localtime') BETWEEN ? AND ?",
            span,
        ):
            items.append(
                {
                    "kind": "file",
                    "id": r["id"],
                    "at": r["indexed_at"],
                    "day": r["day"],
                    "type": r["doc_type"],
                    "title": r["title"] or r["name"],
                    "secret": r["sensitivity"] == "secret",
                }
            )
    if "date" in kinds:
        for r in store.q(
            "SELECT d.id, d.date, d.kind, d.meaning, d.status, f.name FROM doc_dates d JOIN files f ON f.id = d.file_id "
            "WHERE d.status != 'dismissed' AND d.date BETWEEN ? AND ?",
            span,
        ):
            items.append(
                {
                    "kind": "date",
                    "id": f"doc-{r['id']}",
                    "at": r["date"],
                    "day": r["date"],
                    "type": r["kind"],
                    "title": r["meaning"] or r["name"],
                    "source": r["name"],
                    "suggested": r["status"] == "suggested",
                }
            )
        for r in store.q(
            "SELECT id, start, substr(start,1,10) day, summary FROM calendar_events WHERE substr(start,1,10) BETWEEN ? AND ?",
            span,
        ):
            items.append(
                {
                    "kind": "date",
                    "id": f"cal-{r['id']}",
                    "at": r["start"],
                    "day": r["day"],
                    "type": "calendar",
                    "title": r["summary"],
                }
            )
    if "guard" in kinds:
        for r in store.q(
            "SELECT id, detected_at, date(detected_at,'localtime') day, severity, title, status FROM guard_events "
            "WHERE date(detected_at,'localtime') BETWEEN ? AND ?",
            span,
        ):
            items.append(
                {
                    "kind": "guard",
                    "id": r["id"],
                    "at": r["detected_at"],
                    "day": r["day"],
                    "type": r["severity"],
                    "title": r["title"],
                    "status": r["status"],
                }
            )
    items.sort(key=lambda i: (i["day"], i["at"]), reverse=True)
    return items[:limit]
