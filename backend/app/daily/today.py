"""Home "Today" panel (Phase 4 spec 6): today's capture count, streak, and one suggested
2-minute activity (review / cards / practice / life story)."""

from __future__ import annotations

from app.daily.report import streak
from app.db.store import today_local


def captures_today(store, day: str) -> int:
    entries = store.one("SELECT COUNT(*) c FROM entries WHERE date(created_at,'localtime') = ?", (day,))["c"]
    # Opinion taps without a "why" and practice replies have no entry of their own.
    taps = store.one(
        "SELECT COUNT(*) c FROM opinion_answers WHERE answer != 'skip' AND entry_id IS NULL "
        "AND date(created_at,'localtime') = ?",
        (day,),
    )["c"]
    return int(entries + taps)


def suggestion(store, day: str, language: str) -> dict | None:
    """The one activity that helps most right now, smallest first."""
    open_practice = store.one("SELECT COUNT(*) c FROM practice_answers WHERE day=? AND status='open'", (day,))["c"]
    if open_practice:
        return {"kind": "practice", "n": open_practice}
    pending = store.one("SELECT COUNT(*) c FROM training_examples WHERE status='pending'")["c"]
    if pending >= 5:
        return {"kind": "review", "n": min(pending, 10)}
    if not store.one("SELECT 1 x FROM opinion_cards LIMIT 1"):
        from app.collect import opinions

        opinions.seed_bank(store)
    cards = store.one(
        "SELECT COUNT(*) c FROM opinion_cards c WHERE language=? AND NOT EXISTS "
        "(SELECT 1 FROM opinion_answers a WHERE a.card_id = c.id)",
        (language,),
    )["c"]
    if cards >= 5:
        return {"kind": "cards", "n": 5}
    return {"kind": "life_story"}


def today(s) -> dict:
    store = s.store
    day = today_local()
    language = store.get_settings().get("language", "en")
    return {
        "day": day,
        "captures": captures_today(store, day),
        "streak": streak(store, day),
        "suggestion": suggestion(store, day, language),
        "approved": store.one("SELECT COUNT(*) c FROM training_examples WHERE status='approved'")["c"],
    }
