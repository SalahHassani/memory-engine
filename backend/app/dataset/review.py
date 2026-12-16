"""Approve / edit / reject logic for the Dataset screen (Phase 2 spec section 3)."""

from __future__ import annotations

import json
from datetime import date, timedelta

from app.dataset import pii
from app.dataset.schema import TOPICS
from app.db.store import example_view, now_iso, today_local

MILESTONE = 1000
DAILY_TARGET = 10
BATCH_MIN_QUALITY = 0.85


class ReviewError(Exception):
    def __init__(self, message: str, findings: list | None = None):
        super().__init__(message)
        self.findings = findings or []


def _get(store, tid: int) -> dict:
    ex = store.get_example(tid)
    if not ex:
        raise LookupError(tid)
    return ex


def _set(store, tid: int, status: str, reason: str | None = None) -> dict:
    store.x(
        "UPDATE training_examples SET status=?, reject_reason=?, reviewed_at=? WHERE id=?",
        (status, reason, now_iso(), tid),
    )
    store.audit(f"example.{status}", f"example:{tid}")
    if status == "approved":
        from app.eval.split import assign_on_approve

        assign_on_approve(store, tid)
    return _get(store, tid)


def approve(store, tid: int) -> dict:
    """The PII scanner runs before approval; an example with a secret can't be approved."""
    ex = _get(store, tid)
    found = [f for f in pii.scan_messages(ex["messages"]) if f["kind"] in pii.BLOCKING]
    if found:
        raise ReviewError("This example contains something secret. Edit it out first.", found)
    return _set(store, tid, "approved")


def reject(store, tid: int, reason: str | None = None) -> dict:
    _get(store, tid)
    return _set(store, tid, "rejected", reason or "rejected by you")


def reset(store, tid: int) -> dict:
    """Undo a decision: back to pending."""
    _get(store, tid)
    store.x("UPDATE training_examples SET status='pending', reject_reason=NULL, reviewed_at=NULL WHERE id=?", (tid,))
    store.audit("example.reset", f"example:{tid}")
    return _get(store, tid)


def edit(store, embedder, tid: int, question: str | None, answer: str | None, approve_after: bool = True) -> dict:
    """Fixing an example marks it `edited` (gold: weighted higher at export)."""
    ex = _get(store, tid)
    msgs = ex["messages"]
    for m in msgs:
        if m["role"] == "user" and question is not None:
            m["content"] = question.strip()
        if m["role"] == "assistant" and answer is not None:
            m["content"] = answer.strip()
    q = next(m["content"] for m in msgs if m["role"] == "user")
    a = next(m["content"] for m in msgs if m["role"] == "assistant")
    if not q or not a:
        raise ReviewError("Question and answer can't be empty.")
    vec = embedder.embed([f"{q}\n{a}"])[0].astype("float32").tobytes()
    store.x(
        # A generated answer I fixed is now partly mine (Phase 4 spec 4).
        "UPDATE training_examples SET messages_json=?, edited=1, vector=?, "
        "origin_quality=CASE WHEN origin_quality='generated' THEN 'light_edit' ELSE origin_quality END WHERE id=?",
        (json.dumps(msgs, ensure_ascii=False), vec, tid),
    )
    store.audit("example.edit", f"example:{tid}")
    return approve(store, tid) if approve_after else _get(store, tid)


def delete(store, tid: int) -> None:
    _get(store, tid)
    store.x("DELETE FROM training_examples WHERE id=?", (tid,))
    store.audit("example.delete", f"example:{tid}")


def batch_approve(store, source_entry_id: int, min_quality: float = BATCH_MIN_QUALITY) -> dict:
    """Approve all pending examples from one source entry at or above `min_quality`
    (anything with a PII finding is skipped)."""
    approved, skipped = [], []
    rows = store.q(
        "SELECT id FROM training_examples WHERE status='pending' AND source_entry_id=? AND quality >= ? ORDER BY id",
        (source_entry_id, max(BATCH_MIN_QUALITY, min_quality)),
    )
    for r in rows:
        try:
            approve(store, r["id"])
            approved.append(r["id"])
        except ReviewError:
            skipped.append(r["id"])
    return {"approved": approved, "skipped_secret": skipped}


FILTERS = {
    "status",
    "type",
    "topic",
    "language",
    "generator",
    "source_entry_id",
    "source_kind",
    "split",
    "origin_quality",
    "gold",
}


def query(store, *, filters: dict, min_quality: float | None = None, max_quality: float | None = None,
          day_from: str | None = None, day_to: str | None = None, limit: int = 100, offset: int = 0,
          order: str = "source") -> dict:  # fmt: skip
    where: list[str] = ["1=1"]
    params: list[object] = []
    for k, v in filters.items():
        if k in FILTERS and v not in (None, ""):
            where.append(f"{k}=?")
            params.append(v)
    if min_quality is not None:
        where.append("quality >= ?")
        params.append(min_quality)
    if max_quality is not None:
        where.append("quality <= ?")
        params.append(max_quality)
    if day_from:
        where.append("date(created_at,'localtime') >= ?")
        params.append(day_from)
    if day_to:
        where.append("date(created_at,'localtime') <= ?")
        params.append(day_to)
    sql = " AND ".join(where)
    total = store.one(f"SELECT COUNT(*) c FROM training_examples WHERE {sql}", params)["c"]
    if order == "smart" and filters.get("status") == "pending":
        # Most valuable first (Phase 4 spec 4): gold, then the weakest life areas, then
        # quality; similar examples (same area and type) come together as a batch.
        rank = {a: i for i, a in enumerate(_weakest_order(store))}
        case = " ".join(f"WHEN '{a}' THEN {i}" for a, i in rank.items())
        order_sql = f"gold DESC, CASE topic {case} ELSE {len(rank)} END, topic, type, quality DESC, id"
    else:
        order_sql = "COALESCE(source_entry_id, 0), id"
    rows = store.q(
        f"SELECT * FROM training_examples WHERE {sql} ORDER BY {order_sql} LIMIT ? OFFSET ?",
        [*params, min(limit, 500), offset],
    )
    out = [example_view(r) for r in rows]
    for e in out:
        e["batch"] = f"{e['topic']}:{e['type']}"
    ids = {e["source_entry_id"] for e in out if e["source_entry_id"]}
    sources = {
        r["id"]: r for r in store.q(
            f"SELECT id, created_at, kind, text FROM entries WHERE id IN ({','.join('?' * len(ids))})", list(ids)
        )
    } if ids else {}  # fmt: skip
    for e in out:
        src = sources.get(e["source_entry_id"])
        e["source"] = (
            {"id": src["id"], "created_at": src["created_at"], "kind": src["kind"], "text": src["text"]}
            if src
            else None
        )
    return {"total": total, "examples": out}


def _weakest_order(store) -> list[str]:
    from app.interview.coverage import AREAS

    counts = {r["topic"]: r["c"] for r in store.q(
        "SELECT topic, COUNT(*) c FROM training_examples WHERE status='approved' GROUP BY topic")}  # fmt: skip
    return sorted(AREAS, key=lambda a: (counts.get(a, 0), AREAS.index(a)))


def reviewed_on(store, day: str) -> int:
    r = store.one("SELECT COUNT(*) c FROM training_examples WHERE date(reviewed_at,'localtime') = ?", (day,))
    return int(r["c"]) if r else 0


def target_days(store) -> set[str]:
    """Days on which the daily review target was met (they count in the streak)."""
    return {
        r["d"]
        for r in store.q(
            "SELECT date(reviewed_at,'localtime') d, COUNT(*) c FROM training_examples WHERE reviewed_at IS NOT NULL "
            "GROUP BY d HAVING c >= ?",
            (DAILY_TARGET,),
        )
    }


def stats(store) -> dict:
    counts = {r["status"]: r["c"] for r in store.q("SELECT status, COUNT(*) c FROM training_examples GROUP BY status")}
    topics = {r["topic"]: r["c"] for r in store.q(
        "SELECT topic, COUNT(*) c FROM training_examples WHERE status='approved' GROUP BY topic")}  # fmt: skip
    today = today_local()
    approved = counts.get("approved", 0)
    week = [(date.fromisoformat(today) - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    return {
        "pending": counts.get("pending", 0),
        "approved": approved,
        "rejected": counts.get("rejected", 0),
        "edited": store.one("SELECT COUNT(*) c FROM training_examples WHERE edited=1 AND status='approved'")["c"],
        "milestone": MILESTONE,
        "progress": round(min(1.0, approved / MILESTONE), 4),
        "topic_balance": [{"topic": t, "approved": topics.get(t, 0)} for t in TOPICS],
        "reviewed_today": reviewed_on(store, today),
        "daily_target": DAILY_TARGET,
        "reviewed_last_7_days": [{"day": d, "count": reviewed_on(store, d)} for d in week],
    }
