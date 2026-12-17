"""Daily and weekly rhythm (Phase 3 spec section 5): morning check-in, evening
reflection, weekly review. Everything here is built locally from the user's own data:
no AI call, nothing leaves the computer."""

from __future__ import annotations

import json
from datetime import date, timedelta

from app.db.store import now_iso

TEXT = {
    "en": {
        "morning": "What's the one thing you want to get done today?",
        "intention": "This morning you wanted to: “{x}”. How did it go?",
        "goal": "Did you move toward “{x}” today, even a little?",
        "area": "Tell me one small thing about {x} from today.",
        "fallback": "What was the best moment of today?",
        "event_today": "Today you had “{x}” in your calendar. How was it?",
        "event_yesterday": "Yesterday you had “{x}” in your calendar. How was it?",
        "weekly": "What do you want next week to look like?",
        "summary": "Saved {n} reflections. {learned} new things to confirm. Streak: {streak} days.",
    },
    "de": {
        "morning": "Was ist das eine, das du heute schaffen willst?",
        "intention": "Heute Morgen wolltest du: „{x}“. Wie lief es?",
        "goal": "Bist du heute „{x}“ ein Stück näher gekommen?",
        "area": "Erzähl mir eine kleine Sache zum Thema {x} von heute.",
        "fallback": "Was war der schönste Moment heute?",
        "event_today": "Heute stand „{x}“ in deinem Kalender. Wie war es?",
        "event_yesterday": "Gestern stand „{x}“ in deinem Kalender. Wie war es?",
        "weekly": "Wie soll deine nächste Woche aussehen?",
        "summary": "{n} Reflexionen gespeichert. {learned} neue Dinge zum Bestätigen. Serie: {streak} Tage.",
    },
}


def _t(lang: str) -> dict:
    return TEXT.get(lang, TEXT["en"])


def save_entry(ctx, kind: str, text: str) -> dict:
    """Same path as a normal journal entry: embed + (learn on save) extract in the background."""
    e = ctx.store.add_entry(kind, text.strip()[:20_000])
    ctx.jobs.enqueue("embed", {"entry_id": e["id"]})
    ctx.jobs.enqueue("extract", {"entry_id": e["id"]}, dedupe=True)
    return e


def _entries(store, kind: str, day: str) -> list[dict]:
    return store.q(
        "SELECT id, text FROM entries WHERE kind=? AND date(created_at,'localtime')=? ORDER BY id", (kind, day)
    )


def morning(store, today: str, lang: str) -> dict:
    from app.goals.service import active_goals

    yesterday = (date.fromisoformat(today) - timedelta(days=1)).isoformat()
    rep = store.one("SELECT report_json FROM daily_reports WHERE day=?", (yesterday,))
    steps = [{"goal": g["title"], "next_step": g["next_step"]} for g in active_goals(store) if g.get("next_step")][:2]
    done = _entries(store, "checkin", today)
    return {
        "question": _t(lang)["morning"],
        "goal_steps": steps,
        "yesterday": json.loads(rep["report_json"]) if rep else None,
        "done": bool(done),
        "intention": done[-1]["text"] if done else None,
    }


def evening_questions(store, today: str, lang: str) -> list[str]:
    """2-3 questions from today: the morning intention, a goal, the weakest coverage area."""
    from app.goals.service import active_goals
    from app.interview.coverage import LABELS, coverage

    t = _t(lang)
    qs = []
    intention = _entries(store, "checkin", today)
    if intention:
        qs.append(t["intention"].format(x=intention[-1]["text"][:200]))
    from app.capture.ics import recent_for_reflection

    ev = recent_for_reflection(store, today)
    if ev:
        qs.append(t[f"event_{ev['when']}"].format(x=ev["summary"][:120]))
    goals = active_goals(store)
    if goals:
        qs.append(t["goal"].format(x=goals[0]["title"]))  # the active goal with the nearest target date
    weakest = coverage(store, lang)["weakest"]
    if weakest:
        qs.append(t["area"].format(x=LABELS.get(lang, LABELS["en"]).get(weakest[0], weakest[0]).lower()))
    if len(qs) < 2:
        qs.append(t["fallback"])
    return qs[:3]


def evening(store, today: str, lang: str) -> dict:
    return {"questions": evening_questions(store, today, lang), "done": bool(_entries(store, "reflection", today))}


def save_reflection(ctx, answers: list[dict], lang: str) -> dict:
    """Answers become reflection entries; then 'Process today' runs and a one-line summary comes back."""
    from app.daily.consolidate import process_today

    saved = 0
    for a in answers:
        ans = str(a.get("answer") or "").strip()
        if ans:
            q = str(a.get("question") or "").strip()[:500]
            save_entry(ctx, "reflection", f"{q}\n{ans}" if q else ans)
            saved += 1
    result = process_today(ctx)
    rep = result["report"]
    line = _t(lang)["summary"].format(n=saved, learned=rep["learned_count"], streak=rep["streak_days"])
    return {"saved": saved, "summary": line, "report": rep}


def week_start(today: str) -> str:
    d = date.fromisoformat(today)
    return (d - timedelta(days=d.weekday())).isoformat()  # Monday


def build_weekly(store, today: str, lang: str) -> dict:
    from app.eval.twin_test import summary
    from app.goals.service import active_goals

    start = week_start(today)
    end = (date.fromisoformat(start) + timedelta(days=6)).isoformat()
    span = (start, end)
    highlights = [
        r["summary"]
        for r in store.q(
            "SELECT summary FROM episodes WHERE sensitivity != 'secret' AND date(created_at,'localtime') BETWEEN ? AND ? "
            "ORDER BY id DESC LIMIT 3",
            span,
        )
    ]
    goals = []
    for g in active_goals(store):
        n = store.one(
            "SELECT COUNT(*) c FROM goal_links l JOIN entries e ON e.id = l.entry_id WHERE l.goal_id=? "
            "AND l.status != 'unlinked' AND date(e.created_at,'localtime') BETWEEN ? AND ?",
            (g["id"], *span),
        )
        goals.append({"title": g["title"], "entries_this_week": n["c"] if n else 0, "next_step": g["next_step"]})
    moods = store.q(
        "SELECT date(created_at,'localtime') d, mood, COUNT(*) c FROM entries WHERE mood IS NOT NULL "
        "AND date(created_at,'localtime') BETWEEN ? AND ? GROUP BY d, mood ORDER BY d",
        span,
    )
    memories = store.q(
        "SELECT subject, relation, object FROM facts WHERE status='confirmed' AND sensitivity != 'secret' "
        "AND date(created_at,'localtime') BETWEEN ? AND ? ORDER BY confidence DESC, id DESC LIMIT 5",
        span,
    )
    waiting_facts = store.one("SELECT COUNT(*) c FROM facts WHERE status='suggested'")
    waiting_examples = store.one("SELECT COUNT(*) c FROM training_examples WHERE status='pending'")
    return {
        "week_start": start,
        "week_end": end,
        "highlights": highlights,
        "goals": goals,
        "mood_trend": moods,
        "top_memories": [f"{m['subject']} {m['relation'].replace('_', ' ')} {m['object']}" for m in memories],
        "facts_waiting": waiting_facts["c"] if waiting_facts else 0,
        "examples_waiting": waiting_examples["c"] if waiting_examples else 0,
        "twin_test_due": summary(store)["due"],
        "question": _t(lang)["weekly"],
    }


def save_weekly(ctx, today: str, lang: str, answer: str) -> dict:
    report = build_weekly(ctx.store, today, lang)
    answer = answer.strip()[:4000]
    ctx.store.x(
        "INSERT INTO weekly_reports (week_start, created_at, report_json, answer) VALUES (?,?,?,?) "
        "ON CONFLICT(week_start) DO UPDATE SET created_at=excluded.created_at, report_json=excluded.report_json, "
        "answer=excluded.answer",
        (report["week_start"], now_iso(), json.dumps(report, ensure_ascii=False), answer),
    )
    if answer:
        save_entry(ctx, "reflection", f"{report['question']}\n{answer}")
    ctx.store.audit("weekly.save", report["week_start"])
    return {**report, "answer": answer}


def list_weekly(store, limit: int = 12) -> list[dict]:
    return [
        {**json.loads(r["report_json"]), "answer": r["answer"], "created_at": r["created_at"]}
        for r in store.q("SELECT * FROM weekly_reports ORDER BY week_start DESC LIMIT ?", (limit,))
    ]
