"""Context with every entry (Phase 4 spec 4): automatic tags, shown as editable chips.

All local, no AI call:
- topic: keyword match per life area (EN/DE), up to two;
- person: the ROLE of people mentioned ("sister"), never their name;
- mood: the entry's mood, or the word itself for a very short entry ("tired");
- place: only places I named myself (from my facts) that appear in the text;
- language and time of day.
- sensitivity: health, money, legal, relationship or other people's secrets → a suggested
  private/secret tag that I confirm. Until I decide, the entry is not used for examples.
"""

from __future__ import annotations

import re
from datetime import datetime

from app.daily.style import _lang
from app.db.store import now_iso

SHORT_WORDS = 4  # fewer words: kept as mood data, never used for examples

TOPIC_WORDS = {
    "work": "work job office project client boss meeting deadline team colleague career arbeit job büro projekt kunde chef meeting kollegen kollegin karriere",
    "family": "mother father mom mum dad sister brother parents family grandma grandpa cousin aunt uncle mutter vater mama papa schwester bruder eltern familie oma opa tante onkel",
    "relationships": "partner girlfriend boyfriend wife husband love date relationship freundin frau mann liebe beziehung",
    "friends": "friend friends party drinks hang buddy freunde kumpel feier freund",
    "health": "sleep run running gym doctor tired sick ill pain bike cycling therapy schlaf laufen arzt müde krank schmerzen fahrrad sport therapie",
    "money": "money rent salary save savings bills budget invest geld miete gehalt sparen rechnung budget",
    "learning": "learn course book reading study spanish exam school lernen kurs buch lesen studium prüfung schule",
    "daily_life": "cook cooking dinner breakfast lunch shopping market home cleaning kochen essen frühstück mittag einkaufen markt wohnung putzen",
    "decisions": "decide decision should choose option weighing entscheiden entscheidung sollte wählen abwägen",
    "values": "believe important fair honest matters principle value glaube wichtig fair ehrlich prinzip wert",
    "childhood": "childhood kid child grew young school kindheit kind aufgewachsen jung",
    "culture": "music film movie song concert culture holiday tradition musik film lied konzert kultur feiertag tradition",
    "humor": "funny laugh joke hilarious lustig lachen witz",
    "opinions": "think opinion news politics ai technology meinung nachrichten politik ki technik",
}  # fmt: skip
_TOPIC_SETS = {k: set(v.split()) for k, v in TOPIC_WORDS.items()}

SENSITIVE = {
    "private": {
        "health": r"\b(diagnos\w*|therap\w*|depress\w*|anxiety|panic|medication|pills?|hospital|surgery|"
        r"krankenhaus|diagnose|therapie|depression|angst|medikament\w*|operation)\b",
        "money": r"\b(debt|loan|overdraft|salary|bank account|schulden|kredit|dispo|gehalt|kontostand)\b",
        "relationships": r"\b(break ?up|divorce|affair|cheat\w*|trennung|scheidung|affäre|betrogen)\b",
    },
    "secret": {
        "credentials": r"\b(pin|password|passwort|passcode|iban|kennwort|zugangsdaten)\b",
        "legal": r"\b(lawyer|lawsuit|court|police|arrest\w*|anwalt|anwältin|klage|gericht|polizei|verhaftet)\b",
        "others_secret": r"(don'?t tell (anyone|anybody)|told me in confidence|keep (it|this) (a )?secret|"
        r"nicht weitersagen|unter uns|geheim halten|im vertrauen)",
    },
}
_SENSITIVE_RE = {lvl: {k: re.compile(p, re.I) for k, p in d.items()} for lvl, d in SENSITIVE.items()}
PLACE_RELATIONS = ("lives_in", "lived_in", "from", "born_in", "visited", "grew_up_in", "works_in", "moved_to")


def time_of_day(created_at: str) -> str:
    try:
        h = datetime.fromisoformat(created_at.replace("Z", "+00:00")).astimezone().hour
    except ValueError:
        return "day"
    return "morning" if 5 <= h < 12 else "afternoon" if h < 17 else "evening" if h < 22 else "night"


def topics(text: str, n: int = 2) -> list[str]:
    words = re.findall(r"[\wäöüß]+", text.lower())
    scores = {k: sum(w in ws for w in words) for k, ws in _TOPIC_SETS.items()}
    return [k for k, v in sorted(scores.items(), key=lambda kv: -kv[1]) if v > 0][:n]


def sensitivity_suggestion(text: str) -> tuple[str, str] | None:
    """('secret'|'private', reason) for text that looks sensitive, else None."""
    for level in ("secret", "private"):
        for reason, rx in _SENSITIVE_RE[level].items():
            if rx.search(text):
                return level, reason
    return None


def _places(store) -> list[str]:
    rows = store.q(
        f"SELECT DISTINCT object FROM facts WHERE relation IN ({','.join('?' * len(PLACE_RELATIONS))}) "
        "AND status IN ('suggested','confirmed') AND sensitivity='normal'",
        PLACE_RELATIONS,
    )
    return [r["object"] for r in rows if r["object"] and len(r["object"]) <= 60]


def compute(entry: dict, people: list, places: list[str]) -> list[tuple[str, str]]:
    text = entry.get("text") or ""
    out: list[tuple[str, str]] = [("topic", t) for t in topics(text)]
    for p in people:
        if re.search(rf"(?<![\wäöüß]){re.escape(p.name)}(?![\wäöüß])", text):
            out.append(("person", p.role or "someone"))
    for role in re.findall(r"\b(?:my|mein|meine|meinem|meiner)\s+(\w+)", text, re.I):
        from app.dataset.anonymize import ROLE_WORDS

        if role.lower() in ROLE_WORDS:
            out.append(("person", role.lower()))
    words = text.split()
    if entry.get("mood"):
        out.append(("mood", str(entry["mood"]).lower()[:30]))
    elif 0 < len(words) < SHORT_WORDS:
        out.append(("mood", re.sub(r"[^\wäöüß ]+", "", text.lower()).strip()[:30]))
    for place in places:
        if re.search(rf"(?<![\wäöüß]){re.escape(place)}(?![\wäöüß])", text, re.I):
            out.append(("place", place))
    lang = _lang(text) if len(words) >= 3 else "unknown"
    if lang != "unknown":
        out.append(("language", lang))
    if entry.get("created_at"):
        out.append(("time", time_of_day(entry["created_at"])))
    if entry.get("sensitivity", "normal") == "normal":
        sug = sensitivity_suggestion(text)
        if sug:
            out.append(("sensitivity", sug[0]))
    seen, uniq = set(), []
    for k, v in out:
        if v and (k, v) not in seen:
            seen.add((k, v))
            uniq.append((k, v))
    return uniq


def tag_entry(store, entry: dict, people: list | None = None, places: list[str] | None = None) -> list[dict]:
    """(Re)compute automatic tags. My confirmed and dismissed tags are kept as they are."""
    from app.memory.people import all_people

    people = all_people(store) if people is None else people
    places = _places(store) if places is None else places
    ts = now_iso()
    with store.lock:
        store.conn.execute("DELETE FROM entry_tags WHERE entry_id=? AND status='suggested'", (entry["id"],))
        store.conn.executemany(
            "INSERT OR IGNORE INTO entry_tags (entry_id, kind, value, status, created_at) VALUES (?,?,?,'suggested',?)",
            [(entry["id"], k, v, ts) for k, v in compute(entry, people, places)],
        )
        store.conn.execute("UPDATE entries SET tagged_at=? WHERE id=?", (ts, entry["id"]))
    return tags_for(store, entry["id"])


def tag_pending(store, limit: int = 2000) -> int:
    from app.memory.people import all_people

    people, places = all_people(store), _places(store)
    rows = store.q(
        "SELECT id, text, mood, created_at, sensitivity FROM entries WHERE tagged_at IS NULL ORDER BY id LIMIT ?",
        (limit,),
    )
    for r in rows:
        tag_entry(store, r, people, places)
    return len(rows)


def tags_for(store, entry_id: int) -> list[dict]:
    return store.q(
        "SELECT id, kind, value, status FROM entry_tags WHERE entry_id=? AND status != 'dismissed' ORDER BY kind, id",
        (entry_id,),
    )


def tags_for_many(store, ids: list[int]) -> dict[int, list[dict]]:
    out: dict[int, list[dict]] = {i: [] for i in ids}
    for chunk in (ids[i : i + 500] for i in range(0, len(ids), 500)):
        for r in store.q(
            f"SELECT id, entry_id, kind, value, status FROM entry_tags WHERE entry_id IN ({','.join('?' * len(chunk))}) "
            "AND status != 'dismissed' ORDER BY kind, id",
            chunk,
        ):
            out[r["entry_id"]].append({k: r[k] for k in ("id", "kind", "value", "status")})
    return out


def add_tag(store, entry_id: int, kind: str, value: str) -> list[dict]:
    if kind == "sensitivity":
        raise ValueError("use the privacy setting of the entry")
    store.x(
        "INSERT INTO entry_tags (entry_id, kind, value, status, created_at) VALUES (?,?,?,'confirmed',?) "
        "ON CONFLICT(entry_id, kind, value) DO UPDATE SET status='confirmed'",
        (entry_id, kind, value.strip()[:60], now_iso()),
    )
    return tags_for(store, entry_id)


def set_status(store, tag_id: int, status: str) -> dict | None:
    """confirm or dismiss a chip. Confirming a sensitivity suggestion sets the entry's privacy."""
    t = store.one("SELECT * FROM entry_tags WHERE id=?", (tag_id,))
    if not t:
        return None
    store.x("UPDATE entry_tags SET status=? WHERE id=?", (status, tag_id))
    if t["kind"] == "sensitivity" and status == "confirmed":
        store.update_entry(t["entry_id"], actor="user", sensitivity=t["value"])
    return store.one("SELECT * FROM entry_tags WHERE id=?", (tag_id,))


def open_sensitivity(store, limit: int = 20) -> list[dict]:
    """Entries waiting for my answer to "this looks private, mark it?"."""
    return store.q(
        "SELECT t.id AS tag_id, t.value, e.id AS entry_id, e.created_at, substr(e.text, 1, 200) AS text "
        "FROM entry_tags t JOIN entries e ON e.id = t.entry_id "
        "WHERE t.kind='sensitivity' AND t.status='suggested' AND e.sensitivity='normal' ORDER BY e.id DESC LIMIT ?",
        (limit,),
    )
