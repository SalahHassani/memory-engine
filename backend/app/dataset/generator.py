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

import json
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
from app.db.store import now_iso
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
def _prepare(s, src: Source) -> dict:
    """Everything needed to ask for examples (masked, anonymized) and to check them after."""
    store = s.store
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
    return {
        "system": system,
        "user_msg": user_msg,
        "source_text": source_text,
        "secrets": secrets,
        "people": people,
        "style": style,
    }


def generate_for_source(s, src: Source, backend: Backend, existing: list[np.ndarray] | None = None) -> dict:
    prep = _prepare(s, src)
    res = backend.client.complete(
        task="generate_examples",
        model=backend.model,
        system=prep["system"],
        messages=[{"role": "user", "content": prep["user_msg"]}],
        schema=GENERATION_SCHEMA,
        max_tokens=3000,
        restore=False,  # masked values stay masked, so they can't reach the dataset
    )
    items = _safety_net(parse_examples(res.data), prep)
    verdicts = _support_check(backend, prep["source_text"], [it["answer"] for it in items]) if items else []
    return _finish(s, src, backend.name, prep, items, verdicts, existing)


def _safety_net(items: list[dict], prep: dict) -> list[dict]:
    """Local safety net: names -> roles, secret facts masked (even in rejected examples)."""
    for it in items:
        it["question"] = _mask_secrets(anonymize(it["question"], prep["people"], it["language"]), prep["secrets"])
        it["answer"] = _mask_secrets(anonymize(it["answer"], prep["people"], it["language"]), prep["secrets"])
    return items


def _finish(
    s, src: Source, generator: str, prep: dict, items: list[dict], verdicts: list, existing: list[np.ndarray] | None
) -> dict:
    store, embedder = s.store, s.retriever.embedder
    st = store.get_settings()
    style, secrets, people, source_text = prep["style"], prep["secrets"], prep["people"], prep["source_text"]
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
            generator=generator,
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


# ---- Phase 6 step 7: the same work as one Message Batch (half price, within 24 h) -------
BATCH_TASK = "generate_examples"


def _custom_id(src: Source) -> str:
    return f"gen-{src.kind}-{src.ref}"


def _waiting(store) -> set[str]:
    return {r["custom_id"] for r in store.q("SELECT custom_id FROM ai_batch_items WHERE status='waiting'")}


def submit_batch(s, backend: Backend, sources: list[Source]) -> dict:
    """One batch for all new sources. Their prompts are built and redacted exactly as for a
    normal call; the placeholder mapping waits in the encrypted database for the result."""
    waiting = _waiting(s.store)
    todo = [src for src in sources if _custom_id(src) not in waiting]
    if not todo:
        return {"generator": backend.name, "batched": 0, "waiting": len(waiting)}
    requests, rows = [], []
    for src in todo:
        prep = _prepare(s, src)
        req, log_id, mapping = backend.client.batch_request(
            task=BATCH_TASK,
            model=backend.model,
            system=prep["system"],
            messages=[{"role": "user", "content": prep["user_msg"]}],
            custom_id=_custom_id(src),
            schema=GENERATION_SCHEMA,
            max_tokens=3000,
        )
        requests.append(req)
        rows.append((_custom_id(src), log_id, mapping, {"kind": src.kind, "ref": src.ref}))
    try:
        remote = backend.client.submit_batch(requests)
    except AIError:
        for _, log_id, _, _ in rows:
            s.store.update_ai_request(log_id, status="error", response_text="batch not submitted", cost_eur=0)
        raise
    bid = s.store.x(
        "INSERT INTO ai_batches (remote_id, task, created_at) VALUES (?,?,?)", (remote, BATCH_TASK, now_iso())
    )
    for cid, log_id, mapping, context in rows:
        s.store.x(
            "INSERT INTO ai_batch_items (batch_id, custom_id, log_id, model, mapping, context) VALUES (?,?,?,?,?,?)",
            (bid, cid, log_id, backend.model, json.dumps(mapping), json.dumps(context)),
        )
    s.store.audit("ai.batch_submit", f"batch:{bid}", {"requests": len(rows)})
    return {"generator": backend.name, "batched": len(rows), "waiting": len(waiting) + len(rows)}


def collect_batches(s) -> dict:
    """Check open batches; for each finished one, run every result through the usual checks.
    A failed request leaves its source pending, so the next run tries it again."""
    done = failed = still_open = 0
    existing = None
    for b in s.store.q("SELECT * FROM ai_batches WHERE status='submitted' ORDER BY id"):
        if not s.ai.batch_ended(b["remote_id"]):
            still_open += 1
            continue
        items = {r["custom_id"]: r for r in s.store.q("SELECT * FROM ai_batch_items WHERE batch_id=?", (b["id"],))}
        sources = {_custom_id(src): src for src in pending_sources(s.store, 10_000)}
        for result in s.ai.batch_results(b["remote_id"]):
            row = items.get(result.custom_id)  # results come in any order: match by custom_id
            if not row or row["status"] != "waiting":
                continue
            res = s.ai.settle_batch_item(
                row["log_id"], result.result, json.loads(row["mapping"]), row["model"], GENERATION_SCHEMA, restore=False
            )
            src = sources.get(row["custom_id"])
            if res is None or src is None:
                s.store.x("UPDATE ai_batch_items SET status='failed' WHERE id=?", (row["id"],))
                failed += 1
                continue
            prep = _prepare(s, src)
            parsed = _safety_net(parse_examples(res.data), prep)
            existing = existing if existing is not None else _existing_vectors(s.store)
            # No second (support-check) call here: that would cost full price again. The local
            # quality checks still run on every example.
            _finish(s, src, "claude", prep, parsed, [None] * len(parsed), existing)
            s.store.x("UPDATE ai_batch_items SET status='done' WHERE id=?", (row["id"],))
            done += 1
        s.store.x(
            "UPDATE ai_batch_items SET status='failed' WHERE batch_id=? AND status='waiting'", (b["id"],)
        )  # a request with no result (expired)
        s.store.x("UPDATE ai_batches SET status='ended', ended_at=? WHERE id=?", (now_iso(), b["id"]))
    return {"done": done, "failed": failed, "open_batches": still_open}


def open_batches(store) -> int:
    r = store.one("SELECT COUNT(*) c FROM ai_batches WHERE status='submitted'")
    return int(r["c"]) if r else 0


def generate_pending(s, ctx=None, limit: int = 50) -> dict:
    """Generate for every new source (job 'generate', nightly step 5, or on demand)."""
    backend = get_backend(s)
    sources = pending_sources(s.store, limit)
    if backend.name == "claude" and s.store.get_settings().get("use_batch_api", True):
        return submit_batch(s, backend, sources)
    waiting = _waiting(s.store)
    sources = [src for src in sources if _custom_id(src) not in waiting]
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
