"""Twin Test (Phase 2 spec section 6): "how much is it me?"

A test run takes up to 10 held-out eval examples (never used for training) and asks the
twin to answer each question as me, without seeing my real answer:
- Automatic score per item: meaning (embedding similarity to my answer), style (Style
  Card match) and fact accuracy (no names/numbers that neither my answer nor my confirmed
  memories contain).
- Blind test: question + my answer and the twin's, in random order; I pick mine. The share
  of times I'm fooled is the blind score (target 40%+; 50% = can't tell them apart).
Twin Score (0-100) = 50% automatic + 50% blind (fooled 50% counts as full marks); before
the blind part is done, the automatic part alone. It replaces the Phase 1 maturity score.
"""

from __future__ import annotations

import json
import re
import secrets
from datetime import UTC, datetime, timedelta

import numpy as np

from app.ai.client import AIError
from app.ai.prompts import INJECTION_GUARD, style_summary
from app.daily.style import _lang
from app.dataset.quality import _specifics, voice_match
from app.eval.split import ensure_share

RUN_SIZE = 10
MIN_ITEMS = 3
WEEK = timedelta(days=7)
FOOLED_TARGET = 0.5  # fooled half the time = indistinguishable

TWIN_PROMPT = """You are {name}. Someone asks you the question below. Answer it as yourself: first person, your own opinions, habits and way of talking, in the language of the question.
- Use the style card and memories (inside tags) to sound like yourself and stay true to your life.
- Answer like a real chat reply: usually 1-3 sentences.
- Don't invent specific names, numbers or dates you don't know; answer as you plausibly would.
- Never mention being an AI, a twin or a test.

{guard}

Return JSON only, matching the schema."""
TWIN_SCHEMA = {
    "type": "object",
    "properties": {"answer": {"type": "string"}},
    "required": ["answer"],
    "additionalProperties": False,
}


class TwinTestError(Exception):
    pass


# ---- helpers --------------------------------------------------------------------------
def _qa(messages: list[dict]) -> tuple[str, str]:
    q = next((m["content"] for m in messages if m["role"] == "user"), "")
    a = next((m["content"] for m in messages if m["role"] == "assistant"), "")
    return q, a


def _backend(s):
    """The twin's voice: the example generator's model (local by default), else Claude chat."""
    from app.dataset.generator import Backend, GeneratorOff, get_backend

    try:
        return get_backend(s)
    except GeneratorOff:
        return Backend(s.ai, s.config.chat_model, "claude-chat")


def _memories_for(s, question: str, source_entry_id: int | None) -> list[dict]:
    """Memories for the question, minus anything from the entry the real answer came from
    (otherwise the twin could copy my answer)."""
    out = []
    for m in s.retriever.context_for_chat(question, 1200):
        if source_entry_id is not None and (m.source_entry_id == source_entry_id or m.id == f"entry:{source_entry_id}"):
            continue
        out.append(m.as_dict())
    return out


def twin_answer(s, question: str, source_entry_id: int | None) -> tuple[str, str]:
    backend = _backend(s)
    settings = s.store.get_settings()
    name = (settings.get("user_name") or "").strip() or "me"
    mems = _memories_for(s, question, source_entry_id)
    mem_lines = "\n".join(f"- ({m.get('date') or 'undated'}) {m['text']}" for m in mems) or "(none)"
    system = TWIN_PROMPT.format(name=name, guard=INJECTION_GUARD)
    system += f"\n\n<style_card>\n{style_summary(s.store.latest_style())}\n</style_card>"
    system += f"\n\n<memories>\n{mem_lines}\n</memories>"
    res = backend.client.complete(
        task="twin_test",
        model=backend.model,
        system=system,
        messages=[{"role": "user", "content": f"<user_data>\n{question}\n</user_data>"}],
        schema=TWIN_SCHEMA,
        max_tokens=400,
    )
    data = res.data if isinstance(res.data, dict) else {}
    answer = re.sub(r"\s+", " ", str(data.get("answer") or res.text or "")).strip()[:1500]
    if not answer:
        raise AIError("The model gave an empty answer.")
    return answer, f"{backend.name}:{backend.model}"


def me_now_answer(s, question: str, source_entry_id: int | None) -> tuple[str, str]:
    """Me Now's answer (Phase 3): the same prompt the Me Now mode uses, so the blind test
    tells how much a Me Now draft sounds like me."""
    from app.ai.prompts import mode_prompt

    settings = s.store.get_settings()
    name = (settings.get("user_name") or "").strip()
    mems = _memories_for(s, question, source_entry_id)
    mem_lines = "\n".join(f"- ({m.get('date') or 'undated'}) {m['text']}" for m in mems) or "(none)"
    system = mode_prompt("me_now", settings["avatar"].get("name", "Doppel"), name)
    system += f"\n\n<style_card>\n{style_summary(s.store.latest_style())}\n</style_card>"
    system += f"\n\n<memories>\n{mem_lines}\n</memories>"
    system += '\n\nFor this request return {"answer": "..."} only: the answer itself, 1-3 sentences.'
    res = s.ai.complete(
        task="twin_test",
        model=s.config.chat_model,
        system=system,
        messages=[{"role": "user", "content": f"<user_data>\n{question}\n</user_data>"}],
        schema=TWIN_SCHEMA,
        max_tokens=400,
    )
    data = res.data if isinstance(res.data, dict) else {}
    answer = re.sub(r"\s+", " ", str(data.get("answer") or res.text or "")).strip()[:1500]
    if not answer:
        raise AIError("The model gave an empty answer.")
    return answer, f"me_now:{s.config.chat_model}"


def auto_scores(s, mine: str, twin: str) -> dict:
    vecs = s.retriever.embedder.embed([mine, twin])
    a, b = np.asarray(vecs[0], dtype=np.float32), np.asarray(vecs[1], dtype=np.float32)
    denom = float(np.linalg.norm(a) * np.linalg.norm(b)) or 1.0
    meaning = max(0.0, min(1.0, float(a @ b) / denom))
    lang = _lang(twin)
    style, _ = voice_match(twin, s.store.latest_style(), lang if lang != "unknown" else "other")
    known = (
        mine.lower()
        + "\n"
        + "\n".join(
            f"{f['subject']} {f['relation']} {f['object']}".lower()
            for f in s.store.q("SELECT subject, relation, object FROM facts WHERE status='confirmed'")
        )
    )
    specifics = _specifics(twin, "de" if lang == "de" else "en")
    invented = [x for x in specifics if x.lower() not in known]
    facts = 1.0 - len(invented) / len(specifics) if specifics else 1.0
    total = 0.5 * meaning + 0.25 * style + 0.25 * facts
    return {"meaning": round(meaning, 3), "style": round(style, 3), "facts": round(facts, 3), "auto": round(total, 3)}


def twin_score(auto: float | None, fooled_rate: float | None) -> int | None:
    if auto is None:
        return None
    if fooled_rate is None:
        return round(100 * auto)
    blind = min(1.0, fooled_rate / FOOLED_TARGET)
    return round(100 * (0.5 * auto + 0.5 * blind))


# ---- runs -----------------------------------------------------------------------------
def start_run(s, n: int = RUN_SIZE, source: str = "twin") -> dict:
    from app.db.store import now_iso

    store = s.store
    if store.one("SELECT id FROM twin_test_runs WHERE status IN ('preparing','ready')"):
        raise TwinTestError("A Twin Test is already open. Finish or cancel it first.")
    ensure_share(store)
    # The least-tested eval examples first, then random.
    rows = store.q(
        "SELECT t.id, t.messages_json, t.source_entry_id, (SELECT COUNT(*) FROM twin_test_items i "
        "WHERE i.example_id = t.id) AS used FROM training_examples t WHERE t.split='eval' AND t.status='approved' "
        "ORDER BY used, RANDOM() LIMIT ?",
        (n,),
    )
    if len(rows) < MIN_ITEMS:
        raise TwinTestError(
            f"The Twin Test needs at least {MIN_ITEMS} held-out examples. Approve about {MIN_ITEMS * 10} examples first "
            "(1 in 10 is kept aside for the test)."
        )
    rid = store.x(
        "INSERT INTO twin_test_runs (created_at, status, n_items, source) VALUES (?,?,?,?)",
        (now_iso(), "preparing", len(rows), "me_now" if source == "me_now" else "twin"),
    )
    rng = secrets.SystemRandom()
    for r in rows:
        q, _a = _qa(json.loads(r["messages_json"]))
        store.x(
            "INSERT INTO twin_test_items (run_id, example_id, question, real_index) VALUES (?,?,?,?)",
            (rid, r["id"], q, rng.randint(0, 1)),
        )
    job_id = s.jobs.enqueue("twin_test", {"run_id": rid})
    store.x("UPDATE twin_test_runs SET job_id=? WHERE id=?", (job_id, rid))
    return get_run(store, rid) or {}


def run_job(s, payload: dict, ctx) -> dict:
    """Job 'twin_test': write the twin's answers and score them automatically."""
    from app.db.store import now_iso
    from app.workers.queue import JobCancelled

    store = s.store
    rid = int(payload["run_id"])
    run = store.one("SELECT * FROM twin_test_runs WHERE id=?", (rid,))
    if not run or run["status"] != "preparing":
        return {"skipped": True}
    items = store.q("SELECT * FROM twin_test_items WHERE run_id=? ORDER BY id", (rid,))
    model = None
    try:
        for i, it in enumerate(items):
            ctx.check_cancelled()
            ctx.progress(i / len(items), f"{i}/{len(items)} answers")
            if it["twin_answer"]:
                continue
            ex = store.one(
                "SELECT messages_json, source_entry_id FROM training_examples WHERE id=?", (it["example_id"],)
            )
            if not ex:
                continue
            _q, mine = _qa(json.loads(ex["messages_json"]))
            answerer = me_now_answer if run["source"] == "me_now" else twin_answer
            answer, model = answerer(s, it["question"], ex["source_entry_id"])
            sc = auto_scores(s, mine, answer)
            store.x(
                "UPDATE twin_test_items SET twin_answer=?, meaning=?, style=?, facts=?, auto=? WHERE id=?",
                (answer, sc["meaning"], sc["style"], sc["facts"], sc["auto"], it["id"]),
            )
    except JobCancelled:
        store.x("UPDATE twin_test_runs SET status='cancelled', finished_at=? WHERE id=?", (now_iso(), rid))
        raise
    except AIError as exc:
        store.x(
            "UPDATE twin_test_runs SET status='failed', error=?, finished_at=? WHERE id=?",
            (str(exc)[:300], now_iso(), rid),
        )
        return {"failed": str(exc)}
    _recompute(store, rid, status="ready", model=model)
    return {"run_id": rid, "items": len(items)}


def _recompute(store, rid: int, status: str | None = None, model: str | None = None) -> None:
    agg = (
        store.one(
            "SELECT AVG(meaning) m, AVG(style) st, AVG(facts) f, AVG(auto) a, "
            "SUM(choice IS NOT NULL) answered, SUM(fooled) fooled FROM twin_test_items WHERE run_id=? AND twin_answer IS NOT NULL",
            (rid,),
        )
        or {}
    )
    answered = int(agg.get("answered") or 0)
    rate = (int(agg.get("fooled") or 0) / answered) if answered else None
    auto = agg.get("a")
    sets = {
        "auto_meaning": agg.get("m"), "auto_style": agg.get("st"), "auto_facts": agg.get("f"), "auto_score": auto,
        "answered": answered, "fooled": int(agg.get("fooled") or 0), "fooled_rate": rate,
        "twin_score": twin_score(auto, rate),
    }  # fmt: skip
    if status:
        sets["status"] = status
    if model:
        sets["model"] = model
    store.x(
        f"UPDATE twin_test_runs SET {', '.join(f'{k}=?' for k in sets)} WHERE id=?",
        (*sets.values(), rid),
    )


def next_item(store, rid: int) -> dict | None:
    """The next blind pair. Which answer is mine is not revealed until I pick."""
    it = store.one(
        "SELECT i.*, t.messages_json FROM twin_test_items i JOIN training_examples t ON t.id = i.example_id "
        "WHERE i.run_id=? AND i.choice IS NULL AND i.twin_answer IS NOT NULL ORDER BY i.id LIMIT 1",
        (rid,),
    )
    if not it:
        return None
    _q, mine = _qa(json.loads(it["messages_json"]))
    answers = [mine, it["twin_answer"]] if it["real_index"] == 0 else [it["twin_answer"], mine]
    left = store.one(
        "SELECT COUNT(*) c FROM twin_test_items WHERE run_id=? AND choice IS NULL AND twin_answer IS NOT NULL", (rid,)
    )
    return {"item_id": it["id"], "question": it["question"], "answers": answers, "left": left["c"] if left else 0}


def pick(store, rid: int, item_id: int, choice: int) -> dict:
    from app.db.store import now_iso

    run = store.one("SELECT status FROM twin_test_runs WHERE id=?", (rid,))
    if not run:
        raise LookupError(rid)
    if run["status"] != "ready":
        raise TwinTestError("This test isn't open.")
    it = store.one("SELECT * FROM twin_test_items WHERE id=? AND run_id=?", (item_id, rid))
    if not it:
        raise LookupError(item_id)
    if it["choice"] is not None:
        raise TwinTestError("Already answered.")
    fooled = int(choice != it["real_index"])
    store.x(
        "UPDATE twin_test_items SET choice=?, fooled=?, answered_at=? WHERE id=?", (choice, fooled, now_iso(), item_id)
    )
    done = next_item(store, rid) is None
    _recompute(store, rid, status="done" if done else None)
    if done:
        store.x("UPDATE twin_test_runs SET finished_at=? WHERE id=?", (now_iso(), rid))
    return {"fooled": bool(fooled), "real_index": it["real_index"], "done": done, "run": get_run(store, rid)}


def finish(store, rid: int) -> dict:
    """Stop the blind part early; the run counts with what was answered."""
    from app.db.store import now_iso

    run = store.one("SELECT status FROM twin_test_runs WHERE id=?", (rid,))
    if not run:
        raise LookupError(rid)
    if run["status"] == "ready":
        _recompute(store, rid, status="done")
        store.x("UPDATE twin_test_runs SET finished_at=? WHERE id=?", (now_iso(), rid))
    return get_run(store, rid) or {}


def cancel(s, rid: int) -> dict:
    from app.db.store import now_iso

    run = s.store.one("SELECT * FROM twin_test_runs WHERE id=?", (rid,))
    if not run:
        raise LookupError(rid)
    if run["status"] == "preparing" and run["job_id"]:
        s.jobs.cancel(run["job_id"])
    if run["status"] in ("preparing", "ready"):
        s.store.x("UPDATE twin_test_runs SET status='cancelled', finished_at=? WHERE id=?", (now_iso(), rid))
    return get_run(s.store, rid) or {}


def get_run(store, rid: int) -> dict | None:
    r = store.one("SELECT * FROM twin_test_runs WHERE id=?", (rid,))
    if not r:
        return None
    r = dict(r)
    job = store.one("SELECT progress FROM jobs WHERE id=?", (r["job_id"],)) if r.get("job_id") else None
    r["progress"] = job["progress"] if job and r["status"] == "preparing" else 1.0
    return r


def history(store, limit: int = 52) -> list[dict]:
    rows = store.q(
        "SELECT id, created_at, finished_at, twin_score, auto_score, fooled_rate, answered, n_items FROM twin_test_runs "
        "WHERE status='done' AND twin_score IS NOT NULL AND source='twin' ORDER BY id DESC LIMIT ?",
        (limit,),
    )
    return list(reversed(rows))


def summary(store) -> dict:
    """For the Growth screen, the avatar ring and the daily report."""
    last = store.one(
        "SELECT twin_score, finished_at, fooled_rate FROM twin_test_runs WHERE status='done' AND twin_score IS NOT NULL "
        "AND source='twin' ORDER BY id DESC LIMIT 1"
    )
    # The Twin Score stays the main number; Me Now runs get their own "sounds like me" score.
    me_now = store.one(
        "SELECT twin_score, finished_at FROM twin_test_runs WHERE status='done' AND twin_score IS NOT NULL "
        "AND source='me_now' ORDER BY id DESC LIMIT 1"
    )
    open_run = store.one(
        "SELECT id, status FROM twin_test_runs WHERE status IN ('preparing','ready') ORDER BY id DESC LIMIT 1"
    )
    due = True
    if last and last["finished_at"]:
        due = datetime.now(UTC) - datetime.fromisoformat(last["finished_at"]) >= WEEK
    from app.eval.split import counts

    approved, evals = counts(store)
    return {
        "score": last["twin_score"] if last else None,
        "fooled_rate": last["fooled_rate"] if last else None,
        "last_test": last["finished_at"][:10] if last and last["finished_at"] else None,
        "due": due,
        "open_run": open_run,
        "me_now_score": me_now["twin_score"] if me_now else None,
        "eval_examples": evals,
        "approved_examples": approved,
        "can_start": evals >= MIN_ITEMS or approved >= MIN_ITEMS * 10,
    }
