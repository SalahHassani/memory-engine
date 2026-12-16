"""Two Futures and the decision journal (Phase 3 spec sections 2 and 4).

- Two Futures: one future self per option (2-3 options), each 5 years after choosing it,
  plus a summary of values, risks and what to find out first. It NEVER recommends an
  option: the schema has no such field and any "you should choose"-style sentence the
  model writes anyway is removed before the user sees it.
- Saving a decision schedules check-backs (default 30 days and 6 months, configurable).
- Answers are stored next to the original expectation; patterns appear after 5 answers.
- Decisions and answers become `decision` training examples (pending review, as usual).
"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

from app.ai.prompts import TWO_FUTURES_SCHEMA, build_two_futures_system
from app.db.store import now_iso

MIN_FOR_PATTERNS = 5
GUT = {"en": "What does your gut say?", "de": "Was sagt dein Bauchgefühl?"}

# Any sentence that picks or ranks an option is dropped (en + de).
_PICK = re.compile(
    r"\b(you should (choose|pick|go with|take)|i('d| would)? recommend|my recommendation|"
    r"the (better|best|right) (option|choice)|go with option|choose option|"
    r"du solltest .*(wählen|nehmen|entscheiden)|ich empfehle|meine empfehlung|"
    r"die (bessere|beste|richtige) (option|wahl|entscheidung))\b",
    re.IGNORECASE,
)


class DecisionError(ValueError):
    pass


def _clean(text) -> str:
    text = str(text or "").strip()
    sentences = re.split(r"(?<=[.!?])\s+", text)
    return " ".join(s for s in sentences if not _PICK.search(s)).strip()[:2000]


def _options(options: list[str]) -> list[str]:
    opts = [o.strip()[:300] for o in options if o and o.strip()]
    if not 2 <= len(opts) <= 3:
        raise DecisionError("Give 2 or 3 options.")
    return opts


def two_futures(store, retriever, ai, config, question: str, options: list[str]) -> dict:
    from app.ai.chat import wrap_user
    from app.goals.service import active_goals

    question = question.strip()[:2000]
    if not question:
        raise DecisionError("Describe the decision first.")
    opts = _options(options)
    settings = store.get_settings()
    lang = settings.get("language", "en")
    # Only confirmed, non-secret facts and the user's own words (retriever never returns secret).
    memories = [
        m for m in retriever.context_for_chat(question, config.context_token_budget) if m.kind != "fact" or m.confirmed
    ]
    system = build_two_futures_system(
        settings.get("user_name", ""), lang, active_goals(store), [m.as_dict() for m in memories]
    )
    user = (
        wrap_user(question) + "\n<options>\n" + "\n".join(f"{i + 1}. {o}" for i, o in enumerate(opts)) + "\n</options>"
    )
    res = ai.complete(
        task="two_futures",
        model=config.chat_model,
        max_tokens=4000,
        effort="low",
        system=system,
        messages=[{"role": "user", "content": user}],
        schema=TWO_FUTURES_SCHEMA,
    )
    data = res.data if isinstance(res.data, dict) else {}
    raw = [f for f in data.get("futures") or [] if isinstance(f, dict)]
    futures = []
    for i, opt in enumerate(opts):  # one card per option, in the user's order
        f = raw[i] if i < len(raw) else {}
        futures.append({"option": opt, **{k: _clean(f.get(k)) for k in ("went_well", "was_hard", "advice")}})
    summary = {
        k: [c for c in (_clean(x) for x in (data.get(k) or [])[:6]) if c] for k in ("values", "risks", "find_out_first")
    }
    return {
        "question": question,
        "options": opts,
        "futures": futures,
        "summary": summary,
        "gut_question": GUT.get(lang, GUT["en"]),
        "request_log_id": res.log_id,
    }


def _example(store, user: str, assistant: str) -> int:
    from app.dataset.schema import system_message

    settings = store.get_settings()
    lang = settings.get("language", "en")
    return store.add_training_example(
        [
            system_message(settings.get("user_name")),
            {"role": "user", "content": user},
            {"role": "assistant", "content": assistant},
        ],
        "decision",
        quality=0.8,
        actor="user",
        topic="decisions",
        language=lang if lang in ("de", "en") else "en",
        source_kind="chat",
        generator="local",  # the user's own words
    )


def save_decision(store, body: dict) -> dict:
    question = str(body.get("question") or "").strip()[:2000]
    if not question:
        raise DecisionError("Describe the decision first.")
    opts = _options(body.get("options") or [])
    chosen = str(body.get("chosen") or "").strip()[:300]
    if chosen and chosen not in opts:
        raise DecisionError("Pick one of the options.")
    conf = body.get("confidence")
    if conf is not None and not 0 <= int(conf) <= 100:
        raise DecisionError("Confidence is 0 to 100.")
    now = datetime.now(UTC)
    days = store.get_settings().get("decision_followup_days") or [30, 182]
    dues = [(now + timedelta(days=int(d))).isoformat(timespec="seconds") for d in sorted(set(days))]
    fields = {k: str(body.get(k) or "").strip()[:2000] for k in ("reason", "feeling", "expectation")}
    futures = body.get("futures")
    with store.lock:
        did = store.x(
            "INSERT INTO decisions (question, options_json, chosen, reason, feeling, expectation, confidence, "
            "futures_json, created_at, follow_up_dates_json) VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                question,
                json.dumps(opts, ensure_ascii=False),
                chosen,
                fields["reason"],
                fields["feeling"],
                fields["expectation"],
                None if conf is None else int(conf),
                json.dumps(futures, ensure_ascii=False) if futures else None,
                now_iso(),
                json.dumps(dues),
            ),
        )
        for d in dues:
            store.x("INSERT INTO decision_followups (decision_id, due_at) VALUES (?,?)", (did, d))
        if body.get("conversation_id"):
            store.x("UPDATE conversations SET decision_id=? WHERE id=?", (did, int(body["conversation_id"])))
    if chosen:
        parts = [f"I chose: {chosen}."]
        if fields["reason"]:
            parts.append(f"Why: {fields['reason']}")
        if fields["expectation"]:
            parts.append(f"I expect: {fields['expectation']}")
        _example(store, f"{question} Options: {' / '.join(opts)}. What did you decide and why?", " ".join(parts))
    store.audit("decision.save", f"decision:{did}")
    return get_decision(store, did) or {}


def _row(d: dict) -> dict:
    d = dict(d)
    d["options"] = json.loads(d.pop("options_json") or "[]")
    d["follow_up_dates"] = json.loads(d.pop("follow_up_dates_json") or "[]")
    d["futures"] = json.loads(d.pop("futures_json") or "null")
    return d


def get_decision(store, did: int) -> dict | None:
    d = store.one("SELECT * FROM decisions WHERE id=?", (did,))
    if not d:
        return None
    out = _row(d)
    out["followups"] = store.q("SELECT * FROM decision_followups WHERE decision_id=? ORDER BY due_at", (did,))
    return out


def list_decisions(store) -> list[dict]:
    out = []
    for d in store.q("SELECT * FROM decisions ORDER BY created_at DESC, id DESC"):
        r = _row(d)
        r["followups"] = store.q("SELECT * FROM decision_followups WHERE decision_id=? ORDER BY due_at", (d["id"],))
        out.append(r)
    return out


def delete_decision(store, did: int) -> bool:
    with store.lock:
        store.x("DELETE FROM decision_followups WHERE decision_id=?", (did,))
        ok = store.one("SELECT id FROM decisions WHERE id=?", (did,)) is not None
        store.x("DELETE FROM decisions WHERE id=?", (did,))
    if ok:
        store.audit("decision.delete", f"decision:{did}")
    return ok


def due_followups(store, now: datetime | None = None) -> list[dict]:
    at = (now or datetime.now(UTC)).isoformat(timespec="seconds")
    return store.q(
        "SELECT f.id, f.decision_id, f.due_at, d.question, d.chosen, d.expectation, d.confidence, d.created_at "
        "FROM decision_followups f JOIN decisions d ON d.id = f.decision_id "
        "WHERE f.answered_at IS NULL AND f.due_at <= ? ORDER BY f.due_at",
        (at,),
    )


def answer_followup(store, fid: int, outcome: str, matched: float) -> dict:
    f = store.one("SELECT * FROM decision_followups WHERE id=?", (fid,))
    if not f:
        raise LookupError("no such follow-up")
    if f["answered_at"]:
        raise DecisionError("Already answered.")
    outcome = outcome.strip()[:4000]
    if not outcome:
        raise DecisionError("Say how it turned out.")
    matched = max(0.0, min(1.0, float(matched)))
    store.x(
        "UPDATE decision_followups SET answered_at=?, outcome=?, matched_expectation=? WHERE id=?",
        (now_iso(), outcome, matched, fid),
    )
    d = store.one("SELECT question, chosen FROM decisions WHERE id=?", (f["decision_id"],))
    if d and d["chosen"]:
        _example(store, f"You chose {d['chosen']} ({d['question']}). How did it turn out?", outcome)
    store.audit("decision.followup", f"decision:{f['decision_id']}", {"matched": matched})
    return store.one("SELECT * FROM decision_followups WHERE id=?", (fid,)) or {}


def patterns(store) -> dict:
    """Local, simple pattern: confidence at the time vs. how well it matched later.
    Shown only after MIN_FOR_PATTERNS checked-back decisions (spec section 4)."""
    rows = store.q(
        "SELECT d.id, d.confidence, f.matched_expectation m FROM decision_followups f "
        "JOIN decisions d ON d.id = f.decision_id WHERE f.answered_at IS NOT NULL"
    )
    checked = len({r["id"] for r in rows})
    if checked < MIN_FOR_PATTERNS:
        return {"available": False, "checked": checked, "needed": MIN_FOR_PATTERNS}
    matched = sum(r["m"] for r in rows) / len(rows)
    confs = [r["confidence"] / 100 for r in rows if r["confidence"] is not None]
    conf = sum(confs) / len(confs) if confs else None
    tendency = "balanced"
    if conf is not None and conf - matched > 0.15:
        tendency = "optimistic"  # expected more than it turned out
    elif conf is not None and matched - conf > 0.15:
        tendency = "pessimistic"  # things went better than expected
    return {
        "available": True,
        "checked": checked,
        "needed": MIN_FOR_PATTERNS,
        "avg_confidence": None if conf is None else round(conf * 100),
        "avg_matched": round(matched * 100),
        "tendency": tendency,
    }
