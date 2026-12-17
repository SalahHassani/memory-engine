"""Life Story, an autobiography interview (Phase 4 spec 3.1).

- 15 chapters, 6 guided questions each (EN/DE); answer by text or voice, in any language.
- Pause any time: a chapter resumes at the first question not yet answered or skipped.
- Progress per chapter ("Childhood: 60%"): handled questions plus the summary.
- Each answer is an entry (memory) and a `story` example in my own words (no generator).
  Secret answers are kept as entries only and never become examples.
- At the end: a short summary in my words (the local model can draft it from my answers;
  I edit it). The summary becomes a "story" memory (an episode), an own-words example,
  and a normal entry that the example generator turns into more examples.
"""

from __future__ import annotations

import logging
import re
from datetime import date
from typing import Any

from app.ai.client import AIError
from app.collect.own_words import add_example
from app.db.store import now_iso

log = logging.getLogger(__name__)

# key -> (coverage area, EN title, DE title)
CHAPTERS: dict[str, tuple[str, str, str]] = {
    "childhood": ("childhood", "Childhood", "Kindheit"),
    "family": ("family", "Family", "Familie"),
    "school": ("learning", "School", "Schule"),
    "friends": ("friends", "Friends", "Freunde"),
    "moving": ("culture", "Moving and migration", "Umzüge und Migration"),
    "studies": ("learning", "Studies", "Studium und Ausbildung"),
    "work": ("work", "Work", "Arbeit"),
    "love": ("relationships", "Love and relationships", "Liebe und Beziehungen"),
    "hard_times": ("values", "Hard times", "Schwere Zeiten"),
    "proud": ("decisions", "Proud moments", "Stolze Momente"),
    "beliefs": ("values", "Beliefs", "Überzeugungen"),
    "places": ("culture", "Places", "Orte"),
    "food": ("culture", "Food", "Essen"),
    "music": ("culture", "Music", "Musik"),
    "future": ("decisions", "The future", "Zukunft"),
}
QUESTIONS: dict[str, dict[str, list[str]]] = {
    "en": {
        "childhood": ["Where did you grow up, and what did it look like?", "What is your earliest memory?", "What did a normal day look like when you were eight?", "Who looked after you, and what were they like?", "What were you afraid of as a child?", "What from your childhood do you still carry with you?"],
        "family": ["Who belongs to your family, the way you see it?", "What were your parents like when you were young?", "What role did you have in your family?", "Which family story gets told again and again?", "What was hard in your family?", "What do you want to pass on from your family, and what not?"],
        "school": ["What was your first school like?", "Which teacher do you remember, and why?", "Which subjects did you love or hate?", "Who were you at school: quiet, loud, the clown, the good student?", "What happened at school that you never forgot?", "What did school teach you that wasn't in any book?"],
        "friends": ["Who was your first best friend?", "How did your group of friends change over the years?", "Which friendship ended, and how?", "What adventure did you have with friends?", "Who are your closest friends today, and why them?", "What kind of friend are you?"],
        "moving": ["Where have you lived, in order?", "Which move was the biggest change?", "What did you leave behind when you moved?", "What was strange or hard when you arrived somewhere new?", "When did a new place start to feel like home?", "Where do you feel you belong today?"],
        "studies": ["What did you study or train in, and why that?", "What was that time of your life like?", "Who influenced you most then?", "What was your biggest struggle while studying?", "What do you still use from it today?", "What would you study if you started again?"],
        "work": ["What was your first job, and what did you earn?", "How did you get to the work you do now?", "What was the best team you worked in?", "What was your worst day at work?", "What are you good at that others notice?", "What does work mean to you?"],
        "love": ["When did you first fall in love?", "What did your first relationship teach you?", "How did you meet the person who mattered most?", "What does love look like in everyday life for you?", "What was the hardest moment in a relationship?", "What do you know about love now that you didn't before?"],
        "hard_times": ["What was the hardest time in your life so far?", "What helped you get through it?", "Who was there for you, and who wasn't?", "What did you learn about yourself then?", "How do you look back on it today?", "What would you tell someone going through the same?"],
        "proud": ["What are you most proud of?", "When did you surprise yourself?", "What took a long time but was worth it?", "When did you do the right thing even though it was hard?", "What would your younger self be proud of today?", "Who are you proud of, and why?"],
        "beliefs": ["What do you believe in?", "Did you grow up with religion or a worldview, and what happened to it?", "Which belief of yours changed over time?", "What do you think happens when we die?", "What do you think is the meaning of life, for you?", "Which value would you defend no matter what?"],
        "places": ["Which place in the world means the most to you?", "Describe the room you spent most time in as a kid.", "Which trip changed how you see things?", "Where do you go when you need to think?", "Which place would you love to see before you die?", "What does home smell or sound like?"],
        "food": ["What did you eat most as a child?", "Who cooked in your family, and what was their best dish?", "Which food reminds you of a specific person?", "What can you cook really well?", "What's a meal you'll never forget, and why?", "What does food mean to you: fuel, comfort, culture, fun?"],
        "music": ["What music played at home when you were young?", "Which was the first album or song that felt like yours?", "Which song belongs to a specific moment in your life?", "Do you play or sing? Tell me about it.", "What music do you listen to when you're sad, or happy?", "Which concert or musical moment do you remember best?"],
        "future": ["Where do you see yourself in ten years?", "What do you still want to learn or try?", "What are you worried about for the future?", "What do you hope people will remember about you?", "What would you like to change about how you live?", "What message would you leave for your future self?"],
    },
    "de": {
        "childhood": ["Wo bist du aufgewachsen, und wie sah es dort aus?", "Was ist deine früheste Erinnerung?", "Wie sah ein normaler Tag aus, als du acht warst?", "Wer hat sich um dich gekümmert, und wie waren sie?", "Wovor hattest du als Kind Angst?", "Was aus deiner Kindheit trägst du heute noch mit dir?"],
        "family": ["Wer gehört für dich zu deiner Familie?", "Wie waren deine Eltern, als du klein warst?", "Welche Rolle hattest du in deiner Familie?", "Welche Familiengeschichte wird immer wieder erzählt?", "Was war schwer in deiner Familie?", "Was willst du aus deiner Familie weitergeben, und was nicht?"],
        "school": ["Wie war deine erste Schule?", "An welche Lehrerin oder welchen Lehrer erinnerst du dich, und warum?", "Welche Fächer hast du geliebt oder gehasst?", "Wer warst du in der Schule: leise, laut, der Clown, der Streber?", "Was ist in der Schule passiert, das du nie vergessen hast?", "Was hat dir die Schule beigebracht, das in keinem Buch stand?"],
        "friends": ["Wer war dein erster bester Freund oder deine erste beste Freundin?", "Wie hat sich dein Freundeskreis über die Jahre verändert?", "Welche Freundschaft ist zu Ende gegangen, und wie?", "Welches Abenteuer hast du mit Freunden erlebt?", "Wer sind heute deine engsten Freunde, und warum sie?", "Was für ein Freund bist du?"],
        "moving": ["Wo hast du überall gewohnt, der Reihe nach?", "Welcher Umzug war die größte Veränderung?", "Was hast du beim Umzug zurückgelassen?", "Was war seltsam oder schwer, als du irgendwo neu angekommen bist?", "Wann hat sich ein neuer Ort wie Zuhause angefühlt?", "Wo fühlst du dich heute zugehörig?"],
        "studies": ["Was hast du studiert oder gelernt, und warum gerade das?", "Wie war diese Zeit deines Lebens?", "Wer hat dich damals am meisten beeinflusst?", "Was war dein größter Kampf in dieser Zeit?", "Was davon nutzt du heute noch?", "Was würdest du studieren, wenn du neu anfangen könntest?"],
        "work": ["Was war dein erster Job, und was hast du verdient?", "Wie bist du zu deiner heutigen Arbeit gekommen?", "Was war das beste Team, in dem du gearbeitet hast?", "Was war dein schlimmster Arbeitstag?", "Worin bist du gut, das anderen auffällt?", "Was bedeutet Arbeit für dich?"],
        "love": ["Wann hast du dich zum ersten Mal verliebt?", "Was hat dir deine erste Beziehung beigebracht?", "Wie hast du den Menschen kennengelernt, der dir am meisten bedeutet hat?", "Wie sieht Liebe für dich im Alltag aus?", "Was war der schwerste Moment in einer Beziehung?", "Was weißt du heute über Liebe, was du früher nicht wusstest?"],
        "hard_times": ["Was war bisher die schwerste Zeit in deinem Leben?", "Was hat dir geholfen, sie durchzustehen?", "Wer war für dich da, und wer nicht?", "Was hast du damals über dich gelernt?", "Wie blickst du heute darauf zurück?", "Was würdest du jemandem sagen, der dasselbe durchmacht?"],
        "proud": ["Worauf bist du am meisten stolz?", "Wann hast du dich selbst überrascht?", "Was hat lange gedauert, sich aber gelohnt?", "Wann hast du das Richtige getan, obwohl es schwer war?", "Worauf wäre dein jüngeres Ich heute stolz?", "Auf wen bist du stolz, und warum?"],
        "beliefs": ["Woran glaubst du?", "Bist du mit Religion oder einer Weltanschauung aufgewachsen, und was ist daraus geworden?", "Welche Überzeugung hat sich bei dir mit der Zeit geändert?", "Was glaubst du, passiert, wenn wir sterben?", "Was ist für dich der Sinn des Lebens?", "Welchen Wert würdest du immer verteidigen?"],
        "places": ["Welcher Ort auf der Welt bedeutet dir am meisten?", "Beschreib das Zimmer, in dem du als Kind die meiste Zeit verbracht hast.", "Welche Reise hat verändert, wie du Dinge siehst?", "Wohin gehst du, wenn du nachdenken musst?", "Welchen Ort möchtest du unbedingt noch sehen?", "Wie riecht oder klingt Zuhause?"],
        "food": ["Was hast du als Kind am meisten gegessen?", "Wer hat in deiner Familie gekocht, und was war das beste Gericht?", "Welches Essen erinnert dich an einen bestimmten Menschen?", "Was kannst du richtig gut kochen?", "An welches Essen wirst du dich immer erinnern, und warum?", "Was bedeutet Essen für dich: Treibstoff, Trost, Kultur, Spaß?"],
        "music": ["Welche Musik lief bei dir zu Hause, als du klein warst?", "Welches Album oder Lied hat sich zuerst wie deins angefühlt?", "Welches Lied gehört zu einem bestimmten Moment in deinem Leben?", "Spielst du ein Instrument oder singst du? Erzähl davon.", "Welche Musik hörst du, wenn du traurig oder glücklich bist?", "An welches Konzert oder welchen Musikmoment erinnerst du dich am besten?"],
        "future": ["Wo siehst du dich in zehn Jahren?", "Was willst du noch lernen oder ausprobieren?", "Worüber machst du dir Sorgen, wenn du an die Zukunft denkst?", "Woran sollen sich die Menschen bei dir erinnern?", "Was würdest du gern an deinem Leben ändern?", "Welche Nachricht würdest du deinem zukünftigen Ich hinterlassen?"],
    },
}  # fmt: skip

SUMMARY_PROMPT = """You help a person write the summary of one chapter of their life story, "{title}".
Write a short summary (80-150 words) in the FIRST PERSON, in {language}, using their own words and phrases from the answers
inside <user_data> as much as possible. Do not invent anything that is not in the answers. No headings, no lists.
{guard}
Return JSON only."""
SUMMARY_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {"summary": {"type": "string"}},
    "required": ["summary"],
    "additionalProperties": False,
}


def _language(s) -> str:
    lang = s.store.get_settings().get("language", "en")
    return lang if lang in QUESTIONS else "en"


def title(key: str, language: str) -> str:
    _, en, de = CHAPTERS[key]
    return de if language == "de" else en


def _questions(key: str, language: str) -> list[str]:
    return QUESTIONS.get(language, QUESTIONS["en"])[key]


def _chapter_row(store, key: str) -> dict:
    store.x("INSERT OR IGNORE INTO life_story_chapters (key) VALUES (?)", (key,))
    return store.one("SELECT * FROM life_story_chapters WHERE key=?", (key,)) or {}


def _state(store, key: str, language: str) -> dict:
    qs = _questions(key, language)
    ch = store.one("SELECT * FROM life_story_chapters WHERE key=?", (key,)) or {}
    rows = store.q("SELECT * FROM life_story_answers WHERE chapter_key=? ORDER BY question_index", (key,))
    handled = {r["question_index"] for r in rows}
    nxt = next((i for i in range(len(qs)) if i not in handled), None)
    summary_done = bool(ch.get("summary"))
    progress = round(100 * (len(handled) + (1 if summary_done else 0)) / (len(qs) + 1))
    status = "done" if summary_done else "summary" if nxt is None else "in_progress" if handled else "not_started"
    return {
        "key": key,
        "title": title(key, language),
        "area": CHAPTERS[key][0],
        "total": len(qs),
        "answered": sum(1 for r in rows if r["status"] == "answered"),
        "handled": len(handled),
        "progress": progress,
        "status": status,
        "next_index": nxt,
        "next_question": qs[nxt] if nxt is not None else None,
        "summary": ch.get("summary"),
        "summary_draft": ch.get("summary_draft"),
    }


def chapters(s) -> list[dict]:
    language = _language(s)
    return [_state(s.store, k, language) for k in CHAPTERS]


def chapter(s, key: str) -> dict:
    if key not in CHAPTERS:
        raise LookupError(key)
    language = _language(s)
    st = _state(s.store, key, language)
    st["answers"] = [
        {k: r[k] for k in ("id", "question_index", "question", "answer", "status", "sensitivity")}
        for r in s.store.q("SELECT * FROM life_story_answers WHERE chapter_key=? ORDER BY question_index", (key,))
    ]
    return st


def answer(s, key: str, index: int, text: str | None, *, skip: bool = False, sensitivity: str = "normal") -> dict:
    if key not in CHAPTERS:
        raise LookupError(key)
    store = s.store
    language = _language(s)
    qs = _questions(key, language)
    if not 0 <= index < len(qs):
        raise LookupError(index)
    if store.one("SELECT id FROM life_story_answers WHERE chapter_key=? AND question_index=?", (key, index)):
        raise ValueError("already answered")
    ch = _chapter_row(store, key)
    if not ch.get("started_at"):
        store.x("UPDATE life_story_chapters SET started_at=? WHERE key=?", (now_iso(), key))
    question = qs[index]
    entry_id = example_id = None
    text = (text or "").strip()
    if skip or not text:
        status, text_or_none = "skipped", None
    else:
        status, text_or_none = "answered", text
        e = store.add_entry("life_story", text, sensitivity=sensitivity, context=f"{title(key, language)}: {question}")
        entry_id = e["id"]
        # The answer itself is the example (my words); the generator leaves this entry alone.
        store.x("UPDATE entries SET examples_generated_at=? WHERE id=?", (now_iso(), entry_id))
        if getattr(s, "jobs", None) is not None:
            s.jobs.enqueue("embed", {"entry_id": entry_id})
            s.jobs.enqueue("extract", {"entry_id": entry_id}, dedupe=True)
        if sensitivity != "secret":
            example_id = add_example(
                s,
                question,
                text,
                type_="story",
                topic=CHAPTERS[key][0],
                language=language,
                source_kind="life_story",
                entry_id=entry_id,
            )
    store.x(
        "INSERT INTO life_story_answers (chapter_key, question_index, question, answer, status, sensitivity, entry_id, "
        "example_id, created_at) VALUES (?,?,?,?,?,?,?,?,?)",
        (key, index, question, text_or_none, status, sensitivity, entry_id, example_id, now_iso()),
    )
    return chapter(s, key)


def draft_summary(s, key: str) -> dict:
    """A first-person draft from my (non-secret) answers, by the local model only."""
    if key not in CHAPTERS:
        raise LookupError(key)
    store, language = s.store, _language(s)
    rows = store.q(
        "SELECT question, answer FROM life_story_answers WHERE chapter_key=? AND status='answered' "
        "AND sensitivity != 'secret' ORDER BY question_index",
        (key,),
    )
    if not rows:
        raise ValueError("answer a few questions first")
    local_ai = getattr(s, "local_ai", None)
    if local_ai is None:
        raise ValueError("The local model isn't available. Write the summary yourself.")
    from app.ai.prompts import INJECTION_GUARD

    answers = "\n\n".join(f"Q: {r['question']}\nA: {r['answer']}" for r in rows)
    try:
        res = local_ai.complete(
            task="life_story_summary",
            model=store.get_settings().get("ollama_model") or "qwen2.5:7b-instruct",
            system=SUMMARY_PROMPT.format(
                title=CHAPTERS[key][1], language="German" if language == "de" else "English", guard=INJECTION_GUARD
            ),
            messages=[{"role": "user", "content": f"<user_data>\n{answers}\n</user_data>"}],
            schema=SUMMARY_SCHEMA,
            max_tokens=500,
        )
    except AIError as exc:
        raise ValueError(str(exc)) from exc
    draft = str((res.data or {}).get("summary") or "").strip() if isinstance(res.data, dict) else ""
    draft = re.sub(r"[ \t]+", " ", draft)[:2000]
    if len(draft) < 20:
        raise ValueError("The local model gave no usable draft. Write the summary yourself.")
    _chapter_row(store, key)
    store.x("UPDATE life_story_chapters SET summary_draft=? WHERE key=?", (draft, key))
    return {"draft": draft}


def _norm(t: str) -> str:
    return re.sub(r"\s+", " ", t).strip().lower()


def save_summary(s, key: str, text: str) -> dict:
    if key not in CHAPTERS:
        raise LookupError(key)
    store, language = s.store, _language(s)
    text = text.strip()
    if len(text.split()) < 10:
        raise ValueError("write a few sentences")
    ch = _chapter_row(store, key)
    if ch.get("summary"):
        raise ValueError("summary already saved")
    draft = ch.get("summary_draft") or ""
    origin = "own_words"
    if draft:
        origin = "generated" if _norm(draft) == _norm(text) else "light_edit"
    t = title(key, language)
    # Normal entry: memory, plus the example generator makes more examples from it.
    e = store.add_entry("life_story", text, context=f"Life Story: {t} (summary)")
    if getattr(s, "jobs", None) is not None:
        s.jobs.enqueue("embed", {"entry_id": e["id"]})
        s.jobs.enqueue("extract", {"entry_id": e["id"]}, dedupe=True)
    # The "story" memory the twin can recall.
    ep = store.add_episode(e["id"], date.today().isoformat(), f"{t}: {text}")
    try:
        s.retriever.index_episode(ep, f"{t}: {text}")
    except Exception:  # noqa: BLE001 (the embed job catches up)
        log.info("episode index deferred")
    ask = f"Erzähl mir aus deinem Leben: {t}." if language == "de" else f"Tell me about this part of your life: {t}."
    example_id = add_example(
        s,
        ask,
        text,
        type_="story",
        topic=CHAPTERS[key][0],
        language=language,
        source_kind="life_story",
        entry_id=e["id"],
        origin_quality=origin,
    )
    store.x(
        "UPDATE life_story_chapters SET summary=?, summary_entry_id=?, summary_example_id=?, finished_at=? WHERE key=?",
        (text, e["id"], example_id, now_iso(), key),
    )
    return chapter(s, key)


def transcribe(s, audio: bytes) -> str:
    """Voice answer -> text to edit. In memory only; the audio is not stored."""
    text, _, _ = s.transcriber.transcribe(audio, s.store.get_settings().get("language"))
    return str(text).strip()
