"""Opinion Cards (Phase 4 spec 3.2): fast "this or that" cards, 20-30 in two minutes.

- A tap (agree / disagree / one of two options) only updates the values and preferences
  profile. It never becomes a training example.
- An optional one-sentence "why" becomes an entry (for memory) and an own-words example
  (no generator involved) that waits in the review queue like any other.
- The profile is versioned: every change (new answers, an edit on the profile page)
  stores a new version, so earlier views can be looked at again.
- Built-in EN/DE card bank; when fewer than LOW_WATER unanswered cards are left, the
  local model (Ollama only) writes new cards for the weakest coverage areas.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from typing import Any

from app.ai.client import AIError
from app.collect.own_words import add_example
from app.db.store import now_iso
from app.interview.coverage import AREAS, LABELS, coverage

log = logging.getLogger(__name__)
DECK_SIZE = 25
LOW_WATER = 10
MIN_WHY_WORDS = 3

# (key, kind, text, option_a, option_b, area)
Card = tuple[str, str, str, str | None, str | None, str]
BANK: dict[str, list[Card]] = {
    "en": [
        ("tea_coffee", "choice", "Tea or coffee?", "Tea", "Coffee", "daily_life"),
        ("rules_broken", "statement", "Rules are there to be broken.", None, None, "values"),
        ("move_abroad", "statement", "I would move abroad for a good job.", None, None, "work"),
        ("city_country", "choice", "City or countryside?", "City", "Countryside", "daily_life"),
        ("morning_night", "choice", "Morning person or night owl?", "Morning", "Night", "health"),
        ("honesty_kindness", "choice", "Honest or kind, if you can only be one?", "Honest", "Kind", "values"),
        ("save_spend", "choice", "Save it or spend it?", "Save", "Spend", "money"),
        ("money_happiness", "statement", "Money can buy happiness, at least a bit.", None, None, "money"),
        ("ai_jobs", "statement", "AI will make my job better, not worse.", None, None, "opinions"),
        ("social_media", "statement", "Social media does more harm than good.", None, None, "opinions"),
        ("plan_spontaneous", "choice", "Plan everything or go with the flow?", "Plan", "Flow", "decisions"),
        ("gut_data", "choice", "Gut feeling or spreadsheet?", "Gut", "Spreadsheet", "decisions"),
        ("few_many_friends", "choice", "A few close friends or many friends?", "A few close", "Many", "friends"),
        ("forgive_forget", "statement", "You can forgive without forgetting.", None, None, "relationships"),
        ("family_first", "statement", "Family always comes first.", None, None, "family"),
        ("parents_right", "statement", "My parents were right about most things.", None, None, "family"),
        ("books_films", "choice", "Book or film?", "Book", "Film", "culture"),
        ("learn_alone", "choice", "Learn alone or in a group?", "Alone", "Group", "learning"),
        ("degree_needed", "statement", "A university degree is still worth it.", None, None, "learning"),
        ("work_life", "statement", "Work should be a calling, not just a job.", None, None, "work"),
        ("boss_self", "choice", "Be your own boss or have a good boss?", "Own boss", "Good boss", "work"),
        ("sport_rest", "choice", "Sport or sofa after a long day?", "Sport", "Sofa", "health"),
        ("dark_humor", "statement", "Dark humour is still humour.", None, None, "humor"),
        ("laugh_self", "statement", "I laugh at myself easily.", None, None, "humor"),
        ("childhood_happy", "statement", "My childhood was mostly happy.", None, None, "childhood"),
        ("tradition_change", "choice", "Keep traditions or change them?", "Keep", "Change", "culture"),
        ("say_no", "statement", "I find it easy to say no.", None, None, "relationships"),
        ("call_text", "choice", "Call or text?", "Call", "Text", "friends"),
        ("risk_safe", "choice", "Take the risk or play it safe?", "Risk", "Safe", "decisions"),
        ("people_good", "statement", "Most people are good at heart.", None, None, "values"),
    ],
    "de": [
        ("tea_coffee", "choice", "Tee oder Kaffee?", "Tee", "Kaffee", "daily_life"),
        ("rules_broken", "statement", "Regeln sind dazu da, gebrochen zu werden.", None, None, "values"),
        ("move_abroad", "statement", "Für einen guten Job würde ich ins Ausland ziehen.", None, None, "work"),
        ("city_country", "choice", "Stadt oder Land?", "Stadt", "Land", "daily_life"),
        ("morning_night", "choice", "Frühaufsteher oder Nachteule?", "Früh", "Nacht", "health"),
        ("honesty_kindness", "choice", "Ehrlich oder freundlich, wenn du nur eins sein kannst?", "Ehrlich", "Freundlich", "values"),
        ("save_spend", "choice", "Sparen oder ausgeben?", "Sparen", "Ausgeben", "money"),
        ("money_happiness", "statement", "Geld macht doch ein bisschen glücklich.", None, None, "money"),
        ("ai_jobs", "statement", "KI wird meine Arbeit besser machen, nicht schlechter.", None, None, "opinions"),
        ("social_media", "statement", "Soziale Medien schaden mehr, als sie nützen.", None, None, "opinions"),
        ("plan_spontaneous", "choice", "Alles planen oder spontan sein?", "Planen", "Spontan", "decisions"),
        ("gut_data", "choice", "Bauchgefühl oder Tabelle?", "Bauch", "Tabelle", "decisions"),
        ("few_many_friends", "choice", "Wenige enge Freunde oder viele Freunde?", "Wenige enge", "Viele", "friends"),
        ("forgive_forget", "statement", "Man kann verzeihen, ohne zu vergessen.", None, None, "relationships"),
        ("family_first", "statement", "Familie geht immer vor.", None, None, "family"),
        ("parents_right", "statement", "Meine Eltern hatten mit den meisten Dingen recht.", None, None, "family"),
        ("books_films", "choice", "Buch oder Film?", "Buch", "Film", "culture"),
        ("learn_alone", "choice", "Allein lernen oder in der Gruppe?", "Allein", "Gruppe", "learning"),
        ("degree_needed", "statement", "Ein Studium lohnt sich immer noch.", None, None, "learning"),
        ("work_life", "statement", "Arbeit sollte eine Berufung sein, nicht nur ein Job.", None, None, "work"),
        ("boss_self", "choice", "Selbstständig oder ein guter Chef?", "Selbstständig", "Guter Chef", "work"),
        ("sport_rest", "choice", "Sport oder Sofa nach einem langen Tag?", "Sport", "Sofa", "health"),
        ("dark_humor", "statement", "Schwarzer Humor ist auch Humor.", None, None, "humor"),
        ("laugh_self", "statement", "Ich kann gut über mich selbst lachen.", None, None, "humor"),
        ("childhood_happy", "statement", "Meine Kindheit war meistens glücklich.", None, None, "childhood"),
        ("tradition_change", "choice", "Traditionen bewahren oder ändern?", "Bewahren", "Ändern", "culture"),
        ("say_no", "statement", "Mir fällt es leicht, Nein zu sagen.", None, None, "relationships"),
        ("call_text", "choice", "Anrufen oder schreiben?", "Anrufen", "Schreiben", "friends"),
        ("risk_safe", "choice", "Risiko oder auf Nummer sicher?", "Risiko", "Sicher", "decisions"),
        ("people_good", "statement", "Die meisten Menschen sind im Grunde gut.", None, None, "values"),
    ],
}  # fmt: skip

STANCE = {
    "en": {"agree": "I agree.", "disagree": "I disagree."},
    "de": {"agree": "Stimme zu.", "disagree": "Sehe ich anders."},
}
ANSWER_LABEL = {
    "en": {"agree": "Agree", "disagree": "Disagree"},
    "de": {"agree": "Stimme zu", "disagree": "Stimme nicht zu"},
}

CARD_PROMPT = """Write {n} new quick opinion cards for a person's private "this or that" game about the life area "{area}".
Each card is either a short statement to agree or disagree with (kind "statement"), or a choice between two short options
(kind "choice", with option_a and option_b of 1-3 words). Fun, light, personal, answerable in two seconds, in {language}.
No politics of specific parties, no questions about other people's private details. Do not repeat these existing cards:
{existing}
Return JSON only."""
CARD_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "cards": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "kind": {"type": "string", "enum": ["statement", "choice"]},
                    "text": {"type": "string"},
                    "option_a": {"type": "string"},
                    "option_b": {"type": "string"},
                },
                "required": ["kind", "text"],
            },
        }
    },
    "required": ["cards"],
}


def _norm(t: str) -> str:
    return re.sub(r"[^\wäöüß]+", " ", t.lower()).strip()


def _language(s) -> str:
    lang = s.store.get_settings().get("language", "en")
    return lang if lang in BANK else "en"


def seed_bank(store) -> None:
    ts = now_iso()
    rows = [
        (f"{lang}:{key}", lang, kind, text, a, b, area, ts)
        for lang, cards in BANK.items()
        for key, kind, text, a, b, area in cards
    ]
    if store.one("SELECT COUNT(*) AS n FROM opinion_cards WHERE origin='bank'")["n"] >= len(rows):
        return
    with store.lock:
        store.conn.executemany(
            "INSERT OR IGNORE INTO opinion_cards (key, language, kind, text, option_a, option_b, area, origin, created_at) "
            "VALUES (?,?,?,?,?,?,?,'bank',?)",
            rows,
        )


def _card(r) -> dict:
    return {
        "id": r["id"],
        "kind": r["kind"],
        "text": r["text"],
        "option_a": r["option_a"],
        "option_b": r["option_b"],
        "area": r["area"],
        "language": r["language"],
        "origin": r["origin"],
    }


def unanswered(store, language: str) -> list[dict]:
    rows = store.q(
        "SELECT * FROM opinion_cards c WHERE language=? AND NOT EXISTS "
        "(SELECT 1 FROM opinion_answers a WHERE a.card_id = c.id) ORDER BY id",
        (language,),
    )
    return [_card(r) for r in rows]


def deck(s, n: int = DECK_SIZE) -> dict:
    """Up to n unanswered cards, weakest areas first, areas interleaved."""
    seed_bank(s.store)
    language = _language(s)
    cards = unanswered(s.store, language)
    weak = [c["area"] for c in sorted(coverage(s.store, language)["areas"], key=lambda c: c["approved"])]
    rank = {a: i for i, a in enumerate(weak)}
    by_area: dict[str, list[dict]] = {}
    for c in cards:
        by_area.setdefault(c["area"], []).append(c)
    areas = sorted(by_area, key=lambda a: rank.get(a, len(rank)))
    out: list[dict] = []
    while len(out) < n and any(by_area.values()):
        for a in areas:
            if by_area[a] and len(out) < n:
                out.append(by_area[a].pop(0))
    left = len(cards) - len(out)
    if left < LOW_WATER and getattr(s, "jobs", None) is not None:
        s.jobs.enqueue("opinion_cards", {"language": language}, dedupe=True)
    return {"cards": out, "left_after": left}


def _prompt(card, language: str) -> str:
    if card["kind"] == "choice":
        return card["text"]
    return f"Was meinst du: „{card['text']}“?" if language == "de" else f"What do you think: “{card['text']}”?"


def _stance(card, answer: str, language: str) -> str:
    if card["kind"] == "choice":
        return (card["option_a"] if answer == "a" else card["option_b"]) or ""
    return STANCE.get(language, STANCE["en"])[answer]


def _valid(card, answer: str) -> bool:
    allowed = {"statement": {"agree", "disagree", "skip"}, "choice": {"a", "b", "skip"}}[card["kind"]]
    return answer in allowed


def answer(s, card_id: int, answer_: str, why: str | None = None, source: str = "card") -> dict:
    store = s.store
    card = store.one("SELECT * FROM opinion_cards WHERE id=?", (card_id,))
    if not card:
        raise LookupError(card_id)
    if not _valid(card, answer_):
        raise ValueError(f"answer {answer_!r} does not fit a {card['kind']} card")
    why = re.sub(r"\s+", " ", (why or "")).strip()[:500] or None
    if answer_ == "skip":
        why = None
    language = card["language"]
    entry_id = example_id = None
    if why and len(why.split()) >= MIN_WHY_WORDS:
        stance = _stance(card, answer_, language)
        stance = stance if stance.endswith((".", "!", "?")) else stance + "."
        text = f"{stance} {why}"
        # Memory gets the why as an entry; the generator skips it (examples_generated_at set),
        # because the own-words example below already is the training data.
        e = store.add_entry("opinion", text, context=_prompt(card, language))
        store.x("UPDATE entries SET examples_generated_at=? WHERE id=?", (now_iso(), e["id"]))
        entry_id = e["id"]
        if getattr(s, "jobs", None) is not None:
            s.jobs.enqueue("embed", {"entry_id": entry_id})
            s.jobs.enqueue("extract", {"entry_id": entry_id}, dedupe=True)
        example_id = add_example(
            s,
            _prompt(card, language),
            text,
            type_="value" if card["area"] == "values" else "opinion",
            topic=card["area"],
            language=language,
            source_kind="opinion",
            entry_id=entry_id,
        )
    store.x(
        "INSERT INTO opinion_answers (card_id, answer, why, source, entry_id, example_id, created_at) "
        "VALUES (?,?,?,?,?,?,?)",
        (card_id, answer_, why, source, entry_id, example_id, now_iso()),
    )
    version = save_profile(store, "edit" if source == "edit" else "answers")
    return {"ok": True, "entry_id": entry_id, "example_id": example_id, "profile_version": version}


# ---- values and preferences profile ------------------------------------------------
def current_items(store) -> list[dict]:
    """The latest answer per card (skips drop a card from the profile), with its last why."""
    rows = store.q(
        "SELECT c.*, a.answer, a.created_at AS answered_at, "
        "(SELECT w.why FROM opinion_answers w WHERE w.card_id=c.id AND w.why IS NOT NULL ORDER BY w.id DESC LIMIT 1) "
        "AS why FROM opinion_answers a JOIN opinion_cards c ON c.id = a.card_id "
        "WHERE a.id = (SELECT MAX(id) FROM opinion_answers b WHERE b.card_id = a.card_id) AND a.answer != 'skip' "
        "ORDER BY c.area, c.id"
    )
    items = []
    for r in rows:
        lang = r["language"]
        label = (
            (r["option_a"] if r["answer"] == "a" else r["option_b"])
            if r["kind"] == "choice"
            else ANSWER_LABEL.get(lang, ANSWER_LABEL["en"])[r["answer"]]
        )
        items.append(
            {
                "card_id": r["id"],
                "area": r["area"],
                "area_label": LABELS.get(lang, LABELS["en"]).get(r["area"], r["area"]),
                "kind": r["kind"],
                "text": r["text"],
                "option_a": r["option_a"],
                "option_b": r["option_b"],
                "answer": r["answer"],
                "label": label,
                "why": r["why"],
                "answered_at": r["answered_at"],
            }
        )
    return items


def save_profile(store, reason: str) -> int | None:
    """Store a new profile version if it changed; returns the current version number."""
    items = [{k: i[k] for k in ("card_id", "area", "text", "answer", "label", "why")} for i in current_items(store)]
    blob = json.dumps(items, ensure_ascii=False, sort_keys=True)
    last = store.one("SELECT version, items_json FROM values_profile ORDER BY version DESC LIMIT 1")
    if last and last["items_json"] == blob:
        return int(last["version"])
    if not items and not last:
        return None
    return store.x(
        "INSERT INTO values_profile (created_at, reason, items_json) VALUES (?,?,?)", (now_iso(), reason, blob)
    )


def profile(store) -> dict:
    items = current_items(store)
    last = store.one("SELECT version, created_at FROM values_profile ORDER BY version DESC LIMIT 1")
    areas: dict[str, list[dict]] = {}
    for i in items:
        areas.setdefault(i["area"], []).append(i)
    return {
        "version": last["version"] if last else None,
        "updated_at": last["created_at"] if last else None,
        "count": len(items),
        "areas": [{"area": a, "label": v[0]["area_label"], "items": v} for a, v in areas.items()],
    }


def versions(store) -> list[dict]:
    return [
        {"version": r["version"], "created_at": r["created_at"], "reason": r["reason"], "count": r["n"]}
        for r in store.q(
            "SELECT version, created_at, reason, json_array_length(items_json) AS n FROM values_profile "
            "ORDER BY version DESC LIMIT 50"
        )
    ]


def version(store, v: int) -> list[dict] | None:
    r = store.one("SELECT items_json FROM values_profile WHERE version=?", (v,))
    return json.loads(r["items_json"]) if r else None


# ---- locally generated cards ---------------------------------------------------------
def generate_cards(s, language: str, n_areas: int = 3, per_area: int = 5) -> dict:
    """New cards for the weakest areas, written by the local model only (never Claude)."""
    local_ai = getattr(s, "local_ai", None)
    if local_ai is None:
        return {"added": 0, "reason": "no local model"}
    store = s.store
    existing = {_norm(r["text"]) for r in store.q("SELECT text FROM opinion_cards")}
    weak = [c["area"] for c in sorted(coverage(store, language)["areas"], key=lambda c: c["approved"])][:n_areas]
    model = store.get_settings().get("ollama_model") or "qwen2.5:7b-instruct"
    added = 0
    for area in weak:
        if area not in AREAS:
            continue
        sample = [
            r["text"] for r in store.q("SELECT text FROM opinion_cards WHERE area=? AND language=?", (area, language))
        ]
        try:
            res = local_ai.complete(
                task="opinion_cards",
                model=model,
                system=CARD_PROMPT.format(
                    n=per_area,
                    area=LABELS["en"][area],
                    language="German" if language == "de" else "English",
                    existing="\n".join(f"- {t}" for t in sample[-30:]) or "(none)",
                ),
                messages=[{"role": "user", "content": f"{per_area} new cards, please."}],
                schema=CARD_SCHEMA,
                max_tokens=600,
            )
        except AIError as exc:
            log.info("no new opinion cards from the local model: %s", exc)
            break
        data = res.data if isinstance(res.data, dict) else {}
        for c in (data.get("cards") or [])[:per_area]:
            text = re.sub(r"\s+", " ", str(c.get("text") or "")).strip()[:160]
            kind = c.get("kind")
            a = str(c.get("option_a") or "").strip()[:40] or None
            b = str(c.get("option_b") or "").strip()[:40] or None
            if len(text) < 5 or _norm(text) in existing or kind not in ("statement", "choice"):
                continue
            if kind == "choice" and not (a and b):
                continue
            key = f"{language}:gen:{hashlib.sha256(_norm(text).encode()).hexdigest()[:12]}"
            store.x(
                "INSERT OR IGNORE INTO opinion_cards (key, language, kind, text, option_a, option_b, area, origin, "
                "created_at) VALUES (?,?,?,?,?,?,?,'local',?)",
                (key, language, kind, text, a if kind == "choice" else None, b if kind == "choice" else None, area,
                 now_iso()),
            )  # fmt: skip
            existing.add(_norm(text))
            added += 1
    return {"added": added}
