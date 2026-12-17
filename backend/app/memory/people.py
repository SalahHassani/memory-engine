"""People map (Phase 4 spec 3.5, 6, 9): the people in my life as roles plus names.

Names (display_name) stay on this machine: they are shown to me, but every training
example replaces them with the role ("my sister"), whether the name came from a fact or
was added here by hand. A person I remove from the map is only hidden, so their name is
still kept out of examples.
"""

from __future__ import annotations

from app.dataset.anonymize import GERMAN_FEMININE, ROLE_DE, Person, people_from_facts
from app.db.store import now_iso


def sync_from_facts(store) -> None:
    ts = now_iso()
    for p in people_from_facts(store.list_facts()):
        row = store.one("SELECT id, role FROM people WHERE lower(display_name)=?", (p.name.lower(),))
        if row is None:
            store.x(
                "INSERT OR IGNORE INTO people (role, display_name, source, created_at, updated_at) "
                "VALUES (?,?,'facts',?,?)",
                (p.role, p.name, ts, ts),
            )
        elif not row["role"] and p.role:
            store.x("UPDATE people SET role=?, updated_at=? WHERE id=?", (p.role, ts, row["id"]))


def all_people(store) -> list[Person]:
    """Everyone whose name must never appear in an example (hidden ones included)."""
    out = {p.name.lower(): p for p in people_from_facts(store.list_facts())}
    for r in store.q("SELECT role, display_name FROM people"):
        name = r["display_name"].strip()
        if name:
            out.setdefault(name.lower(), Person(name, r["role"] or ""))
    return sorted(out.values(), key=lambda p: -len(p.name))


def _mentions(store, name: str) -> int:
    phrase = '"' + name.replace('"', "") + '"'
    try:
        r = store.one("SELECT COUNT(*) AS n FROM search_fts WHERE search_fts MATCH ? AND rowid % 4 = 1", (phrase,))
    except Exception:  # noqa: BLE001 (odd characters in a name: just no count)
        return 0
    return int(r["n"]) if r else 0


def list_people(store) -> list[dict]:
    sync_from_facts(store)
    rows = store.q("SELECT * FROM people WHERE hidden=0 ORDER BY display_name COLLATE NOCASE")
    return [{**r, "mentions": _mentions(store, r["display_name"])} for r in rows]


def add(store, name: str, role: str = "", notes: str = "") -> dict:
    ts = now_iso()
    existing = store.one("SELECT id FROM people WHERE lower(display_name)=?", (name.strip().lower(),))
    if existing:
        store.x("UPDATE people SET hidden=0, role=?, notes=?, updated_at=? WHERE id=?",
                (role.strip().lower(), notes.strip(), ts, existing["id"]))  # fmt: skip
        pid = existing["id"]
    else:
        pid = store.x(
            "INSERT INTO people (role, display_name, notes, source, created_at, updated_at) VALUES (?,?,?,'user',?,?)",
            (role.strip().lower(), name.strip(), notes.strip(), ts, ts),
        )
    return store.one("SELECT * FROM people WHERE id=?", (pid,)) or {}


def update(store, pid: int, **fields) -> dict | None:
    allowed = {k: v for k, v in fields.items() if k in ("role", "display_name", "notes") and v is not None}
    if not store.one("SELECT id FROM people WHERE id=?", (pid,)):
        return None
    if "role" in allowed:
        allowed["role"] = str(allowed["role"]).strip().lower()
    for k, v in allowed.items():
        store.x(f"UPDATE people SET {k}=?, updated_at=? WHERE id=?", (str(v).strip(), now_iso(), pid))
    return store.one("SELECT * FROM people WHERE id=?", (pid,))


def hide(store, pid: int, hidden: bool = True) -> bool:
    if not store.one("SELECT id FROM people WHERE id=?", (pid,)):
        return False
    store.x("UPDATE people SET hidden=?, updated_at=? WHERE id=?", (int(hidden), now_iso(), pid))
    return True


def _role_phrase(role: str, language: str) -> str:
    if language == "de":
        r = ROLE_DE.get(role, role)
        return f"{'deine' if r in GERMAN_FEMININE else 'dein'} {r.capitalize()}"
    return f"your {role}"


def question_for(person: dict, language: str = "en") -> str:
    name, role = person["display_name"], person["role"]
    if language == "de":
        return (
            f"Erzähl mir von {name}, {_role_phrase(role, 'de')}."
            if role
            else f"Erzähl mir von {name}. Wer ist das für dich?"
        )
    return (
        f"Tell me about {name}, {_role_phrase(role, 'en')}." if role else f"Tell me about {name}. Who are they to you?"
    )


def next_person(store, language: str = "en") -> dict | None:
    """One person at a time: never asked first, then the one asked longest ago, most mentioned first."""
    people = list_people(store)
    if not people:
        return None
    people.sort(key=lambda p: (p["asked_at"] is not None, p["asked_at"] or "", -p["mentions"]))
    p = people[0]
    return {"person": p, "question": question_for(p, language)}


def answer(s, pid: int, text: str, sensitivity: str = "normal") -> dict:
    store = s.store
    p = store.one("SELECT * FROM people WHERE id=?", (pid,))
    if not p:
        raise LookupError(pid)
    language = store.get_settings().get("language", "en")
    e = store.add_entry("reflection", text.strip(), sensitivity=sensitivity, context=question_for(p, language))
    store.x("UPDATE people SET asked_at=?, updated_at=? WHERE id=?", (now_iso(), now_iso(), pid))
    if getattr(s, "jobs", None) is not None:
        s.jobs.enqueue("embed", {"entry_id": e["id"]})
        s.jobs.enqueue("extract", {"entry_id": e["id"]}, dedupe=True)
    return {"entry": e}
