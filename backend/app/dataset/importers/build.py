"""Turn a parsed import into entries (Phase 2 spec section 4).

- Only my own messages become entries, and so later the assistant side of examples.
- Other people's messages are used only as the context (the question) for my next reply,
  anonymized (names -> roles, contact details removed), and never stored as raw text.
- Imported entries keep their original date, are encrypted like every entry, and are
  marked with their import so the Journal and the nightly fact extraction skip them.
"""

from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timedelta

from app.daily.style import _lang
from app.dataset.anonymize import Person, anonymize, people_from_facts
from app.dataset.generator import MIN_SOURCE_CHARS
from app.security.redaction import _PLACEHOLDER, Redactor

TURN_GAP = timedelta(hours=1)  # my messages closer than this form one reply
CONTEXT_GAP = timedelta(hours=12)  # a reply older than this has no question
CONTEXT_CHARS = 800
CHUNK_CHARS = 3000


def _dt(s: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


def people_for(parsed: dict, owner: str | None, facts: list[dict], extra: list[Person] | None = None) -> list[Person]:
    """Known people from memory and the people map (with roles), plus everyone else in the chat (no role)."""
    known = list({p.name.lower(): p for p in [*(extra or []), *people_from_facts(facts)]}.values())
    by_name = {p.name.lower(): p for p in known}
    out = list(known)
    for key, name in parsed["senders"].items():
        if key == owner or parsed["kind"] != "chat" or not name.strip() or name.strip().startswith("+"):
            continue
        full, first = name.strip(), name.strip().split()[0]
        role = role_of(full, out)
        for candidate in (full, first):
            if len(candidate) >= 2 and candidate.lower() not in by_name:
                p = Person(candidate, role)
                by_name[candidate.lower()] = p
                out.append(p)
    return sorted(out, key=lambda p: -len(p.name))


def role_of(name: str, people: list[Person]) -> str:
    """The role memory knows for this person (by full name, else first name)."""
    by_name = {p.name.lower(): p.role for p in people}
    n = name.strip().lower()
    return by_name.get(n) or (by_name.get(n.split()[0], "") if n else "")


def clean_other(text: str, people: list[Person]) -> str:
    """Someone else's words, made safe to keep as context: names -> roles, and phone
    numbers, emails, IBANs, addresses etc. removed."""
    lang = "de" if _lang(text) == "de" else "en"
    text = anonymize(text, people, lang)
    text = _PLACEHOLDER.sub("[…]", Redactor().redact(text))
    return text[-CONTEXT_CHARS:].strip()


def clean_mine(text: str, people: list[Person]) -> str:
    """My own words: only other people's names are replaced (the import isn't about them)."""
    lang = "de" if _lang(text) == "de" else "en"
    return anonymize(text, people, lang)


def _chunks(text: str) -> list[str]:
    if len(text) <= CHUNK_CHARS:
        return [text]
    out, cur = [], ""
    for para in re.split(r"\n\s*\n", text):
        if cur and len(cur) + len(para) + 2 > CHUNK_CHARS:
            out.append(cur)
            cur = ""
        cur = f"{cur}\n\n{para}" if cur else para
        while len(cur) > CHUNK_CHARS:
            out.append(cur[:CHUNK_CHARS])
            cur = cur[CHUNK_CHARS:]
    if cur.strip():
        out.append(cur)
    return out


def build_items(parsed: dict, owner: str | None, people: list[Person]) -> tuple[list[dict], dict]:
    """(items, counts). Each item: {"text", "context", "date"}."""
    counts: Counter[str] = Counter()
    items: list[dict] = []
    msgs = parsed["messages"]
    for m in msgs:
        if m["type"] in ("system", "media", "deleted"):
            counts[m["type"]] += 1
    if parsed["kind"] == "docs":
        for m in msgs:
            if m["type"] != "text":
                continue
            if m["sender"] != owner:
                counts["not_mine"] += 1
                continue
            if len(m["text"].strip()) < MIN_SOURCE_CHARS:
                counts["too_short"] += 1
                continue
            ctx = clean_other(m["quote"], people) if m.get("quote") else None
            if ctx:
                counts["context"] += 1
            for part in _chunks(m["text"].strip()):
                items.append({"text": clean_mine(part, people), "context": ctx or None, "date": m["date"]})
        counts["kept"] = len(items)
        return items, dict(counts)

    # Chats: group consecutive messages of one sender into turns, per conversation.
    by_conv: dict[str, list[dict]] = {}
    for m in msgs:
        if m["sender"]:  # media/deleted messages carry no text but still end the other person's turn
            by_conv.setdefault(m["conv"], []).append(m)
    for conv_msgs in by_conv.values():
        turns: list[dict] = []
        for m in conv_msgs:
            t = _dt(m["date"])
            last = turns[-1] if turns else None
            texts = [m["text"]] if m["type"] == "text" else []
            if last and last["sender"] == m["sender"] and t and last["end"] and t - last["end"] <= TURN_GAP:
                last["texts"] += texts
                last["end"] = t
            else:
                turns.append({"sender": m["sender"], "texts": texts, "start": t, "end": t, "date": m["date"]})
        prev_other: dict | None = None
        for turn in turns:
            if turn["sender"] != owner:
                if prev_other is not None:
                    counts["others_dropped"] += len(prev_other["texts"])
                prev_other = turn
                continue
            text = "\n".join(turn["texts"]).strip()
            if not turn["texts"]:
                continue
            if len(text) < MIN_SOURCE_CHARS:
                counts["too_short"] += len(turn["texts"])
                continue
            ctx = None
            if prev_other and (
                not (turn["start"] and prev_other["end"]) or turn["start"] - prev_other["end"] <= CONTEXT_GAP
            ):
                ctx = clean_other("\n".join(prev_other["texts"]), people) or None if prev_other["texts"] else None
                counts["context"] += len(prev_other["texts"])
            elif prev_other:
                counts["others_dropped"] += len(prev_other["texts"])
            prev_other = None
            counts["mine"] += len(turn["texts"])
            items.append({"text": clean_mine(text, people), "context": ctx, "date": turn["date"]})
        if prev_other is not None:
            counts["others_dropped"] += len(prev_other["texts"])
    counts["kept"] = len(items)
    return items, dict(counts)


def preview(parsed: dict, owner: str | None, people: list[Person]) -> dict:
    msgs = parsed["messages"]
    dates = sorted(d for d in (m["date"] for m in msgs) if d)
    sender_counts = Counter(m["sender"] for m in msgs if m["sender"] and m["type"] == "text")
    items, counts = build_items(parsed, owner, people) if owner else ([], {})
    return {
        "source": parsed["source"],
        "kind": parsed["kind"],
        "messages": len(msgs),
        "date_from": dates[0][:10] if dates else None,
        "date_to": dates[-1][:10] if dates else None,
        "files": parsed["files"],
        "owner": owner,
        # Names are shown only so I can say which one is me; they're never stored.
        "senders": [
            {"key": k, "name": parsed["senders"].get(k, k), "count": c, "me": k == owner}
            for k, c in sender_counts.most_common(50)
        ]
        if parsed["kind"] == "chat" or parsed["source"] == "mbox"
        else [],
        "people": sorted(
            {
                Person(parsed["senders"][k], role_of(parsed["senders"][k], people)).phrase("en")
                for k in sender_counts
                if k != owner and k in parsed["senders"] and parsed["kind"] == "chat"
            }
        ),
        "counts": counts,
        "kept": len(items),
        "sample": [{"context": i["context"], "text": i["text"][:280]} for i in items[:3]],
    }
