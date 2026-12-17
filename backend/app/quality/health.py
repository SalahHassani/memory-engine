"""Data Health (Phase 4 spec 5): how my dataset grows and where it is weak.

Everything here is a read-only summary of local data; it is fast enough for 10k entries
because each number is one grouped query.
"""

from __future__ import annotations

import math
from datetime import date, timedelta

from app.interview.coverage import coverage

TRIAL = 300  # approved examples for a first trial fine-tune (Phase 6)
RECOMMENDED = 1000
OWN_WORDS_TARGET = 0.6
WEEKS = 12
PACE_DAYS = 28

SOURCES = ("journal", "voice", "photo", "life_story", "opinions", "practice", "imports", "chat")
_ENTRY_SOURCE = {
    "text": "journal",
    "checkin": "journal",
    "reflection": "journal",
    "link": "journal",
    "daily_question": "journal",
    "voice": "voice",
    "talk_walk": "voice",
    "photo": "photo",
    "life_story": "life_story",
    # opinion and practice entries are counted from their own tables (taps without a
    # "why" have no entry), so they are skipped here to avoid counting twice.
}
_WEEK = "date({col}, 'localtime', 'weekday 0', '-6 days')"  # Monday of that week


def _monday(d: date) -> date:
    return d - timedelta(days=d.weekday())


def _weekly(store, since: str) -> list[dict]:
    rows: list[tuple[str, str, int]] = []
    for r in store.q(
        f"SELECT kind, {_WEEK.format(col='created_at')} AS wk, COUNT(*) c FROM entries "
        "WHERE created_at >= ? GROUP BY kind, wk",
        (since,),
    ):
        if r["kind"] in _ENTRY_SOURCE:
            rows.append((_ENTRY_SOURCE[r["kind"]], r["wk"], r["c"]))
    extra = {
        "opinions": ("SELECT {wk} AS wk, COUNT(*) c FROM opinion_answers "
                     "WHERE answer != 'skip' AND created_at >= ? GROUP BY wk", "created_at"),
        "practice": ("SELECT {wk} AS wk, COUNT(*) c FROM practice_answers "
                     "WHERE status='answered' AND answered_at >= ? GROUP BY wk", "answered_at"),
        "imports": ("SELECT {wk} AS wk, COUNT(*) c FROM training_examples "
                    "WHERE source_kind='import' AND created_at >= ? GROUP BY wk", "created_at"),
        "chat": ("SELECT {wk} AS wk, COUNT(*) c FROM messages WHERE role='user' AND created_at >= ? GROUP BY wk",
                 "created_at"),
    }  # fmt: skip
    for src, (sql, col) in extra.items():
        for r in store.q(sql.format(wk=_WEEK.format(col=col)), (since,)):
            rows.append((src, r["wk"], r["c"]))
    start = _monday(date.today()) - timedelta(weeks=WEEKS - 1)
    weeks = [(start + timedelta(weeks=i)).isoformat() for i in range(WEEKS)]
    grid = {w: dict.fromkeys(SOURCES, 0) for w in weeks}
    for src, wk, c in rows:
        if wk in grid:
            grid[wk][src] += c
    return [{"week": w, "by_source": grid[w], "total": sum(grid[w].values())} for w in weeks]


def _meter(store) -> dict:
    approved = store.one("SELECT COUNT(*) c FROM training_examples WHERE status='approved'")["c"]
    since = (date.today() - timedelta(days=PACE_DAYS)).isoformat()
    recent = store.one(
        "SELECT COUNT(*) c FROM training_examples WHERE status='approved' AND "
        "date(COALESCE(reviewed_at, created_at), 'localtime') >= ?",
        (since,),
    )["c"]
    per_week = round(recent / (PACE_DAYS / 7), 1)

    def weeks_to(goal: int) -> int | None:
        if approved >= goal:
            return 0
        return math.ceil((goal - approved) / per_week) if per_week > 0 else None

    return {
        "approved": approved,
        "trial": TRIAL,
        "recommended": RECOMMENDED,
        "per_week": per_week,
        "weeks_to_trial": weeks_to(TRIAL),
        "weeks_to_recommended": weeks_to(RECOMMENDED),
    }


def _people(store) -> dict:
    rows = store.q("SELECT role, notes, asked_at FROM people WHERE hidden=0")
    roles: dict[str, int] = {}
    for r in rows:
        key = r["role"] or "?"
        roles[key] = roles.get(key, 0) + 1
    untold = sum(1 for r in rows if not r["notes"].strip() and not r["asked_at"])
    return {"total": len(rows), "roles": roles, "untold": untold}


def _languages(store) -> dict[str, int]:
    out = {r["language"]: r["c"] for r in store.q(
        "SELECT language, COUNT(*) c FROM training_examples WHERE status='approved' GROUP BY language")}  # fmt: skip
    if not out:  # nothing approved yet: what I captured
        out = {r["value"]: r["c"] for r in store.q(
            "SELECT value, COUNT(*) c FROM entry_tags WHERE kind='language' AND status!='dismissed' GROUP BY value")}  # fmt: skip
    return out


def _suggestions(store, cov: dict, totals: dict, people: dict) -> list[dict]:
    """At most three one-tap suggestions, most useful first."""
    out: list[dict] = []
    cells = {c["area"]: c for c in cov["areas"]}
    for area in cov["weakest"][:2]:
        has = store.one(
            "SELECT 1 x FROM practice_scenarios p WHERE area=? AND NOT EXISTS "
            "(SELECT 1 FROM practice_answers a WHERE a.scenario_id=p.id) LIMIT 1",
            (area,),
        )
        if has:
            out.append({"kind": "practice", "area": area, "label": cells[area]["label"]})
        else:
            out.append({"kind": "interview", "area": area, "label": cells[area]["label"]})
    ratio = totals["own_words_ratio"]
    if ratio is not None and ratio < OWN_WORDS_TARGET:
        out.insert(0, {"kind": "own_words", "ratio": ratio})
    if people["untold"]:
        out.append({"kind": "people", "n": people["untold"]})
    return out[:3]


def health(store, language: str = "en") -> dict:
    voice_sec = store.one(
        "SELECT COALESCE(SUM(m.duration), 0) s FROM entries e JOIN media m ON m.id = e.media_id "
        "WHERE e.kind IN ('voice','talk_walk')"
    )["s"]
    by_origin = {r["origin_quality"]: r["c"] for r in store.q(
        "SELECT origin_quality, COUNT(*) c FROM training_examples WHERE status='approved' GROUP BY origin_quality")}  # fmt: skip
    approved = sum(by_origin.values())
    totals = {
        "entries": store.one("SELECT COUNT(*) c FROM entries")["c"],
        "voice_minutes": round(float(voice_sec) / 60, 1),
        "photos": store.one("SELECT COUNT(*) c FROM entries WHERE kind='photo'")["c"],
        "approved": approved,
        "own_words_ratio": round(by_origin.get("own_words", 0) / approved, 3) if approved else None,
        "own_words_target": OWN_WORDS_TARGET,
    }
    since = (_monday(date.today()) - timedelta(weeks=WEEKS)).isoformat()
    cov = coverage(store, language)
    people = _people(store)
    return {
        "totals": totals,
        "weekly": _weekly(store, since),
        "sources": list(SOURCES),
        "coverage": cov,
        "people": people,
        "languages": _languages(store),
        "meter": _meter(store),
        "suggestions": _suggestions(store, cov, totals, people),
    }
