"""Daily Growth Report. The Twin Score (Phase 2 Twin Test) replaced the Phase 1 maturity score."""

from __future__ import annotations

import re
from datetime import date, timedelta

MILESTONE_EXAMPLES = 1000
FEELINGS = {
    "tired": r"\b(tired|exhausted|müde|erschöpft|kaputt|thak(a|i) hu(a|i))\b",
    "stressed": r"\b(stress(ed)?|gestresst|overwhelmed|überfordert)\b",
    "happy": r"\b(happy|glad|glücklich|froh|khush)\b",
    "anxious": r"\b(anxious|worried|nervous|ängstlich|besorgt|nervös)\b",
    "lonely": r"\b(lonely|einsam|alone)\b",
}
INSIGHT_TEXT = {
    "en": "You mentioned feeling {feeling} {n} times this week.",
    "de": "Du hast diese Woche {n}-mal erwähnt, dass du dich {feeling_de} fühlst.",
}
FEELING_DE = {
    "tired": "müde",
    "stressed": "gestresst",
    "happy": "glücklich",
    "anxious": "ängstlich",
    "lonely": "einsam",
}


def streak(store, today: str) -> int:
    from app.dataset.review import target_days

    days = {r["d"] for r in store.q("SELECT DISTINCT date(created_at,'localtime') AS d FROM entries")}
    days |= target_days(store)  # meeting the "review 10 today" target also keeps the streak
    days |= {  # so does finishing a Twin Test (check-ins and reflections are entries already)
        r["d"]
        for r in store.q(
            "SELECT DISTINCT date(finished_at,'localtime') AS d FROM twin_test_runs WHERE finished_at IS NOT NULL"
        )
    }
    d, n = date.fromisoformat(today), 0
    if d.isoformat() not in days:  # streak still counts until the day is over
        d -= timedelta(days=1)
    while d.isoformat() in days:
        n += 1
        d -= timedelta(days=1)
    return n


def insight(store, today: str, language: str) -> str | None:
    since = (date.fromisoformat(today) - timedelta(days=6)).isoformat()
    texts = [r["text"] for r in store.q("SELECT text FROM entries WHERE date(created_at,'localtime') >= ?", (since,))]
    texts += [
        r["content"]
        for r in store.q(
            "SELECT content FROM messages WHERE role='user' AND date(created_at,'localtime') >= ?", (since,)
        )
    ]
    blob = "\n".join(texts).lower()
    counts = {k: len(re.findall(rx, blob)) for k, rx in FEELINGS.items()}
    feeling, n = max(counts.items(), key=lambda kv: kv[1])
    if n < 2:
        return None
    tpl = INSIGHT_TEXT.get(language, INSIGHT_TEXT["en"])
    return tpl.format(feeling=feeling, feeling_de=FEELING_DE[feeling], n=n)


def build_report(store, today: str, language: str = "en") -> dict:
    new_facts = store.q(
        "SELECT id, subject, relation, object, confidence, status FROM facts "
        "WHERE date(created_at,'localtime') = ? AND status='suggested' ORDER BY id",
        (today,),
    )
    entries_today = store.one("SELECT COUNT(*) c FROM entries WHERE date(created_at,'localtime') = ?", (today,))["c"]
    ex_today = store.one("SELECT COUNT(*) c FROM training_examples WHERE date(created_at,'localtime') = ?", (today,))[
        "c"
    ]
    ex_total = store.one("SELECT COUNT(*) c FROM training_examples WHERE status='approved'")["c"]
    s = streak(store, today)
    from app.eval.twin_test import summary

    twin = summary(store)
    return {
        "day": today,
        "learned_count": len(new_facts),
        "new_facts": new_facts,
        "entries_today": entries_today,
        "training_examples": {"today": ex_today, "total": ex_total, "milestone": MILESTONE_EXAMPLES},
        "streak_days": s,
        "twin_score": {k: twin[k] for k in ("score", "last_test", "due", "fooled_rate")},
        "next_milestone": f"{ex_total} / {MILESTONE_EXAMPLES} approved examples until your first own model",
        "insight": insight(store, today, language),
    }
