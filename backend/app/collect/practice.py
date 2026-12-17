"""Writing Practice, "how would you reply?" (Phase 4 spec 3.3).

Realistic messages (a landlord's email, a friend's WhatsApp, a LinkedIn note, a complaint,
a birthday) and I write the reply myself. That reply is the best training data there is:
100% my words, no generator involved. Each one becomes a `style` example with
`source_kind: practice`, `origin_quality: own_words`, `gold: true`.

- 3 scenarios a day, never one I already did while unused ones are left.
- Scenarios adapt to my life: {job} and {city} are filled from confirmed/suggested facts
  (with a neutral wording when unknown).
- When the bank is used up, the local model (Ollama only) writes new scenarios.
"""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import date
from typing import Any

from app.ai.client import AIError
from app.collect.own_words import add_example
from app.db.store import now_iso

log = logging.getLogger(__name__)
PER_DAY = 3
MIN_REPLY_WORDS = 2

# (key, channel, sender, message, area)
Scenario = tuple[str, str, str, str, str]
BANK: dict[str, list[Scenario]] = {
    "en": [
        ("landlord_heating", "email", "Your landlord", "Hello, the heating engineer needs access to your flat next Tuesday between 8 and 12. Will someone be home? Otherwise please leave a key with a neighbour. Best regards", "daily_life"),
        ("friend_cancel", "whatsapp", "A close friend", "heyy so sorry, I totally forgot I have a thing tonight 😩 can we move dinner to next week??", "friends"),
        ("linkedin_recruiter", "linkedin", "A recruiter", "Hi! I came across your profile and think you'd be a great fit for a senior {job} role at a fast-growing company in {city}. Open to a quick chat this week?", "work"),
        ("complaint_parcel", "email", "Online shop support", "Thank you for contacting us. We're sorry your parcel hasn't arrived. Could you describe what happened so we can help?", "money"),
        ("birthday_colleague", "whatsapp", "Team group chat", "It's Sam's birthday today 🎉 Everyone, write something nice in here!", "work"),
        ("mum_sunday", "sms", "Your mother", "Are you coming on Sunday? I'm making your favourite. Let me know by Friday ❤️", "family"),
        ("neighbour_noise", "letter", "Your neighbour", "Hi, sorry to bother you, but the music last Saturday was quite loud until late. Could you keep it down a bit after 10? Thanks!", "daily_life"),
        ("boss_weekend", "email", "Your manager", "Quick one: could you take a look at the client feedback over the weekend? It would really help us on Monday.", "work"),
        ("friend_advice", "whatsapp", "A friend", "can I ask you something? I've been offered a job in another city but I'm scared to leave everyone here. what would you do?", "decisions"),
        ("old_classmate", "linkedin", "An old classmate", "Wow, long time no see! I saw you're now working as a {job}. How did that happen? Would love to catch up.", "friends"),
        ("doctor_reschedule", "sms", "Doctor's practice", "Your appointment on Thursday at 9:00 has to be moved. Can you come on Friday at 14:30 instead? Please reply YES or call us.", "health"),
        ("partner_plans", "whatsapp", "Your partner", "What do you want to do this weekend? I'm open to anything, just not another IKEA trip 😅", "relationships"),
        ("charity_ask", "email", "A local charity in {city}", "We're looking for volunteers for our winter food drive. Even two hours would make a difference. Would you be able to help?", "values"),
        ("congrats_new_job", "whatsapp", "Your cousin", "I got the job!!! 🎉🎉 starting next month, I can't believe it", "family"),
        ("conference_talk", "email", "A conference organiser", "We'd love to have you give a short talk about your work as a {job} at our meetup next month. Interested?", "work"),
    ],
    "de": [
        ("landlord_heating", "email", "Deine Vermieterin", "Guten Tag, der Heizungsmonteur braucht nächsten Dienstag zwischen 8 und 12 Uhr Zugang zu Ihrer Wohnung. Ist jemand zu Hause? Sonst hinterlegen Sie bitte einen Schlüssel beim Nachbarn. Mit freundlichen Grüßen", "daily_life"),
        ("friend_cancel", "whatsapp", "Eine gute Freundin", "heyy sorry, ich hab total vergessen, dass ich heute Abend was hab 😩 können wir das Essen auf nächste Woche schieben??", "friends"),
        ("linkedin_recruiter", "linkedin", "Ein Recruiter", "Hallo! Ich bin auf Ihr Profil gestoßen und denke, Sie passen super zu einer Senior-Stelle als {job} bei einem schnell wachsenden Unternehmen in {city}. Hätten Sie diese Woche Zeit für ein kurzes Gespräch?", "work"),
        ("complaint_parcel", "email", "Kundenservice eines Onlineshops", "Vielen Dank für Ihre Nachricht. Es tut uns leid, dass Ihr Paket nicht angekommen ist. Können Sie uns beschreiben, was passiert ist?", "money"),
        ("birthday_colleague", "whatsapp", "Team-Gruppe", "Heute hat Sam Geburtstag 🎉 Schreibt alle was Nettes hier rein!", "work"),
        ("mum_sunday", "sms", "Deine Mutter", "Kommst du am Sonntag? Ich koche dein Lieblingsessen. Sag bis Freitag Bescheid ❤️", "family"),
        ("neighbour_noise", "letter", "Dein Nachbar", "Hallo, entschuldige die Störung, aber die Musik letzten Samstag war ziemlich laut bis spät. Könntest du ab 22 Uhr etwas leiser machen? Danke!", "daily_life"),
        ("boss_weekend", "email", "Deine Chefin", "Kurze Frage: Könntest du dir am Wochenende das Kundenfeedback ansehen? Das würde uns am Montag sehr helfen.", "work"),
        ("friend_advice", "whatsapp", "Ein Freund", "darf ich dich was fragen? ich hab ein jobangebot in einer anderen stadt aber hab angst, alle hier zu verlassen. was würdest du machen?", "decisions"),
        ("old_classmate", "linkedin", "Eine alte Schulfreundin", "Wow, lange nicht gesehen! Ich hab gesehen, du arbeitest jetzt als {job}. Wie kam das? Lass uns mal wieder quatschen.", "friends"),
        ("doctor_reschedule", "sms", "Arztpraxis", "Ihr Termin am Donnerstag um 9:00 muss verschoben werden. Können Sie am Freitag um 14:30 kommen? Bitte mit JA antworten oder anrufen.", "health"),
        ("partner_plans", "whatsapp", "Dein Partner", "Was willst du am Wochenende machen? Ich bin für alles offen, nur nicht schon wieder IKEA 😅", "relationships"),
        ("charity_ask", "email", "Ein Verein in {city}", "Wir suchen Freiwillige für unsere Winter-Lebensmittelsammlung. Schon zwei Stunden würden helfen. Hättest du Zeit?", "values"),
        ("congrats_new_job", "whatsapp", "Deine Cousine", "Ich hab den Job!!! 🎉🎉 nächsten Monat geht's los, ich kann's nicht glauben", "family"),
        ("conference_talk", "email", "Eine Konferenz-Organisatorin", "Wir würden uns freuen, wenn du bei unserem Meetup nächsten Monat kurz über deine Arbeit als {job} sprichst. Interesse?", "work"),
    ],
}  # fmt: skip
FALLBACK = {
    "en": {"job": "professional", "city": "your area"},
    "de": {"job": "Fachkraft", "city": "deiner Gegend"},
}
CHANNEL_LABEL = {
    "en": {"email": "Email", "whatsapp": "WhatsApp", "linkedin": "LinkedIn", "sms": "SMS", "letter": "Note"},
    "de": {"email": "E-Mail", "whatsapp": "WhatsApp", "linkedin": "LinkedIn", "sms": "SMS", "letter": "Zettel"},
}
PROMPT = """Write {n} new realistic everyday messages that a person might receive, for a private writing practice where
they answer in their own words. Mix channels (email, whatsapp, linkedin, sms, letter), senders described by role only
(e.g. "Your landlord", "A colleague"), never real names. Use the person's job "{job}" and city "{city}" where natural.
Each message 1-3 sentences, in {language}. Do not repeat these:
{existing}
Return JSON only."""
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "scenarios": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "channel": {"type": "string", "enum": ["email", "whatsapp", "linkedin", "sms", "letter"]},
                    "sender": {"type": "string"},
                    "message": {"type": "string"},
                },
                "required": ["channel", "sender", "message"],
            },
        }
    },
    "required": ["scenarios"],
}


def _norm(t: str) -> str:
    return re.sub(r"[^\wäöüß]+", " ", t.lower()).strip()


def _language(s) -> str:
    lang = s.store.get_settings().get("language", "en")
    return lang if lang in BANK else "en"


def life(store, language: str) -> dict[str, str]:
    """My job and city from facts (never secret ones), else neutral words."""
    out = dict(FALLBACK.get(language, FALLBACK["en"]))
    for rel, key in (("works_as", "job"), ("lives_in", "city")):
        r = store.one(
            "SELECT object FROM facts WHERE relation=? AND status IN ('confirmed','suggested') AND sensitivity='normal' "
            "ORDER BY status='confirmed' DESC, id DESC LIMIT 1",
            (rel,),
        )
        if r and r["object"]:
            out[key] = r["object"]
    return out


def render(text: str, facts: dict[str, str]) -> str:
    return re.sub(r"\{(job|city)\}", lambda m: facts[m.group(1)], text)


def seed_bank(store) -> None:
    rows = [
        (f"{lang}:{k}", lang, ch, snd, msg, area) for lang, items in BANK.items() for k, ch, snd, msg, area in items
    ]
    if store.one("SELECT COUNT(*) AS n FROM practice_scenarios WHERE origin='bank'")["n"] >= len(rows):
        return
    ts = now_iso()
    with store.lock:
        store.conn.executemany(
            "INSERT OR IGNORE INTO practice_scenarios (key, language, channel, sender, message, area, origin, created_at) "
            "VALUES (?,?,?,?,?,?,'bank',?)",
            [(*r, ts) for r in rows],
        )


def _item(r, language: str) -> dict:
    return {
        "id": r["id"],
        "scenario_id": r["scenario_id"],
        "channel": r["channel"],
        "channel_label": CHANNEL_LABEL.get(language, CHANNEL_LABEL["en"])[r["channel"]],
        "sender": r["sender_r"],
        "message": r["message_r"],
        "status": r["status"],
        "reply": r["reply"],
    }


def _prompt(channel: str, sender: str, message: str, language: str) -> str:
    label = CHANNEL_LABEL.get(language, CHANNEL_LABEL["en"])[channel]
    return f"[{label}] {sender}:\n{message}"


def today(s, day: str | None = None) -> dict:
    """Today's 3 scenarios (picked on first call of the day)."""
    store = s.store
    day = day or date.today().isoformat()
    language = _language(s)
    seed_bank(store)
    have = store.one("SELECT COUNT(*) AS n FROM practice_answers WHERE day=?", (day,))["n"]
    if have < PER_DAY:
        facts = life(store, language)
        fresh = store.q(
            "SELECT p.* FROM practice_scenarios p WHERE language=? AND NOT EXISTS "
            "(SELECT 1 FROM practice_answers a WHERE a.scenario_id = p.id) ORDER BY origin='local', id",
            (language,),
        )
        # Scenarios that need a job or city I haven't told the twin yet wait until it knows them.
        unknown = [k for k, v in facts.items() if v == FALLBACK.get(language, FALLBACK["en"])[k]]
        fresh.sort(key=lambda r: any(f"{{{k}}}" in r["sender"] + r["message"] for k in unknown))
        if len(fresh) < PER_DAY - have + 2 and getattr(s, "jobs", None) is not None:
            s.jobs.enqueue("practice_scenarios", {"language": language}, dedupe=True)
        # Spread over areas: at most one per area per day where possible.
        picked: list[dict] = []
        used = {r["area"] for r in store.q(
            "SELECT p.area FROM practice_answers a JOIN practice_scenarios p ON p.id=a.scenario_id WHERE a.day=?", (day,))}  # fmt: skip
        for r in fresh:
            if len(picked) + have >= PER_DAY:
                break
            if r["area"] not in used:
                picked.append(r)
                used.add(r["area"])
        for r in fresh:
            if len(picked) + have >= PER_DAY:
                break
            if r not in picked:
                picked.append(r)
        for r in picked:
            prompt = _prompt(r["channel"], render(r["sender"], facts), render(r["message"], facts), language)
            store.x(
                "INSERT INTO practice_answers (scenario_id, day, prompt) VALUES (?,?,?)",
                (r["id"], day, prompt),
            )
    return {"day": day, "items": items_for(store, day, language)}


def focus(s, area: str, n: int = PER_DAY, day: str | None = None) -> dict:
    """One tap from Data Health: add up to n fresh scenarios about one weak area to today."""
    store = s.store
    day = day or date.today().isoformat()
    language = _language(s)
    seed_bank(store)
    facts = life(store, language)
    fresh = store.q(
        "SELECT p.* FROM practice_scenarios p WHERE language=? AND area=? AND NOT EXISTS "
        "(SELECT 1 FROM practice_answers a WHERE a.scenario_id = p.id) ORDER BY origin='local', id LIMIT ?",
        (language, area, n),
    )
    if len(fresh) < n and getattr(s, "jobs", None) is not None:
        s.jobs.enqueue("practice_scenarios", {"language": language}, dedupe=True)
    for r in fresh:
        prompt = _prompt(r["channel"], render(r["sender"], facts), render(r["message"], facts), language)
        store.x("INSERT INTO practice_answers (scenario_id, day, prompt) VALUES (?,?,?)", (r["id"], day, prompt))
    return {"day": day, "added": len(fresh), "items": items_for(store, day, language)}


def items_for(store, day: str, language: str) -> list[dict]:
    rows = store.q(
        "SELECT a.*, p.channel, p.sender, p.message FROM practice_answers a "
        "JOIN practice_scenarios p ON p.id = a.scenario_id WHERE a.day=? ORDER BY a.id",
        (day,),
    )
    out = []
    for r in rows:
        head, _, body = r["prompt"].partition(":\n")
        sender = head.split("] ", 1)[-1]
        out.append(_item({**r, "sender_r": sender, "message_r": body}, language))
    return out


def answer(s, answer_id: int, reply: str) -> dict:
    store = s.store
    a = store.one(
        "SELECT a.*, p.area, p.language FROM practice_answers a JOIN practice_scenarios p ON p.id=a.scenario_id "
        "WHERE a.id=?",
        (answer_id,),
    )
    if not a:
        raise LookupError(answer_id)
    if a["status"] == "answered":
        raise ValueError("already answered")
    reply = reply.strip()
    if len(reply.split()) < MIN_REPLY_WORDS:
        raise ValueError("write at least a few words")
    # My reply as it is: no generator call. Gold, own words, style.
    example_id = add_example(
        s,
        a["prompt"],
        reply,
        type_="style",
        topic=a["area"],
        language=a["language"],
        source_kind="practice",
        gold=True,
    )
    store.x(
        "UPDATE practice_answers SET reply=?, status='answered', example_id=?, answered_at=? WHERE id=?",
        (reply, example_id, now_iso(), answer_id),
    )
    return {"ok": True, "example_id": example_id}


def skip(store, answer_id: int) -> bool:
    if not store.one("SELECT id FROM practice_answers WHERE id=?", (answer_id,)):
        return False
    store.x("UPDATE practice_answers SET status='skipped' WHERE id=? AND status='open'", (answer_id,))
    return True


def stats(store) -> dict:
    r = store.one(
        "SELECT COUNT(*) AS n, COALESCE(SUM(length(reply) - length(replace(reply, ' ', '')) + 1), 0) AS words "
        "FROM practice_answers WHERE status='answered'"
    )
    return {"answered": r["n"], "words": r["words"]}


def generate_scenarios(s, language: str, n: int = 6) -> dict:
    """New scenarios by the local model only (never Claude), adapted to job and city."""
    local_ai = getattr(s, "local_ai", None)
    if local_ai is None:
        return {"added": 0}
    store = s.store
    facts = life(store, language)
    existing = store.q("SELECT message FROM practice_scenarios WHERE language=?", (language,))
    seen = {_norm(r["message"]) for r in existing}
    try:
        res = local_ai.complete(
            task="practice_scenarios",
            model=store.get_settings().get("ollama_model") or "qwen2.5:7b-instruct",
            system=PROMPT.format(
                n=n,
                job=facts["job"],
                city=facts["city"],
                language="German" if language == "de" else "English",
                existing="\n".join(f"- {r['message'][:120]}" for r in existing[-25:]) or "(none)",
            ),
            messages=[{"role": "user", "content": f"{n} new messages, please."}],
            schema=SCHEMA,
            max_tokens=900,
        )
    except AIError as exc:
        log.info("no new practice scenarios from the local model: %s", exc)
        return {"added": 0}
    data = res.data if isinstance(res.data, dict) else {}
    added = 0
    for it in (data.get("scenarios") or [])[:n]:
        ch = it.get("channel")
        sender = re.sub(r"\s+", " ", str(it.get("sender") or "")).strip()[:60]
        msg = re.sub(r"[ \t]+", " ", str(it.get("message") or "")).strip()[:600]
        if ch not in CHANNEL_LABEL["en"] or len(sender) < 3 or len(msg) < 15 or _norm(msg) in seen:
            continue
        key = f"{language}:gen:{hashlib.sha256(_norm(msg).encode()).hexdigest()[:12]}"
        store.x(
            "INSERT OR IGNORE INTO practice_scenarios (key, language, channel, sender, message, area, origin, "
            "created_at) VALUES (?,?,?,?,?,?,'local',?)",
            (key, language, ch, sender, msg, "daily_life", now_iso()),
        )
        seen.add(_norm(msg))
        added += 1
    return {"added": added}
