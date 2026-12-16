"""Contradictions (Phase 4 spec 3.5): the twin notices when something I say now doesn't
match what I said earlier, and asks kindly instead of silently overwriting.

Two kinds, found locally when a new fact is merged (no AI call):
- single_value: a relation that has one current value (lives_in, works_as, ...) got a new one.
- opposite: likes X <-> dislikes X, loves <-> hates, wants <-> doesn't want.

My answer keeps memory true and becomes `correction` data:
- changed:  the new fact is confirmed, the old one becomes outdated (history kept);
- old_true: the new fact is rejected, the old one confirmed;
- both:     both stay (e.g. two jobs);  dismissed: nothing changes.
If I explain in my own words, that explanation is the correction example's answer.
Secret facts never produce a question or an example.
"""

from __future__ import annotations

from datetime import datetime

from app.db.store import now_iso

OPPOSITES = {
    "likes": "dislikes",
    "dislikes": "likes",
    "loves": "hates",
    "hates": "loves",
    "enjoys": "dislikes",
    "wants": "does_not_want",
    "does_not_want": "wants",
    "agrees_with": "disagrees_with",
    "disagrees_with": "agrees_with",
}
MONTHS = {
    "en": ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
           "November", "December"],
    "de": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September", "Oktober",
           "November", "Dezember"],
}  # fmt: skip
QUESTION = {
    "en": {
        "single_value": "In {when} you said {old}. Now you said {new}. Did something change?",
        "opposite": "In {when} you said {old}. Now you said {new}. Did something change?",
    },
    "de": {
        "single_value": "Im {when} hast du gesagt: {old}. Jetzt sagst du: {new}. Hat sich etwas geändert?",
        "opposite": "Im {when} hast du gesagt: {old}. Jetzt sagst du: {new}. Hat sich etwas geändert?",
    },
}
TEMPLATE_ANSWER = {
    "en": {"changed": "Yes, that changed. Now: {new}.", "old_true": "No, that's not right. Still: {old}."},
    "de": {
        "changed": "Ja, das hat sich geändert. Jetzt: {new}.",
        "old_true": "Nein, das stimmt nicht. Weiterhin: {old}.",
    },
}


def _norm(s: str) -> str:
    return " ".join(str(s or "").split()).lower()


def readable(f: dict, language: str = "en") -> str:
    me = f["subject"].lower() in ("me", "i", "ich")
    rel = f["relation"].replace("_", " ")
    if me:
        subject = "ich" if language == "de" else "you"
        rel = {"lives in": "live in", "works as": "work as", "works at": "work at", "likes": "like",
               "dislikes": "dislike", "loves": "love", "hates": "hate", "wants": "want",
               "has": "have", "studies at": "study at"}.get(rel, rel) if language != "de" else rel  # fmt: skip
        return f"{subject} {rel} {f['object']}"
    return f"{f['subject']} {rel} {f['object']}"


def _when(iso: str, language: str) -> str:
    try:
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    except ValueError:
        return iso[:10]
    month = MONTHS.get(language, MONTHS["en"])[d.month - 1]
    return month if d.year == datetime.now().year else f"{month} {d.year}"


def _live(store, sql: str, params: tuple) -> list[dict]:
    return store.q(sql + " AND status IN ('suggested','confirmed') AND sensitivity != 'secret'", params)


def detect(store, new: dict) -> list[int]:
    """Open a contradiction for each live earlier fact that the new fact contradicts."""
    if new.get("sensitivity") == "secret":
        return []
    from app.memory.facts import SINGLE_VALUED

    found: list[tuple[int, str]] = []
    if new["relation"] in SINGLE_VALUED:
        for old in _live(
            store,
            "SELECT * FROM facts WHERE lower(subject)=? AND relation=? AND id != ? AND lower(object) != ?",
            (_norm(new["subject"]), new["relation"], new["id"], _norm(new["object"])),
        ):
            found.append((old["id"], "single_value"))
    opp = OPPOSITES.get(new["relation"])
    if opp:
        for old in _live(
            store,
            "SELECT * FROM facts WHERE lower(subject)=? AND relation=? AND lower(object)=? AND id != ?",
            (_norm(new["subject"]), opp, _norm(new["object"]), new["id"]),
        ):
            found.append((old["id"], "opposite"))
    ids = []
    for old_id, kind in found:
        cid = store.x(
            "INSERT OR IGNORE INTO contradictions (old_fact_id, new_fact_id, kind, created_at) VALUES (?,?,?,?)",
            (old_id, new["id"], kind, now_iso()),
        )
        if cid:
            ids.append(cid)
    return ids


def _view(store, r: dict, language: str) -> dict | None:
    old, new = store.get_fact(r["old_fact_id"]), store.get_fact(r["new_fact_id"])
    if not old or not new:
        return None
    q = QUESTION.get(language, QUESTION["en"])[r["kind"]].format(
        when=_when(old.get("valid_from") or old["created_at"], language),
        old=readable(old, language),
        new=readable(new, language),
    )
    return {"id": r["id"], "kind": r["kind"], "status": r["status"], "question": q, "old": old, "new": new}


def open_items(store, language: str = "en", limit: int = 5) -> list[dict]:
    rows = store.q("SELECT * FROM contradictions WHERE status='open' ORDER BY id LIMIT ?", (limit,))
    return [v for r in rows if (v := _view(store, r, language))]


def resolve(store, cid: int, outcome: str, answer: str | None = None, language: str = "en") -> dict:
    from app.dataset.schema import FACT_TOPIC_TO_AREA, system_message
    from app.memory.facts import supersede_on_confirm

    r = store.one("SELECT * FROM contradictions WHERE id=?", (cid,))
    if not r:
        raise LookupError(cid)
    if r["status"] != "open":
        raise ValueError("already answered")
    if outcome not in ("changed", "old_true", "both", "dismissed"):
        raise ValueError(outcome)
    view = _view(store, r, language)
    if view is None:
        raise LookupError(cid)
    old, new = view["old"], view["new"]
    example_id = None
    if outcome == "changed":
        f = store.update_fact(new["id"], note="confirmed: things changed", status="confirmed",
                              confidence=max(0.9, new["confidence"]))  # fmt: skip
        if new["relation"] in OPPOSITES:  # likes -> dislikes: the old opinion is history now
            store.update_fact(
                old["id"], note=f"changed, see fact {new['id']}", status="outdated", valid_to=now_iso()[:10]
            )
        else:
            supersede_on_confirm(store, f)
    elif outcome == "old_true":
        store.update_fact(new["id"], note="user: not true, the earlier fact still holds", status="rejected")
        store.update_fact(old["id"], status="confirmed", confidence=max(0.9, old["confidence"]))
    if outcome in ("changed", "old_true"):
        text = (answer or "").strip() or TEMPLATE_ANSWER.get(language, TEMPLATE_ANSWER["en"])[outcome].format(
            new=readable(new, language), old=readable(old, language)
        )
        from app.dataset.anonymize import anonymize
        from app.memory.people import all_people

        people = all_people(store)
        messages = [
            system_message(store.get_settings().get("user_name")),
            {"role": "user", "content": anonymize(view["question"], people, language)},
            {"role": "assistant", "content": anonymize(text, people, language)},
        ]
        example_id = store.add_training_example(
            messages,
            "correction",
            new.get("source_entry_id"),
            quality=0.9,
            actor="user",
            topic=FACT_TOPIC_TO_AREA.get(new.get("topic") or "other", "other"),
            language=language if language in ("de", "en") else "en",
            source_kind="correction",
            generator="none",
            origin_quality="own_words" if (answer or "").strip() else "light_edit",
        )
    store.x(
        "UPDATE contradictions SET status=?, answer=?, example_id=?, resolved_at=? WHERE id=?",
        (outcome, (answer or "").strip() or None, example_id, now_iso(), cid),
    )
    return {
        "id": cid,
        "status": outcome,
        "example_id": example_id,
        "old_fact_id": old["id"],
        "new_fact_id": new["id"],
    }
