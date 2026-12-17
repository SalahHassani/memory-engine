"""Fact extraction (AI) + local merge rules. New facts are always 'suggested'
until the user confirms them."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import date

from app.ai.client import parse_json_text
from app.ai.prompts import EXTRACTION, EXTRACTION_SCHEMA, TOPICS, build_extraction_user

# Relations that can only have one current value: a new value contradicts the old.
SINGLE_VALUED = {
    "lives_in",
    "works_as",
    "works_at",
    "studies_at",
    "is_named",
    "age",
    "relationship_status",
    "is_married_to",
    "has_job",
}


@dataclass
class ExtractedFact:
    subject: str
    relation: str
    object: str
    topic: str = "other"
    confidence: float = 0.5
    sensitivity: str = "normal"
    valid_from: str | None = None


@dataclass
class Extraction:
    facts: list[ExtractedFact] = field(default_factory=list)
    episode_summary: str | None = None
    episode_date: str | None = None
    mood: str | None = None
    errors: list[str] = field(default_factory=list)


def _clean(s) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()


def normalize_relation(rel: str) -> str:
    rel = re.sub(r"[^\w]+", "_", _clean(rel).lower()).strip("_")
    return rel[:60] or "related_to"


def _iso_date(s) -> str | None:
    if not s:
        return None
    try:
        return date.fromisoformat(str(s)[:10]).isoformat()
    except ValueError:
        return None


def parse_extraction(raw, default_date: str | None = None) -> Extraction:
    """Accepts the model's JSON (string or already-parsed) and returns validated facts.
    Bad items are skipped with an error note instead of failing the whole entry."""
    out = Extraction()
    if isinstance(raw, str):
        try:
            raw = parse_json_text(raw)
        except (json.JSONDecodeError, ValueError):
            out.errors.append("response was not valid JSON")
            return out
    if not isinstance(raw, dict):
        out.errors.append("response was not a JSON object")
        return out
    seen = set()
    for i, item in enumerate(raw.get("facts") or []):
        if not isinstance(item, dict):
            out.errors.append(f"fact {i}: not an object")
            continue
        s, r, o = _clean(item.get("subject")), normalize_relation(item.get("relation", "")), _clean(item.get("object"))
        if not s or not o or not item.get("relation"):
            out.errors.append(f"fact {i}: missing subject/relation/object")
            continue
        if s.lower() in ("i", "ich", "user", "the user", "myself"):
            s = "me"
        try:
            conf = float(item.get("confidence", 0.5))
        except (TypeError, ValueError):
            conf = 0.5
        conf = min(1.0, max(0.0, conf))
        topic = str(item["topic"]) if item.get("topic") in TOPICS else "other"
        sens = str(item["sensitivity"]) if item.get("sensitivity") in ("normal", "private", "secret") else "normal"
        if topic == "health" and sens == "normal":
            sens = "private"
        key = (s.lower(), r, o.lower())
        if key in seen:
            continue
        seen.add(key)
        out.facts.append(
            ExtractedFact(s[:200], r, o[:500], topic, round(conf, 3), sens, _iso_date(item.get("valid_from")))
        )
    ep = raw.get("episode")
    if isinstance(ep, dict) and _clean(ep.get("summary")):
        out.episode_summary = _clean(ep["summary"])[:1000]
        out.episode_date = _iso_date(ep.get("happened_on")) or default_date
    mood = raw.get("mood")
    out.mood = _clean(mood)[:40] or None if isinstance(mood, str) else None
    return out


def _norm(s: str) -> str:
    return _clean(s).lower()


def merge_fact(store, f: ExtractedFact, source_entry_id: int | None) -> tuple[str, dict | None]:
    """Returns (action, fact). action: added | reinforced | skipped_rejected."""
    existing = store.q(
        "SELECT * FROM facts WHERE lower(subject)=? AND relation=? AND lower(object)=?",
        (_norm(f.subject), f.relation, _norm(f.object)),
    )
    for e in existing:
        if e["status"] == "rejected":
            return "skipped_rejected", e
    live = [e for e in existing if e["status"] in ("suggested", "confirmed")]
    if live:
        e = live[0]
        new_conf = round(min(0.99, 1 - (1 - e["confidence"]) * (1 - f.confidence)), 3)
        store.update_fact(e["id"], actor="system", note=f"reinforced by entry {source_entry_id}", confidence=new_conf)
        return "reinforced", store.get_fact(e["id"])
    new = store.add_fact(
        f.subject,
        f.relation,
        f.object,
        topic=f.topic,
        confidence=f.confidence,
        sensitivity=f.sensitivity,
        source_entry_id=source_entry_id,
        valid_from=f.valid_from,
    )
    if f.relation in SINGLE_VALUED:
        for old in store.q(
            "SELECT * FROM facts WHERE lower(subject)=? AND relation=? AND id != ? "
            "AND status IN ('suggested','confirmed')",
            (_norm(f.subject), f.relation, new["id"]),
        ):
            store.update_fact(
                old["id"],
                actor="system",
                note=f"contradicted by fact {new['id']}",
                confidence=round(old["confidence"] * 0.6, 3),
            )
    from app.memory.contradictions import detect

    detect(store, new)  # ask kindly instead of silently overwriting (Phase 4 spec 3.5)
    return "added", new


def supersede_on_confirm(store, fact: dict) -> list[int]:
    """When the user confirms a single-valued fact, older values become 'outdated' (history kept)."""
    changed: list[int] = []
    if fact["relation"] not in SINGLE_VALUED:
        return changed
    since = fact["valid_from"] or date.today().isoformat()
    for old in store.q(
        "SELECT * FROM facts WHERE lower(subject)=? AND relation=? AND id != ? AND status IN ('suggested','confirmed')",
        (_norm(fact["subject"]), fact["relation"], fact["id"]),
    ):
        store.update_fact(
            old["id"], actor="system", note=f"replaced by fact {fact['id']}", status="outdated", valid_to=since
        )
        changed.append(old["id"])
    return changed


def extract_entry(store, ai, retriever, config, entry: dict) -> dict:
    """Run extraction for one entry; returns a summary. Secret entries never leave the machine."""
    if entry["sensitivity"] == "secret":
        store.update_entry(entry["id"], actor="system", status="processed")
        return {"entry_id": entry["id"], "skipped": "secret"}
    if not entry["text"].strip():
        store.update_entry(entry["id"], actor="system", status="processed")
        return {"entry_id": entry["id"], "skipped": "empty"}
    entry_date = entry["created_at"][:10]
    res = ai.complete(
        task="extract_facts",
        model=config.extraction_model,
        system=EXTRACTION,
        messages=[{"role": "user", "content": build_extraction_user(entry["text"], entry_date)}],
        schema=EXTRACTION_SCHEMA,
        max_tokens=4000,
        effort="low",
    )
    ex = parse_extraction(res.data if res.data is not None else res.text, default_date=entry_date)
    actions = {"added": 0, "reinforced": 0, "skipped_rejected": 0}
    new_ids = []
    for f in ex.facts:
        action, fact = merge_fact(store, f, entry["id"])
        actions[action] += 1
        if fact and action != "skipped_rejected":
            retriever.index_fact(fact)
            if action == "added":
                new_ids.append(fact["id"])
    if ex.episode_summary:
        sens = "secret" if entry["sensitivity"] == "secret" else entry["sensitivity"]
        ep_id = store.add_episode(entry["id"], ex.episode_date or entry_date, ex.episode_summary, sens)
        retriever.index_episode(ep_id, ex.episode_summary)
    store.update_entry(entry["id"], actor="system", status="processed", mood=ex.mood)
    return {"entry_id": entry["id"], **actions, "new_fact_ids": new_ids, "errors": ex.errors}


CORRECTION_TEXT = {
    "en": ("Is this right about you: {old}?", "No, that's wrong. Actually: {new}."),
    "de": ("Stimmt das über dich: {old}?", "Nein, das stimmt nicht. Eigentlich: {new}."),
}


def _readable(f: dict) -> str:
    subject = "I" if f["subject"].lower() == "me" else f["subject"]
    return f"{subject} {f['relation'].replace('_', ' ')} {f['object']}"


def correction_example(store, old: dict, new: dict, language: str = "en") -> int | None:
    """Spec section 8, 'corrections teach it': a user correction of a fact becomes a
    high-value training example (built locally, no AI call, waits for review).
    Secret facts never become examples."""
    if "secret" in (old["sensitivity"], new["sensitivity"]):
        return None
    if all(_norm(old[k]) == _norm(new[k]) for k in ("subject", "relation", "object")):
        return None
    from app.dataset.schema import FACT_TOPIC_TO_AREA, system_message

    q, a = CORRECTION_TEXT.get(language, CORRECTION_TEXT["en"])
    messages = [
        system_message(store.get_settings().get("user_name")),
        {"role": "user", "content": q.format(old=_readable(old))},
        {"role": "assistant", "content": a.format(new=_readable(new))},
    ]
    return store.add_training_example(
        messages,
        "correction",
        new.get("source_entry_id"),
        quality=0.9,
        actor="user",
        topic=FACT_TOPIC_TO_AREA.get(new.get("topic") or "other", "other"),
        language=language if language in ("de", "en") else "en",
        source_kind="correction",
        generator="local",
    )
