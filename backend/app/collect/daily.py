"""Daily Question (Phase 4 spec 3.4): one deep, easy question a day on Home.

- Never repeats: neither an earlier daily question nor an interview question.
- Rotates across the coverage areas: weakest areas first, but an area used in the last
  week is skipped while others are left.
- Built-in EN/DE bank; when it runs dry, the local model (Ollama) writes a new one.
  If neither works there is simply no question that day.
- The answer is a normal entry (kind daily_question, with the question as context), so
  it is searched, extracted into facts and turned into examples like an interview answer.
"""

from __future__ import annotations

import logging
import re
from datetime import date, timedelta

from app.ai.client import AIError
from app.db.store import now_iso
from app.interview.coverage import AREAS, LABELS, coverage

log = logging.getLogger(__name__)
ROTATION_DAYS = 7

BANK: dict[str, dict[str, list[str]]] = {
    "en": {
        "childhood": ["What's a smell that takes you back to childhood?", "Which game did you play for hours as a kid?", "What was the best present you got as a child, and why?", "Who was your hero when you were ten?"],
        "family": ["What's a sentence your mother or father always said?", "Which family meal do you remember best?", "What did you inherit from your family that isn't a thing?", "What's a story your family tells about you?"],
        "work": ["What's the most useful thing a colleague ever taught you?", "Which moment at work made you feel really competent?", "What kind of work would you do for free?", "What's a work habit you're proud of?"],
        "friends": ["Which friend would you call at 3 a.m., and why them?", "What's the best evening you spent with friends recently?", "What did a friend once do that you never forgot?", "How do you make new friends as an adult?"],
        "relationships": ["What's a small gesture that makes you feel loved?", "What did your last big argument teach you?", "What's something you'd like people to understand about you without explaining?", "Who do you feel completely yourself with?"],
        "health": ["What does your body tell you when you need a break?", "Which place makes you breathe more slowly?", "What's your best trick to fall asleep?", "Which kind of movement do you actually enjoy?"],
        "money": ["What's the best money you ever spent on an experience?", "What would you never pay a lot for?", "What's a money mistake that taught you something?", "What does feeling financially safe mean to you?"],
        "learning": ["What's something you learned recently that surprised you?", "Which teacher do you still think about?", "What's a topic you could talk about for an hour?", "What did you fail at before you got good at it?"],
        "values": ["What's a rule you live by that nobody taught you?", "When did you last change your mind about something important?", "What would you like people to say about you when you're not in the room?", "What's something you refuse to do even if everyone else does?"],
        "humor": ["What's a joke that still makes you laugh years later?", "What's the most embarrassing thing that's funny now?", "Which person makes you laugh the most, and how?", "What's something silly you do when nobody's watching?"],
        "culture": ["Which song takes you straight back to a specific year?", "What's a word from your language that has no good translation?", "Which holiday do you love most, and how do you spend it?", "What's a book or film you recommend to everyone?"],
        "opinions": ["What's an opinion you hold that would start a debate at dinner?", "Which app could you happily live without?", "What's a trend you just don't get?", "What should every school teach that most don't?"],
        "decisions": ["What's a small decision that changed a lot?", "When did you trust your gut, and was it right?", "What's a decision you keep postponing?", "Who do you ask when you can't decide?"],
        "daily_life": ["What's your favourite five minutes of an ordinary day?", "What's always in your bag or pocket?", "What does your Sunday look like when nothing is planned?", "Which everyday object would you miss most?"],
    },
    "de": {
        "childhood": ["Welcher Geruch erinnert dich an deine Kindheit?", "Welches Spiel hast du als Kind stundenlang gespielt?", "Was war das beste Geschenk deiner Kindheit, und warum?", "Wer war dein Held, als du zehn warst?"],
        "family": ["Welchen Satz hat deine Mutter oder dein Vater immer gesagt?", "An welches Familienessen erinnerst du dich am besten?", "Was hast du von deiner Familie geerbt, das kein Ding ist?", "Welche Geschichte erzählt deine Familie über dich?"],
        "work": ["Was ist das Nützlichste, das dir ein Kollege beigebracht hat?", "In welchem Moment bei der Arbeit hast du dich richtig kompetent gefühlt?", "Welche Arbeit würdest du auch umsonst machen?", "Auf welche Arbeitsgewohnheit bist du stolz?"],
        "friends": ["Welchen Freund würdest du um 3 Uhr nachts anrufen, und warum?", "Was war der schönste Abend mit Freunden in letzter Zeit?", "Was hat ein Freund mal für dich getan, das du nie vergessen hast?", "Wie findest du als Erwachsener neue Freunde?"],
        "relationships": ["Welche kleine Geste gibt dir das Gefühl, geliebt zu werden?", "Was hat dir dein letzter großer Streit beigebracht?", "Bei wem fühlst du dich ganz du selbst?", "Was sollen Menschen über dich verstehen, ohne dass du es erklärst?"],
        "health": ["Woran merkt dein Körper, dass du eine Pause brauchst?", "An welchem Ort atmest du ruhiger?", "Was ist dein bester Trick zum Einschlafen?", "Welche Bewegung macht dir wirklich Spaß?"],
        "money": ["Wofür hast du am liebsten Geld für ein Erlebnis ausgegeben?", "Wofür würdest du nie viel bezahlen?", "Welcher Geldfehler hat dich etwas gelehrt?", "Was bedeutet finanzielle Sicherheit für dich?"],
        "learning": ["Was hast du zuletzt gelernt, das dich überrascht hat?", "An welche Lehrerin oder welchen Lehrer denkst du heute noch?", "Über welches Thema könntest du eine Stunde reden?", "Woran bist du erst gescheitert, bevor du gut darin wurdest?"],
        "values": ["Nach welcher Regel lebst du, die dir niemand beigebracht hat?", "Wann hast du zuletzt deine Meinung zu etwas Wichtigem geändert?", "Was sollen Menschen über dich sagen, wenn du nicht im Raum bist?", "Was machst du nicht, auch wenn alle anderen es tun?"],
        "humor": ["Welcher Witz bringt dich noch nach Jahren zum Lachen?", "Was war mal peinlich und ist heute lustig?", "Wer bringt dich am meisten zum Lachen, und wie?", "Was machst du Albernes, wenn niemand zusieht?"],
        "culture": ["Welches Lied bringt dich direkt in ein bestimmtes Jahr zurück?", "Welches Wort aus deiner Sprache lässt sich nicht gut übersetzen?", "Welchen Feiertag liebst du am meisten, und wie verbringst du ihn?", "Welches Buch oder welchen Film empfiehlst du allen?"],
        "opinions": ["Welche Meinung von dir würde beim Abendessen eine Diskussion auslösen?", "Auf welche App könntest du gut verzichten?", "Welchen Trend verstehst du einfach nicht?", "Was sollte jede Schule unterrichten, was die meisten nicht tun?"],
        "decisions": ["Welche kleine Entscheidung hat viel verändert?", "Wann hast du auf dein Bauchgefühl gehört, und lag es richtig?", "Welche Entscheidung schiebst du immer wieder auf?", "Wen fragst du, wenn du dich nicht entscheiden kannst?"],
        "daily_life": ["Was sind deine liebsten fünf Minuten an einem ganz normalen Tag?", "Was hast du immer in der Tasche?", "Wie sieht dein Sonntag aus, wenn nichts geplant ist?", "Welchen Alltagsgegenstand würdest du am meisten vermissen?"],
    },
}  # fmt: skip

PROMPT = """Write ONE new daily question for a person's private journal about the life area "{area}".
It should be deep but answerable in 30 seconds, friendly and concrete, one sentence, no yes/no question,
in {language}. It must not repeat or closely rephrase any question in the list below.
Never ask for passwords, account numbers or other people's private details.
Return JSON only."""
SCHEMA = {
    "type": "object",
    "properties": {"question": {"type": "string"}},
    "required": ["question"],
    "additionalProperties": False,
}


def _norm(q: str) -> str:
    return re.sub(r"[^\wäöüß]+", " ", q.lower()).strip()


def _asked(store) -> set[str]:
    rows = store.q("SELECT text FROM daily_questions UNION ALL SELECT text FROM interview_questions")
    return {_norm(r["text"]) for r in rows}


def _row(r) -> dict:
    return {k: r[k] for k in ("id", "day", "area", "language", "text", "source", "entry_id", "status")} | {
        "area_label": LABELS.get(r["language"], LABELS["en"]).get(r["area"], r["area"])
    }


def _area_order(s, day: str) -> list[str]:
    """Weakest coverage first; areas used in the last week go to the back."""
    language = s.store.get_settings().get("language", "en")
    weakest = [c["area"] for c in sorted(coverage(s.store, language)["areas"], key=lambda c: c["approved"])]
    since = (date.fromisoformat(day) - timedelta(days=ROTATION_DAYS)).isoformat()
    recent = {r["area"] for r in s.store.q("SELECT area FROM daily_questions WHERE day > ? AND day < ?", (since, day))}
    order = [a for a in weakest if a not in recent] + [a for a in weakest if a in recent]
    return order or list(AREAS)


def _local_question(s, area: str, language: str, asked: set[str]) -> str | None:
    local_ai = getattr(s, "local_ai", None)
    if local_ai is None:
        return None
    previous = [r["text"] for r in s.store.q("SELECT text FROM daily_questions WHERE area=? ORDER BY id", (area,))]
    try:
        res = local_ai.complete(
            task="daily_question",
            model=s.store.get_settings().get("ollama_model") or "qwen2.5:7b-instruct",
            system=PROMPT.format(area=LABELS["en"][area], language="German" if language == "de" else "English"),
            messages=[{"role": "user", "content": "Already asked:\n" + "\n".join(f"- {q}" for q in previous[-40:])}],
            schema=SCHEMA,
            max_tokens=120,
        )
    except AIError as exc:
        log.info("no daily question from the local model: %s", exc)
        return None
    q = str((res.data or {}).get("question") or "").strip() if isinstance(res.data, dict) else ""
    q = re.sub(r"\s+", " ", q)[:300]
    if len(q) < 10 or not q.endswith("?") or _norm(q) in asked:
        return None
    return q


def today(s, day: str | None = None) -> dict | None:
    """Today's question; picked (and stored) on first call of the day."""
    day = day or date.today().isoformat()
    r = s.store.one("SELECT * FROM daily_questions WHERE day=?", (day,))
    if r:
        return _row(r)
    language = s.store.get_settings().get("language", "en")
    asked = _asked(s.store)
    order = _area_order(s, day)
    bank = BANK.get(language, BANK["en"])
    for area in order:
        for q in bank.get(area, []):
            if _norm(q) not in asked:
                return _store(s, day, area, language, q, "bank")
    for area in order[:3]:  # bank used up: ask the local model about the weakest areas
        generated = _local_question(s, area, language, asked)
        if generated:
            return _store(s, day, area, language, generated, "local")
    return None


def _store(s, day: str, area: str, language: str, text: str, source: str) -> dict:
    s.store.x(
        "INSERT OR IGNORE INTO daily_questions (day, area, language, text, source) VALUES (?,?,?,?,?)",
        (day, area, language, text, source),
    )
    return _row(s.store.one("SELECT * FROM daily_questions WHERE day=?", (day,)))


def answer(s, qid: int, text: str, sensitivity: str = "normal") -> dict:
    q = s.store.one("SELECT * FROM daily_questions WHERE id=?", (qid,))
    if not q:
        raise LookupError(qid)
    if q["status"] == "answered":
        raise ValueError("already answered")
    e = s.store.add_entry("daily_question", text.strip(), sensitivity=sensitivity, context=q["text"])
    s.store.x(
        "UPDATE daily_questions SET status='answered', entry_id=?, answered_at=? WHERE id=?", (e["id"], now_iso(), qid)
    )
    s.jobs.enqueue("embed", {"entry_id": e["id"]})
    s.jobs.enqueue("extract", {"entry_id": e["id"]}, dedupe=True)
    from app.collect.followups import follow_up

    return {
        "entry": e,
        "question": _row(s.store.one("SELECT * FROM daily_questions WHERE id=?", (qid,))),
        "follow_up": follow_up(text, q["language"], sensitivity),
    }


def more(s, qid: int, text: str) -> dict:
    """Answer the follow-up on a short answer: a second entry with the follow-up as context."""
    from app.collect.followups import follow_up

    q = s.store.one("SELECT * FROM daily_questions WHERE id=?", (qid,))
    if not q or not q["entry_id"]:
        raise LookupError(qid)
    first = s.store.get_entry(q["entry_id"])
    asked = follow_up(first["text"], q["language"], first["sensitivity"]) if first else None
    if not asked:
        raise ValueError("no follow-up for this answer")
    if s.store.one("SELECT id FROM entries WHERE kind='daily_question' AND context=?", (asked,)):
        raise ValueError("already answered")
    e = s.store.add_entry("daily_question", text.strip(), sensitivity=first["sensitivity"], context=asked)
    s.jobs.enqueue("embed", {"entry_id": e["id"]})
    s.jobs.enqueue("extract", {"entry_id": e["id"]}, dedupe=True)
    return {"entry": e}


def skip(s, qid: int) -> bool:
    if not s.store.one("SELECT id FROM daily_questions WHERE id=?", (qid,)):
        return False
    s.store.x("UPDATE daily_questions SET status='skipped' WHERE id=? AND status='open'", (qid,))
    return True
