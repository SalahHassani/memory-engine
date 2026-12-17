"""Calendar import from an .ics file (Phase 4 spec 2.3): past events become timeline
anchors ("what did I do in March?") and the evening reflection can ask about them.

Import only, no sync, no network. Only the title, time, place and description are kept;
attendees and organisers (other people's names and e-mail addresses) are never stored.
Recurring events are imported once (their first date). Future events are skipped.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

MAX_BYTES = 10 * 1024 * 1024
MAX_EVENTS = 20_000
FIELDS = ("SUMMARY", "DTSTART", "DTEND", "LOCATION", "DESCRIPTION", "UID", "RRULE", "STATUS")


class IcsError(ValueError):
    pass


def _unfold(text: str) -> list[str]:
    out: list[str] = []
    for line in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if line[:1] in (" ", "\t") and out:
            out[-1] += line[1:]
        elif line:
            out.append(line)
    return out


def _unescape(v: str) -> str:
    return re.sub(r"\\([\\;,nN])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), v).strip()


def _parse_dt(value: str, params: dict) -> tuple[str, bool]:
    """(ISO string in UTC, or a plain date for all-day events, all_day)."""
    v = value.strip()
    if params.get("VALUE") == "DATE" or re.fullmatch(r"\d{8}", v):
        return date(int(v[:4]), int(v[4:6]), int(v[6:8])).isoformat(), True
    m = re.fullmatch(r"(\d{8})T(\d{6})(Z?)", v)
    if not m:
        raise ValueError(f"bad date {v!r}")
    d = datetime.strptime(m.group(1) + m.group(2), "%Y%m%d%H%M%S")
    if m.group(3) == "Z":
        d = d.replace(tzinfo=UTC)
    else:
        try:
            d = d.replace(tzinfo=ZoneInfo(params["TZID"])) if "TZID" in params else d.astimezone()
        except (ZoneInfoNotFoundError, ValueError):
            d = d.astimezone()  # unknown zone: treat as local time
    return d.astimezone(UTC).isoformat(timespec="seconds"), False


def parse(data: bytes) -> list[dict]:
    if len(data) > MAX_BYTES:
        raise IcsError("Calendar file too large (max 10 MB)")
    text = data.decode("utf-8", errors="replace")
    if "BEGIN:VCALENDAR" not in text.upper():
        raise IcsError("This isn't a calendar file (.ics).")
    events: list[dict] = []
    cur: dict | None = None
    depth = 0
    for line in _unfold(text):
        upper = line.upper()
        if upper == "BEGIN:VEVENT":
            cur, depth = {}, 0
            continue
        if cur is None:
            continue
        if upper.startswith("BEGIN:"):  # VALARM etc. inside an event
            depth += 1
            continue
        if upper.startswith("END:") and depth:
            depth -= 1
            continue
        if upper == "END:VEVENT":
            events.append(cur)
            cur = None
            if len(events) > MAX_EVENTS:
                raise IcsError(f"Too many events (max {MAX_EVENTS:,})")
            continue
        if depth:
            continue
        name_params, _, value = line.partition(":")
        name, *raw_params = name_params.split(";")
        name = name.upper()
        if name not in FIELDS:
            continue  # ATTENDEE, ORGANIZER and everything else are dropped
        params = {}
        for p in raw_params:
            k, _, v = p.partition("=")
            params[k.upper()] = v.strip('"')
        cur[name] = (value, params)
    out = []
    for ev in events:
        if "DTSTART" not in ev or ev.get("STATUS", ("",))[0].upper() == "CANCELLED":
            continue
        try:
            start, all_day = _parse_dt(*ev["DTSTART"])
            end = _parse_dt(*ev["DTEND"])[0] if "DTEND" in ev else None
        except (ValueError, KeyError):
            continue
        summary = _unescape(ev.get("SUMMARY", ("",))[0])[:300]
        uid = ev.get("UID", ("",))[0] or hashlib.sha256(f"{start}|{summary}".encode()).hexdigest()[:24]
        out.append(
            {
                "uid": uid[:200],
                "start": start,
                "end": end,
                "all_day": all_day,
                "summary": summary or "(no title)",
                "location": _unescape(ev.get("LOCATION", ("",))[0])[:300] or None,
                "description": _unescape(ev.get("DESCRIPTION", ("",))[0])[:2000] or None,
                "recurring": "RRULE" in ev,
            }
        )
    return out


def import_events(store, data: bytes, now: datetime | None = None) -> dict:
    now = now or datetime.now(UTC)
    events = parse(data)
    added, past_only, dupes = 0, 0, 0
    for ev in events:
        start = ev["start"]
        start_dt = datetime.fromisoformat(start).replace(tzinfo=UTC) if ev["all_day"] else datetime.fromisoformat(start)
        if start_dt > now:
            past_only += 1
            continue
        if store.one("SELECT id FROM calendar_events WHERE uid=? AND start=?", (ev["uid"], start)):
            dupes += 1
            continue
        store.x(
            "INSERT INTO calendar_events (uid, start, end, all_day, summary, location, description, recurring, "
            "imported_at) VALUES (?,?,?,?,?,?,?,?,?)",
            (
                ev["uid"],
                start,
                ev["end"],
                int(ev["all_day"]),
                ev["summary"],
                ev["location"],
                ev["description"],
                int(ev["recurring"]),
                now.isoformat(timespec="seconds"),
            ),
        )
        added += 1
    store.audit("calendar.import", details={"added": added, "future_skipped": past_only, "duplicates": dupes})
    return {"added": added, "future_skipped": past_only, "duplicates": dupes, "found": len(events)}


def events_between(store, day_from: str, day_to: str) -> list[dict]:
    """Events whose local day falls in [day_from, day_to]."""
    rows = store.q(
        "SELECT * FROM calendar_events WHERE date(start, CASE all_day WHEN 1 THEN '+0 days' ELSE 'localtime' END) "
        "BETWEEN ? AND ? ORDER BY start",
        (day_from, day_to),
    )
    for r in rows:
        r["all_day"] = bool(r["all_day"])
        r["recurring"] = bool(r["recurring"])
    return rows


def recent_for_reflection(store, today: str) -> dict | None:
    """One event from today (else yesterday) the evening reflection can ask about."""
    d = date.fromisoformat(today)
    for day in (d, d - timedelta(days=1)):
        rows = events_between(store, day.isoformat(), day.isoformat())
        if rows:
            return {**rows[-1], "when": "today" if day == d else "yesterday"}
    return None
