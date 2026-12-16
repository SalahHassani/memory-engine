"""Goals (Phase 3 spec section 4).

- Goals are created by the user, or *suggested* by the twin from what the user keeps
  mentioning. A suggestion is never stored as a goal until the user confirms it.
- Suggestions come from goal-like facts (topic "goals") that were mentioned in at least
  MIN_MENTIONS entries. Everything is local: no extra AI call.
- New entries are linked to active goals as *suggestions* by meaning (local embeddings);
  the user confirms or unlinks them.
"""

from __future__ import annotations

import numpy as np

from app.dataset.schema import TOPICS
from app.db.store import now_iso

STATUSES = ("active", "paused", "done", "dropped")
AREAS = TOPICS
MIN_MENTIONS = 2
FIELDS = ("title", "why", "area", "target_date", "status", "next_step")


class GoalError(ValueError):
    pass


def _clean(fields: dict) -> dict:
    out = {k: v for k, v in fields.items() if k in FIELDS}
    if "title" in out:
        out["title"] = str(out["title"] or "").strip()[:200]
        if not out["title"]:
            raise GoalError("A goal needs a title.")
    for k in ("why", "next_step"):
        if k in out:
            out[k] = str(out[k] or "").strip()[:2000]
    if "area" in out and out["area"] not in AREAS:
        out["area"] = "other"
    if "status" in out and out["status"] not in STATUSES:
        raise GoalError("Unknown status.")
    if out.get("target_date"):
        from datetime import date

        try:
            date.fromisoformat(str(out["target_date"]))
        except ValueError:
            raise GoalError("Target date must look like 2027-06-30.") from None
    elif "target_date" in out:
        out["target_date"] = None
    return out


def create_goal(store, fields: dict, source_fact_id: int | None = None) -> dict:
    f = _clean(fields)
    if "title" not in f:
        raise GoalError("A goal needs a title.")
    now = now_iso()
    gid = store.x(
        "INSERT INTO goals (title, why, area, target_date, status, next_step, source_fact_id, created_at, updated_at) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (
            f["title"],
            f.get("why", ""),
            f.get("area", "other"),
            f.get("target_date"),
            f.get("status", "active"),
            f.get("next_step", ""),
            source_fact_id,
            now,
            now,
        ),
    )
    store.audit("goal.create", f"goal:{gid}")
    return get_goal(store, gid)  # type: ignore[return-value]


def update_goal(store, gid: int, fields: dict) -> dict | None:
    if not get_goal(store, gid):
        return None
    f = _clean(fields)
    if f:
        sets = ", ".join(f"{k}=?" for k in f)
        store.x(f"UPDATE goals SET {sets}, updated_at=? WHERE id=?", (*f.values(), now_iso(), gid))
        store.audit("goal.update", f"goal:{gid}", {"fields": sorted(f)})
    return get_goal(store, gid)


def delete_goal(store, gid: int) -> bool:
    n = store.one("SELECT COUNT(*) c FROM goals WHERE id=?", (gid,))["c"]
    store.x("DELETE FROM goals WHERE id=?", (gid,))
    if n:
        store.audit("goal.delete", f"goal:{gid}")
    return bool(n)


def get_goal(store, gid: int) -> dict | None:
    g = store.one("SELECT * FROM goals WHERE id=?", (gid,))
    if not g:
        return None
    links = store.q(
        "SELECT l.entry_id, l.status, l.score, e.created_at, substr(e.text, 1, 160) AS preview "
        "FROM goal_links l JOIN entries e ON e.id = l.entry_id WHERE l.goal_id=? AND l.status != 'unlinked' "
        "ORDER BY e.created_at DESC LIMIT 50",
        (gid,),
    )
    confirmed = [x for x in links if x["status"] == "confirmed"]
    return {
        **g,
        "links": links,
        "progress": {
            "linked_entries": len(confirmed),
            "suggested_links": len(links) - len(confirmed),
            "last_activity": confirmed[0]["created_at"][:10] if confirmed else None,
        },
    }


def list_goals(store, status: str | None = None) -> list[dict]:
    rows = store.q(
        "SELECT id FROM goals "
        + ("WHERE status=? " if status else "")
        + "ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'paused' THEN 1 WHEN 'done' THEN 2 ELSE 3 END, "
        "COALESCE(target_date, '9999'), id",
        (status,) if status else (),
    )
    return [g for r in rows if (g := get_goal(store, r["id"]))]


def active_goals(store) -> list[dict]:
    """For Future Me / Two Futures (steps 3 and 4)."""
    return store.q("SELECT * FROM goals WHERE status='active' ORDER BY COALESCE(target_date, '9999'), id")


# ---- suggestions from what the user keeps mentioning ---------------------------------
def _mentions(store, fact: dict) -> int:
    r = store.one(
        "SELECT COUNT(*) c FROM fact_history WHERE fact_id=? AND note LIKE 'reinforced by entry%'", (fact["id"],)
    )
    return 1 + (r["c"] if r else 0)


def _title(fact: dict) -> str:
    obj = fact["object"].strip()
    rel = fact["relation"].replace("_", " ").strip()
    if fact["subject"].lower() != "me":
        return f"{fact['subject']} {rel} {obj}"[:200]
    # "wants to / plans to / goal / dream": the object already says what the goal is
    if any(w in rel for w in ("want", "plan", "goal", "dream", "aim", "hope", "wish", "möchte", "will", "ziel")):
        return obj[:1].upper() + obj[1:200]
    return f"{rel[:1].upper()}{rel[1:]} {obj}"[:200]


def suggestions(store) -> list[dict]:
    """Goal-like facts mentioned in >= MIN_MENTIONS entries, not yet decided on. Nothing is
    saved here: accepting one creates the goal."""
    rows = store.q(
        "SELECT f.* FROM facts f LEFT JOIN goal_suggestion_decisions d ON d.fact_id = f.id "
        "WHERE f.topic='goals' AND f.status IN ('suggested','confirmed') AND f.sensitivity != 'secret' "
        "AND d.fact_id IS NULL AND NOT EXISTS (SELECT 1 FROM goals g WHERE g.source_fact_id = f.id) "
        "ORDER BY f.updated_at DESC LIMIT 50"
    )
    out = []
    for f in rows:
        n = _mentions(store, f)
        if n >= MIN_MENTIONS:
            out.append({"fact_id": f["id"], "title": _title(f), "mentions": n, "area": "other"})
    return sorted(out, key=lambda x: -x["mentions"])[:5]


def accept_suggestion(store, fact_id: int, edits: dict | None = None) -> dict:
    match = next((s for s in suggestions(store) if s["fact_id"] == fact_id), None)
    if not match:
        raise GoalError("That suggestion is no longer open.")
    goal = create_goal(store, {"title": match["title"], **(edits or {})}, source_fact_id=fact_id)
    store.x(
        "INSERT OR REPLACE INTO goal_suggestion_decisions (fact_id, decision, decided_at) VALUES (?, 'accepted', ?)",
        (fact_id, now_iso()),
    )
    return goal


def dismiss_suggestion(store, fact_id: int) -> None:
    store.x(
        "INSERT OR REPLACE INTO goal_suggestion_decisions (fact_id, decision, decided_at) VALUES (?, 'dismissed', ?)",
        (fact_id, now_iso()),
    )
    store.audit("goal.suggestion_dismissed", f"fact:{fact_id}")


# ---- linking entries to goals (suggestions the user confirms or unlinks) -------------
def link_entry(store, embedder, entry: dict, threshold: float) -> list[int]:
    """Suggest links from one entry to the active goals it is about. Never overrides a
    link the user already confirmed or unlinked."""
    text = (entry.get("text") or "").strip()
    goals = active_goals(store)
    if not text or not goals:
        return []
    vecs = embedder.embed([text] + [f"{g['title']}. {g['why']}" for g in goals])
    vecs = vecs / np.maximum(np.linalg.norm(vecs, axis=1, keepdims=True), 1e-9)
    sims = vecs[1:] @ vecs[0]
    linked = []
    for g, sim in zip(goals, sims, strict=True):
        if float(sim) >= threshold:
            store.x(
                "INSERT OR IGNORE INTO goal_links (goal_id, entry_id, status, score, created_at) "
                "VALUES (?, ?, 'suggested', ?, ?)",
                (g["id"], entry["id"], round(float(sim), 3), now_iso()),
            )
            linked.append(g["id"])
    return linked


def set_link(store, gid: int, entry_id: int, status: str) -> bool:
    if status not in ("confirmed", "unlinked"):
        raise GoalError("Unknown link status.")
    if not store.one("SELECT 1 FROM goals WHERE id=?", (gid,)) or not store.one(
        "SELECT 1 FROM entries WHERE id=?", (entry_id,)
    ):
        return False
    store.x(
        "INSERT INTO goal_links (goal_id, entry_id, status, created_at) VALUES (?,?,?,?) "
        "ON CONFLICT(goal_id, entry_id) DO UPDATE SET status=excluded.status",
        (gid, entry_id, status, now_iso()),
    )
    store.audit(f"goal.link_{status}", f"goal:{gid}", {"entry_id": entry_id})
    return True
