"""Example generation pipeline (Phase 2 spec section 2).

Select -> generate -> clean -> check -> store:
1. Select new sources since the last run: entries (text, voice transcripts, check-ins,
   reflections) and the chat messages I wrote. Corrections become examples the moment I
   make them (memory/facts.py), so they need no model.
2. Generate 2-6 chat-format examples per source with the chosen backend: the local
   Ollama model (default) or Claude (explicit opt-in). The source is passed as data
   inside <user_data>, never as instructions.
3. Clean locally: third-party names -> roles, secret-tagged facts masked before the model
   sees the text, redacted values stay masked (restore=False).
4. Check: faithfulness (local + a model support check), voice, duplicates, safety.
   Below 0.5 -> auto-rejected but kept visible.
5. Store as `pending` for review. Every model call is in the "what was sent" log.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

import numpy as np

from app.ai.client import AIError
from app.ai.prompts import INJECTION_GUARD
from app.daily.style import _lang
from app.dataset import quality
from app.dataset.anonymize import Person, anonymize
from app.dataset.schema import LANGUAGES, TOPICS, TYPES, system_message
from app.memory.people import all_people
from app.quality.tags import SHORT_WORDS

log = logging.getLogger(__name__)
MIN_EXAMPLES, MAX_EXAMPLES = 2, 6
MIN_SOURCE_CHARS = 40
SECRET_MASK = "[REDACTED_SECRET]"


class GeneratorOff(Exception):
    pass


GENERATION_PROMPT = """You turn one journal entry (or chat message) written by a person into training examples for a private model that should learn to answer exactly like them.

For the entry inside <user_data>, write {min_n} to {max_n} examples. Each example is:
- "question": a natural question or situation someone could put to this person, which the entry answers. Vary them: casual and formal, short and long. Write questions in the languages this person actually uses ({languages}); mostly in the entry's own language.
- "answer": how this person responds, in THEIR OWN WORDS. Copy their exact sentences and phrases from the entry; only trim or lightly join them. Do not paraphrase, do not "improve" their wording, keep their slang and sentence length. First person ("I…").
- "type": one of {types}.
- "topic": one of {topics}.
- "language": ISO code of the answer (de, en, ur, …).

Hard rules:
- Never invent facts, opinions, events, names, numbers or dates that are not in the entry. If the entry only supports two examples, write two.
- Other people are roles, never names: "my sister", "a colleague", "a friend". No other person's private details (health, money, secrets) in the answer.
- Keep placeholders like [EMAIL_1] or [REDACTED_SECRET] out of the answer: skip the sentence instead.
- The answer must be traceable to the entry.

{guard}

Return JSON only, matching the schema."""

GENERATION_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "examples": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "question": {"type": "string"},
                    "answer": {"type": "string"},
                    "type": {"type": "string", "enum": list(TYPES)},
                    "topic": {"type": "string", "enum": list(TOPICS)},
                    "language": {"type": "string"},
                },
                "required": ["question", "answer", "type", "topic", "language"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["examples"],
    "additionalProperties": False,
}

SUPPORT_PROMPT = """You check training examples against the journal entry they were made from.
For each numbered answer, say whether everything it states is supported by the entry inside <user_data> (true) or whether it adds facts, opinions, events, names, numbers or dates that are not in the entry (false).

{guard}

Return JSON only, matching the schema."""

SUPPORT_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "results": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {"index": {"type": "integer"}, "supported": {"type": "boolean"}},
                "required": ["index", "supported"],
                "additionalProperties": False,
            },
        }
    },
    "required": ["results"],
    "additionalProperties": False,
}


@dataclass
class Source:
    kind: str  # entry | chat
    ref: int  # entries.id or messages.id
    text: str
    context: str | None = None  # chat: what the twin asked before
    entry_id: int | None = None
    date: str | None = None
    origin: str = "entry"  # source_kind stored on the examples: entry | chat | interview | import


@dataclass
class Backend:
    client: Any
    model: str
    name: str  # local | claude


def get_backend(s) -> Backend:
    st = s.store.get_settings()
    gen = st.get("example_generator", "local")
    if gen == "local":
        return Backend(s.local_ai, st.get("ollama_model") or "qwen2.5:7b-instruct", "local")
    if gen == "claude":
        if not st.get("claude_generator_opt_in"):
            raise GeneratorOff("Claude as generator needs the opt-in in Settings.")
        return Backend(s.ai, s.config.chat_model, "claude")
    raise GeneratorOff("Example generation is off (Settings).")


# ---- 1. select -------------------------------------------------------------------
def pending_sources(store, limit: int = 50) -> list[Source]:
    out: list[Source] = []
    for e in store.q(
        "SELECT e.id, e.text, e.created_at, e.import_id, COALESCE(q.text, e.context) AS asked FROM entries e "
        "LEFT JOIN interview_questions q ON q.entry_id = e.id "
        "WHERE e.examples_generated_at IS NULL AND e.sensitivity != 'secret' "
        "AND e.status IN ('new','processed') AND length(trim(e.text)) >= ? "
        # Phase 4 spec 4: very short entries are mood data only, and an entry that looks
        # sensitive waits until I said whether it is private or secret.
        "AND (length(trim(e.text)) - length(replace(trim(e.text), ' ', '')) + 1) >= ? "
        "AND NOT EXISTS (SELECT 1 FROM entry_tags t WHERE t.entry_id = e.id AND t.kind = 'sensitivity' "
        "AND t.status = 'suggested') ORDER BY e.id LIMIT ?",
        (MIN_SOURCE_CHARS, SHORT_WORDS, limit),
    ):
        origin = "import" if e["import_id"] else "interview" if e["asked"] else "entry"
        out.append(
            Source(
                "entry",
                e["id"],
                e["text"],
                context=e["asked"],
                entry_id=e["id"],
                date=e["created_at"][:10],
                origin=origin,
            )
        )
    left = limit - len(out)
    if left > 0:
        for m in store.q(
            "SELECT m.id, m.content, m.created_at, (SELECT p.content FROM messages p WHERE p.conversation_id = "
            "m.conversation_id AND p.id < m.id AND p.role='assistant' ORDER BY p.id DESC LIMIT 1) AS asked "
            "FROM messages m WHERE m.role='user' AND m.examples_generated_at IS NULL AND length(trim(m.content)) >= ? "
            "ORDER BY m.id LIMIT ?",
            (MIN_SOURCE_CHARS, left),
        ):
            out.append(
                Source("chat", m["id"], m["content"], context=m["asked"], date=m["created_at"][:10], origin="chat")
            )
    return out


def mark_done(store, src: Source) -> None:
    from app.db.store import now_iso

    table = "entries" if src.kind == "entry" else "messages"
    store.x(f"UPDATE {table} SET examples_generated_at=? WHERE id=?", (now_iso(), src.ref))


# ---- helpers ---------------------------------------------------------------------
def _mask_secrets(text: str, secrets: list[str]) -> str:
    for sec in sorted(secrets, key=len, reverse=True):
        if len(sec) >= 3:
            text = re.sub(re.escape(sec), SECRET_MASK, text, flags=re.I)
    return text


def _languages(style: dict | None) -> str:
    langs = (style or {}).get("languages") or {}
    return ", ".join(langs) if langs else "the entry's language"


def _clean(s: Any, limit: int) -> str:
    return re.sub(r"[ \t]+", " ", str(s or "")).strip()[:limit]


def parse_examples(data: Any) -> list[dict]:
    items = data.get("examples") if isinstance(data, dict) else None
    out = []
    for it in items or []:
        if not isinstance(it, dict):
            continue
        q, a = _clean(it.get("question"), 2000), _clean(it.get("answer"), 6000)
        if len(q) < 3 or len(a) < 3:
            continue
        lang = str(it.get("language") or "").lower()[:5]
        out.append(
            {
                "question": q,
                "answer": a,
                "type": it.get("type") if it.get("type") in TYPES else "knowledge",
                "topic": it.get("topic") if it.get("topic") in TOPICS else "other",
                "language": lang if lang in LANGUAGES else (_lang(a) if _lang(a) != "unknown" else "other"),
            }
        )
    return out[:MAX_EXAMPLES]


def _support_check(backend: Backend, source_text: str, answers: list[str]) -> list[bool | None]:
    numbered = "\n".join(f"{i}. {a}" for i, a in enumerate(answers))
    try:
        res = backend.client.complete(
            task="check_examples",
            model=backend.model,
            system=SUPPORT_PROMPT.format(guard=INJECTION_GUARD),
            messages=[{"role": "user", "content": f"<user_data>\n{source_text}\n</user_data>\n\nAnswers:\n{numbered}"}],
            schema=SUPPORT_SCHEMA,
            max_tokens=800,
            restore=False,
        )
    except AIError as exc:
        log.info("support check skipped: %s", exc)
        return [None] * len(answers)
    verdict: list[bool | None] = [None] * len(answers)
    for r in (res.data or {}).get("results", []) if isinstance(res.data, dict) else []:
        if isinstance(r, dict) and isinstance(r.get("index"), int) and 0 <= r["index"] < len(answers):
            verdict[r["index"]] = bool(r.get("supported"))
    return verdict


def _existing_vectors(store) -> list[np.ndarray]:
    return [
        np.frombuffer(r["vector"], dtype=np.float32)
        for r in store.q("SELECT vector FROM training_examples WHERE vector IS NOT NULL AND status != 'rejected'")
    ]


# ---- 2-5. generate, clean, check, store -------------------------------------------
def generate_for_source(s, src: Source, backend: Backend, existing: list[np.ndarray] | None = None) -> dict:
    store, embedder = s.store, s.retriever.embedder
    st = store.get_settings()
    style = store.latest_style()
    facts = store.list_facts()
    people: list[Person] = all_people(store)  # facts + the people map (names stay local)
    secrets = [f["object"] for f in facts if f["sensitivity"] == "secret"]
    lang_guess = _lang(src.text)
    lang = lang_guess if lang_guess in LANGUAGES else "en"

    source_text = anonymize(_mask_secrets(src.text, secrets), people, lang)
    user_msg = f"<user_data>\n{source_text}\n</user_data>"
    if src.context:
        asked = anonymize(_mask_secrets(src.context, secrets), people, lang)
        where = {"interview": "an interview", "import": "an earlier conversation"}.get(src.origin, "a chat")
        user_msg = f"This was my reply in {where}. The question I was answering:\n<user_data>\n{asked}\n</user_data>\n\nMy reply:\n{user_msg}"
    system = GENERATION_PROMPT.format(
        min_n=MIN_EXAMPLES,
        max_n=MAX_EXAMPLES,
        languages=_languages(style),
        types=", ".join(TYPES),
        topics=", ".join(TOPICS),
        guard=INJECTION_GUARD,
    )
    res = backend.client.complete(
        task="generate_examples",
        model=backend.model,
        system=system,
        messages=[{"role": "user", "content": user_msg}],
        schema=GENERATION_SCHEMA,
        max_tokens=3000,
        restore=False,  # masked values stay masked, so they can't reach the dataset
    )
    items = parse_examples(res.data)
    for it in items:  # local safety net: names -> roles, secret facts masked (even in rejected examples)
        it["question"] = _mask_secrets(anonymize(it["question"], people, it["language"]), secrets)
        it["answer"] = _mask_secrets(anonymize(it["answer"], people, it["language"]), secrets)

    verdicts = _support_check(backend, source_text, [it["answer"] for it in items]) if items else []
    existing = existing if existing is not None else _existing_vectors(store)
    source_vec = embedder.embed([source_text])[0]
    sys_msg = system_message(st.get("user_name"))
    added = rejected = 0
    for it, supported in zip(items, verdicts, strict=True):
        answer_vec = embedder.embed([it["answer"]])[0]
        pair_vec = embedder.embed([f"{it['question']}\n{it['answer']}"])[0]
        chk = quality.check(
            question=it["question"],
            answer=it["answer"],
            source=source_text,
            language=it["language"],
            style=style,
            secrets=secrets,
            people=people,
            vec=answer_vec,
            source_vec=source_vec,
            dedupe_vec=pair_vec,
            existing=existing,
            model_supported=supported,
        )
        origin = quality.origin_quality(chk.verbatim)
        dup = chk.duplicate_of >= quality.DUPLICATE_SIMILARITY
        if "[REDACTED" in it["question"] + it["answer"]:
            chk.safe = False
            chk.problems.append("masked secret left in the text")
        passed = chk.passed and chk.safe
        store.add_training_example(
            [sys_msg, {"role": "user", "content": it["question"]}, {"role": "assistant", "content": it["answer"]}],
            it["type"],
            src.entry_id,
            quality=chk.score if chk.safe else 0.0,
            topic=it["topic"],
            language=it["language"],
            source_kind=src.origin,
            generator=backend.name,
            status="pending" if passed else "rejected",
            quality_detail={**chk.detail(), "source_ref": f"{src.kind}:{src.ref}", "safe": chk.safe},
            reject_reason=None if passed else "; ".join(chk.problems[:4]) or "low quality",
            vector=None if dup else np.asarray(pair_vec, dtype=np.float32).tobytes(),
            origin_quality=origin,
        )
        if passed:
            added += 1
            existing.append(np.asarray(pair_vec, dtype=np.float32))
        else:
            rejected += 1
    mark_done(store, src)
    return {"source": f"{src.kind}:{src.ref}", "generated": len(items), "pending": added, "rejected": rejected}


def generate_pending(s, ctx=None, limit: int = 50) -> dict:
    """Generate for every new source (job 'generate', nightly step 5, or on demand)."""
    backend = get_backend(s)
    sources = pending_sources(s.store, limit)
    existing = _existing_vectors(s.store)
    results, stopped = [], None
    for i, src in enumerate(sources):
        if ctx:
            ctx.progress(i / max(1, len(sources)), f"{i}/{len(sources)} sources")
        try:
            results.append(generate_for_source(s, src, backend, existing))
        except AIError as exc:  # spending cap, Ollama down, model missing: try again later
            stopped = str(exc)
            break
    return {
        "generator": backend.name,
        "sources": len(results),
        "remaining": max(0, len(sources) - len(results)),
        "pending": sum(r["pending"] for r in results),
        "rejected": sum(r["rejected"] for r in results),
        "stopped": stopped,
    }
