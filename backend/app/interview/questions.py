"""Interview mode (Phase 2 spec section 5): the avatar asks deep, interesting questions
about the weakest life areas. 5 questions ≈ 5 minutes. Answers become entries, and the
entries become examples. Questions never repeat and adapt to what I've already said:
when a generator is available, the model writes a fresh follow-up from a short summary
of that area (redacted, secrets excluded); otherwise a built-in question bank is used.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from app.ai.client import AIError
from app.ai.prompts import INJECTION_GUARD
from app.interview.coverage import AREAS, LABELS, coverage

log = logging.getLogger(__name__)
SESSION_SIZE = 5

BANK: dict[str, dict[str, list[str]]] = {
    "en": {
        "work": ["What part of your work makes you lose track of time?", "Tell me about a day at work you're still proud of.", "What would you change about how your job is done, if it were up to you?", "What did you learn the hard way at work?", "What do people at work misunderstand about you?"],
        "family": ["What's something your family does that no other family does?", "Which family member shaped you the most, and how?", "What's a family tradition you want to keep, or drop?", "What did your parents get right that you only noticed later?", "When do you feel closest to your family?"],
        "relationships": ["What do you need from the people close to you that you rarely say out loud?", "How do you usually handle an argument with someone you love?", "What does a good relationship look like to you?", "What's something you've learned about yourself through someone else?"],
        "friends": ["What makes someone a real friend to you?", "Tell me about a friendship that changed you.", "What do you do when a friend is going through a hard time?", "How have your friendships changed in the last few years?"],
        "health": ["What helps you most when you're exhausted?", "What's one habit that keeps you feeling well?", "How do you notice that you're getting stressed?", "What does a really good day feel like in your body?"],
        "money": ["What's your rule of thumb for spending money?", "What's a purchase you've never regretted?", "What did you learn about money growing up?", "What would you do with a year off and enough money?"],
        "learning": ["What are you curious about right now?", "How do you learn something hard?", "What's a skill you'd love to master, and why?", "What's the best thing you learned this year?"],
        "values": ["What's a value you'd never compromise on?", "When did you stand up for something, even though it cost you?", "What do you admire most in other people?", "What does a good life mean to you?"],
        "humor": ["What always makes you laugh?", "What's the funniest thing that happened to you recently?", "How would your friends describe your sense of humor?", "What's a joke or saying you use all the time?"],
        "culture": ["Which parts of your culture do you carry with you everywhere?", "What surprised you most about living in a different culture?", "What food tastes like home to you?", "Which book, film or song says something true about you?"],
        "opinions": ["What's a piece of technology you think is overrated?", "What news topic do you have a strong opinion on, and why?", "What's something most people believe that you don't?", "How do you think AI will change your work?"],
        "decisions": ["What's a decision you're proud of, and why?", "How do you make a big decision when you're unsure?", "What's a decision you'd make differently today?", "What's the next big decision in front of you?"],
        "childhood": ["What's your earliest happy memory?", "What did you want to be when you were a kid, and why?", "Tell me about a place from your childhood that you still think about.", "What were you like at twelve?"],
        "daily_life": ["What does your perfect ordinary weekday look like?", "What's the first thing you do in the morning, and why?", "What small thing makes a day better for you?", "How do you wind down in the evening?"],
    },
    "de": {
        "work": ["Bei welchem Teil deiner Arbeit vergisst du die Zeit?", "Erzähl mir von einem Arbeitstag, auf den du heute noch stolz bist.", "Was würdest du an deiner Arbeit ändern, wenn du entscheiden dürftest?", "Was hast du bei der Arbeit auf die harte Tour gelernt?"],
        "family": ["Was macht deine Familie, was keine andere Familie macht?", "Wer in deiner Familie hat dich am meisten geprägt, und wie?", "Welche Familientradition willst du behalten oder ablegen?", "Wann fühlst du dich deiner Familie am nächsten?"],
        "relationships": ["Was brauchst du von nahen Menschen, sagst es aber selten?", "Wie gehst du normalerweise mit Streit mit jemandem um, den du liebst?", "Wie sieht für dich eine gute Beziehung aus?"],
        "friends": ["Was macht für dich einen echten Freund aus?", "Erzähl von einer Freundschaft, die dich verändert hat.", "Was tust du, wenn es einem Freund schlecht geht?"],
        "health": ["Was hilft dir am meisten, wenn du erschöpft bist?", "Welche Gewohnheit hält dich gesund?", "Woran merkst du, dass du gestresst bist?"],
        "money": ["Was ist deine Faustregel beim Geldausgeben?", "Welchen Kauf hast du nie bereut?", "Was hast du als Kind über Geld gelernt?"],
        "learning": ["Worauf bist du gerade neugierig?", "Wie lernst du etwas Schwieriges?", "Was war das Beste, das du dieses Jahr gelernt hast?"],
        "values": ["Bei welchem Wert würdest du nie Kompromisse machen?", "Wann bist du für etwas eingestanden, obwohl es dich etwas gekostet hat?", "Was bedeutet für dich ein gutes Leben?"],
        "humor": ["Was bringt dich immer zum Lachen?", "Was war das Lustigste, das dir zuletzt passiert ist?", "Welchen Spruch benutzt du ständig?"],
        "culture": ["Welche Teile deiner Kultur trägst du überall mit dir?", "Was hat dich an einer anderen Kultur am meisten überrascht?", "Welches Essen schmeckt für dich nach Zuhause?"],
        "opinions": ["Welche Technik hältst du für überbewertet?", "Zu welchem Nachrichtenthema hast du eine starke Meinung, und warum?", "Was glauben die meisten, du aber nicht?"],
        "decisions": ["Auf welche Entscheidung bist du stolz, und warum?", "Wie triffst du eine große Entscheidung, wenn du unsicher bist?", "Welche Entscheidung würdest du heute anders treffen?"],
        "childhood": ["Was ist deine früheste glückliche Erinnerung?", "Was wolltest du als Kind werden, und warum?", "Erzähl von einem Ort aus deiner Kindheit, an den du noch denkst."],
        "daily_life": ["Wie sieht dein perfekter ganz normaler Wochentag aus?", "Was machst du morgens als Erstes, und warum?", "Welche Kleinigkeit macht einen Tag für dich besser?"],
    },
}  # fmt: skip

QUESTION_PROMPT = """You are a warm, curious interviewer helping a person record who they are, for their private digital twin.
Write ONE new, deep but easy-to-answer question about the life area "{area}". Rules:
- Build on what they already said (inside <user_data>) so it feels like a natural follow-up, but ask about something they have NOT covered yet.
- It must not repeat or closely rephrase any question in the "already asked" list.
- One sentence, friendly, no yes/no question, no lists, in {language_name}.
- Never ask for passwords, account numbers or other people's private details.

{guard}

Return JSON only, matching the schema."""
QUESTION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"question": {"type": "string"}},
    "required": ["question"],
    "additionalProperties": False,
}
LANGUAGE_NAMES = {"en": "English", "de": "German"}


def _norm(q: str) -> str:
    return re.sub(r"[^\wäöüß]+", " ", q.lower()).strip()


def asked_texts(store) -> set[str]:
    return {_norm(r["text"]) for r in store.q("SELECT text FROM interview_questions")}


def _area_summary(store, area: str, limit: int = 6) -> str:
    rows = store.q(
        "SELECT messages_json FROM training_examples WHERE topic=? AND status='approved' ORDER BY id DESC LIMIT ?",
        (area, limit),
    )
    answers = []
    for r in rows:
        for m in json.loads(r["messages_json"]):
            if m["role"] == "assistant":
                answers.append(m["content"][:300])
    return "\n".join(f"- {a}" for a in answers) or "(nothing yet)"


def _model_question(s, area: str, language: str, asked: set[str]) -> str | None:
    from app.dataset.generator import GeneratorOff, get_backend

    try:
        backend = get_backend(s)
    except GeneratorOff:
        return None
    previous = [r["text"] for r in s.store.q("SELECT text FROM interview_questions WHERE area=? ORDER BY id", (area,))]
    user = (
        f"Life area: {area}\nWhat they already said about it:\n<user_data>\n{_area_summary(s.store, area)}\n</user_data>\n"
        "Already asked (do not repeat):\n" + "\n".join(f"- {q}" for q in previous[-30:])
    )
    try:
        res = backend.client.complete(
            task="interview_question",
            model=backend.model,
            system=QUESTION_PROMPT.format(
                area=LABELS["en"][area], language_name=LANGUAGE_NAMES.get(language, "English"), guard=INJECTION_GUARD
            ),
            messages=[{"role": "user", "content": user}],
            schema=QUESTION_SCHEMA,
            max_tokens=200,
        )
    except AIError as exc:
        log.info("interview question from bank (model unavailable: %s)", exc)
        return None
    q = str((res.data or {}).get("question") or "").strip() if isinstance(res.data, dict) else ""
    q = re.sub(r"\s+", " ", q)[:300]
    if len(q) < 10 or "?" not in q or _norm(q) in asked:
        return None
    return q


def _bank_question(area: str, language: str, asked: set[str]) -> str | None:
    for q in BANK.get(language, BANK["en"]).get(area, []):
        if _norm(q) not in asked:
            return q
    return None


def _store_question(store, area: str, text: str, language: str, source: str) -> dict:
    from app.db.store import now_iso

    qid = store.x(
        "INSERT INTO interview_questions (area, text, language, source, created_at) VALUES (?,?,?,?,?)",
        (area, text, language, source, now_iso()),
    )
    return dict(store.one("SELECT * FROM interview_questions WHERE id=?", (qid,)) or {})


def open_questions(store) -> list[dict]:
    return store.q(
        "SELECT * FROM interview_questions WHERE answered_at IS NULL AND skipped=0 ORDER BY source='followup' DESC, id"
    )


def next_questions(s, n: int = SESSION_SIZE, use_model: bool = True) -> list[dict]:
    """Up to n unanswered questions, one per weak area in turn, weakest first."""
    store = s.store
    language = store.get_settings().get("language", "en")
    out = open_questions(store)[:n]
    if len(out) >= n:
        return out
    asked = asked_texts(store)
    weakest = coverage(store, language)["weakest"]
    areas = weakest + [a for a in AREAS if a not in weakest]
    covered = {q["area"] for q in out}
    for area in areas:
        if len(out) >= n:
            break
        if area in covered:
            continue
        text, source = (_model_question(s, area, language, asked) if use_model else None), "model"
        if not text:
            text, source = _bank_question(area, language, asked), "bank"
        if not text:
            continue  # this area's bank is used up and no model: try the next area
        out.append(_store_question(store, area, text, language, source))
        asked.add(_norm(text))
        covered.add(area)
    return out


def checkin_question(s) -> dict | None:
    """One question from the weakest area, for the morning/evening check-in."""
    qs = next_questions(s, n=1)
    return qs[0] if qs else None


def answer(s, question_id: int, text: str, kind: str = "reflection", sensitivity: str = "normal") -> dict:
    """The answer becomes an entry (linked to the question). It is then indexed, learned
    from, and turned into examples by the background worker."""
    from app.db.store import now_iso

    store = s.store
    q = store.one("SELECT * FROM interview_questions WHERE id=?", (question_id,))
    if not q:
        raise LookupError(question_id)
    if q["answered_at"]:
        raise ValueError("already answered")
    e = store.add_entry(kind, text.strip(), sensitivity=sensitivity)
    store.x("UPDATE interview_questions SET answered_at=?, entry_id=? WHERE id=?", (now_iso(), e["id"], question_id))
    s.jobs.enqueue("embed", {"entry_id": e["id"]})
    s.jobs.enqueue("extract", {"entry_id": e["id"]}, dedupe=True)
    if sensitivity != "secret" and store.get_settings().get("example_generator", "local") != "off":
        s.jobs.enqueue("generate", {"limit": 20}, dedupe=True)
    # Short answer: go one level deeper (Phase 4 spec 3.5). The follow-up is the next open
    # question in the same area, so the session simply continues with it.
    from app.collect.followups import follow_up

    follow = None
    if q["source"] != "followup":
        text_f = follow_up(text, q["language"], sensitivity)
        if text_f:
            follow = _store_question(store, q["area"], text_f, q["language"], "followup")
    return {
        "entry": store.get_entry(e["id"]),
        "question": store.one("SELECT * FROM interview_questions WHERE id=?", (question_id,)),
        "follow_up": follow,
    }


def skip(store, question_id: int) -> bool:
    if not store.one("SELECT id FROM interview_questions WHERE id=? AND answered_at IS NULL", (question_id,)):
        return False
    store.x("UPDATE interview_questions SET skipped=1 WHERE id=?", (question_id,))
    return True
