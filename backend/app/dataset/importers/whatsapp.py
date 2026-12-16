"""WhatsApp chat export (.txt, or the .zip with _chat.txt). Android and iOS formats,
English and German, day/month or month/day dates."""

from __future__ import annotations

import re
from datetime import datetime

from app.dataset.importers import Files, ImportFormatError, decode, expand_zips, guess_owner

# "31.12.23, 21:41 - Name: text" | "12/31/23, 9:41 PM - Name: text" | "[31.12.23, 21:41:05] Name: text"
LINE = re.compile(
    r"^‎?\[?(?P<date>\d{1,4}[./-]\d{1,2}[./-]\d{1,4}),?\s+(?P<time>\d{1,2}[:.]\d{2}(?:[:.]\d{2})?)"
    r"(?:\s?(?P<ampm>[AaPp]\.?\s?[Mm]\.?))?\]?\s?(?:-|–)?\s?(?P<rest>.*)$"
)
MEDIA = re.compile(
    r"^‎?(?:<Media omitted>|<Medien ausgelassen>|<Medien weggelassen>|(?:image|video|audio|sticker|GIF|document)"
    r" omitted|(?:Bild|Video|Audio|Sticker|GIF|Dokument) weggelassen|.*\(file attached\)|.*\(Datei angehängt\))$",
    re.I,
)
DELETED = re.compile(
    r"^‎?(?:This message was deleted|You deleted this message|Diese Nachricht wurde gelöscht|"
    r"Du hast diese Nachricht gelöscht)\.?$",
    re.I,
)


def _want(name: str) -> bool:
    return name.lower().endswith(".txt")


def _day_first(dates: list[str]) -> bool:
    for d in dates:
        parts = re.split(r"[./-]", d)
        if len(parts[0]) == 4:
            return False  # ISO-like y-m-d handled separately
        a, b = int(parts[0]), int(parts[1])
        if a > 12:
            return True
        if b > 12:
            return False
    return "." in (dates[0] if dates else ".")  # German exports use dots and day first


def _parse_dt(date: str, time: str, ampm: str | None, day_first: bool) -> str | None:
    parts = [int(p) for p in re.split(r"[./-]", date)]
    if len(str(re.split(r"[./-]", date)[0])) == 4:
        y, m, d = parts
    elif day_first:
        d, m, y = parts
    else:
        m, d, y = parts
    if y < 100:
        y += 2000
    tparts = [int(p) for p in re.split(r"[:.]", time)]
    hh, mm = tparts[0], tparts[1]
    ss = tparts[2] if len(tparts) > 2 else 0
    if ampm:
        pm = ampm.lower().startswith("p")
        hh = (hh % 12) + (12 if pm else 0)
    try:
        return datetime(y, m, d, hh, mm, ss).astimezone().isoformat(timespec="seconds")
    except ValueError:
        return None


def parse(files: Files, owner_name: str | None = None) -> dict:
    texts, skipped = expand_zips(files, _want)
    if not texts:
        raise ImportFormatError("No WhatsApp chat (.txt) found. Export a chat 'without media' and upload the file.")
    messages: list[dict] = []
    senders: dict[str, str] = {}
    for name, data in texts:
        lines = decode(data).replace("\r\n", "\n").split("\n")
        heads = [m for m in (LINE.match(ln) for ln in lines) if m]
        if not heads:
            skipped += 1
            continue
        day_first = _day_first([m["date"] for m in heads[:500]])
        cur: dict | None = None
        conv = name.rsplit("/", 1)[-1]
        for ln in lines:
            m = LINE.match(ln)
            if not m:
                if cur is not None:
                    cur["text"] += "\n" + ln
                continue
            when = _parse_dt(m["date"], m["time"], m["ampm"], day_first)
            rest = m["rest"].strip()
            sender_name, sep, body = rest.partition(": ")
            if not sep or len(sender_name) > 60:
                cur = {"conv": conv, "sender": "", "text": rest, "date": when, "type": "system", "quote": None}
            else:
                key = sender_name.strip().lstrip("‎")
                senders.setdefault(key, key)
                body = body.strip()
                kind = "media" if MEDIA.match(body) else "deleted" if DELETED.match(body) else "text"
                cur = {"conv": conv, "sender": key, "text": body, "date": when, "type": kind, "quote": None}
            messages.append(cur)
    if not messages:
        raise ImportFormatError("This doesn't look like a WhatsApp chat export.")
    for msg in messages:
        msg["text"] = msg["text"].strip()
    return {
        "source": "whatsapp",
        "kind": "chat",
        "messages": messages,
        "senders": senders,
        "owner_guess": guess_owner(senders, owner_name),
        "files": {"read": len(texts), "skipped": skipped},
    }
