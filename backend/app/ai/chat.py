"""Companion chat: retrieve a few relevant memories, build the humanizer prompt,
ask the model, keep only memory ids we actually provided.

Phase 2 additions (spec section 8):
- Memory correction from chat: "that's wrong, I actually…" makes the model propose a fact
  correction. Nothing changes until the user confirms it in the UI.
- Offline mode: if Claude can't be reached (no internet, no API key, service down), the
  local Ollama model answers instead and the reply is marked lower quality.
"""

from __future__ import annotations

import re

from app.ai import distress
from app.ai.client import AIError, AIUnreachable, NoApiKey
from app.ai.prompts import CHAT_SCHEMA, HEALTHY_USE_NOTE, build_chat_system_parts
from app.memory.retrieval import fact_text

VALID_MOODS = {"neutral", "happy", "curious", "concerned", "proud", "thoughtful", "surprised"}

# The user's own words must signal a correction; the model alone can't trigger one, so
# text inside memories (or a prompt injection) can't propose changes on its own.
CORRECTION_CUE = re.compile(
    r"\b(that'?s (not right|not true|wrong|incorrect)|not (true|right|correct)|wrong|incorrect|actually|"
    r"in fact|no longer|not anymore|any ?more|i never|"
    r"stimmt (doch )?nicht|stimmt so nicht|falsch|eigentlich|nicht mehr|in wahrheit|tatsächlich)\b",
    re.IGNORECASE,
)


def _correction(store, data: dict, message: str, memories: dict) -> dict | None:
    raw = data.get("correction")
    c: dict = raw if isinstance(raw, dict) else {}
    mid, new = str(c.get("memory_id") or ""), str(c.get("new_value") or "").strip()
    if not mid.startswith("fact:") or mid not in memories or not new or not CORRECTION_CUE.search(message):
        return None
    try:
        fact = store.get_fact(int(mid.split(":", 1)[1]))
    except ValueError:
        return None
    if not fact or fact["sensitivity"] == "secret" or fact["object"].strip().lower() == new.lower():
        return None
    new = new[:500]
    return {
        "fact_id": fact["id"],
        "old": fact_text(fact),
        "new": fact_text({**fact, "object": new}),
        "new_object": new,
    }


def sounds_like_you(store) -> int:
    """Me Now confidence, 0-100: Style Card confidence, averaged with the latest Twin Score
    once there is one (spec section 2)."""
    from app.eval.twin_test import summary

    style = store.latest_style() or {}
    conf = max(0.0, min(1.0, float(style.get("confidence") or 0))) * 100
    sm = summary(store)
    twin = sm["me_now_score"] if sm.get("me_now_score") is not None else sm["score"]  # Me Now's own test first
    return round(conf if twin is None else (conf + float(twin)) / 2)


def messages_today(store) -> int:
    from app.db.store import today_local

    r = store.one(
        "SELECT COUNT(*) c FROM messages WHERE role='user' AND date(created_at,'localtime') = ?", (today_local(),)
    )
    return int(r["c"]) if r else 0


def needs_nudge(store, settings: dict) -> bool:
    """Healthy-use guardrail: after many messages today, Future Me suggests living a little."""
    if not settings.get("healthy_use", True):
        return False
    return messages_today(store) + 1 >= int(settings.get("healthy_use_daily_messages", 40))  # +1: this message


def wrap_user(text: str) -> str:
    """Mark the user's words as data for the injection guard in the system prompt."""
    return f"<user_data>\n{text}\n</user_data>"


def chat_turn(
    store,
    retriever,
    ai,
    config,
    message: str,
    conversation_id: int | None = None,
    mode: str = "companion",
    local_ai=None,
    future_years: int | None = None,
) -> dict:
    settings = store.get_settings()
    lang = settings.get("language", "en")
    years = None
    if mode == "future_me":
        years = max(1, min(30, int(future_years or settings.get("future_years", 10))))
    conv = (
        store.one("SELECT id, mode, future_years FROM conversations WHERE id=?", (conversation_id,))
        if conversation_id
        else None
    )
    if not conv or conv["mode"] != mode or conv["future_years"] != years:  # new mode or years: fresh conversation
        conversation_id = store.new_conversation(mode, years)
    memories = [m.as_dict() for m in retriever.context_for_chat(message, config.context_token_budget)]
    from app.files.index import file_memories

    memories += file_memories(store, retriever.embedder, message)  # where files are, never contents
    goals = None
    nudge = False
    if mode == "future_me":
        from app.goals.service import active_goals

        # Built ONLY from confirmed facts, the user's own words and active goals.
        memories = [m for m in memories if m["kind"] != "fact" or m.get("confirmed")]
        goals = active_goals(store)
        nudge = needs_nudge(store, settings)
    stable, per_turn = build_chat_system_parts(
        settings["avatar"].get("name", "Doppel"),
        mode,
        store.latest_style(),
        memories,
        settings.get("user_name", ""),
        years=years or 10,
        goals=goals,
        extra=HEALTHY_USE_NOTE if nudge else "",
    )
    history = store.conversation_messages(conversation_id, limit=12)
    # Every user turn (not only the newest) is wrapped as data (review fix 0.3).
    msgs = [
        {"role": h["role"], "content": wrap_user(h["content"]) if h["role"] == "user" else h["content"]}
        for h in history
    ]
    msgs.append({"role": "user", "content": wrap_user(message)})

    # The stable part is sent as a cached prefix (cheaper repeated chats); same text either way.
    request = {"task": "chat", "system_prefix": stable, "system": per_turn, "messages": msgs, "schema": CHAT_SCHEMA}
    offline = False
    try:
        res = ai.complete(model=config.chat_model, max_tokens=4000, effort="low", **request)
    except (NoApiKey, AIUnreachable) as exc:
        if local_ai is None or not settings.get("offline_fallback", True):
            raise
        model = settings.get("ollama_model", "qwen2.5:7b-instruct")
        try:
            res = local_ai.complete(model=model, max_tokens=800, timeout=120.0, **request)
        except AIError:
            raise exc from None  # the original problem is the one to show
        offline = True
    store.add_message(conversation_id, "user", message, mode)

    data = res.data if isinstance(res.data, dict) else {}
    # Help card if EITHER the local keyword check or the model's flag fires (review fix 0.4).
    help_info = distress.check(message, lang, model_flag=data.get("distress") is True)
    reply = (data.get("reply") or res.text or "").strip() or "…"
    mood = data.get("mood") if data.get("mood") in VALID_MOODS else "neutral"
    if help_info:
        mood = "concerned"
    by_id = {m["id"]: m for m in memories}
    used = [i for i in (data.get("used_memory_ids") or []) if i in by_id]
    message_id = store.add_message(conversation_id, "assistant", reply, mode, mood, used)
    return {
        "conversation_id": conversation_id,
        "message_id": message_id,
        "mode": mode,
        "sounds_like_you": sounds_like_you(store) if mode == "me_now" else None,
        "future_years": years,
        "nudge": nudge,
        "reply": reply,
        "mood": mood,
        "used_memories": [by_id[i] for i in used],
        "help": help_info,
        "request_log_id": res.log_id,
        "correction": _correction(store, data, message, by_id),
        "offline": offline,
    }


def record_feedback(store, message_id: int, verdict: str, fixed: str | None = None) -> dict:
    """ "Yes, that's me" / "Not like me" on a Me Now draft. A fixed version written by the
    user becomes a `correction` training example (pending review, like every example)."""
    msg = store.one("SELECT * FROM messages WHERE id=?", (message_id,))
    if not msg or msg["role"] != "assistant" or msg["mode"] != "me_now":
        raise LookupError("not a Me Now draft")
    example_id = msg["feedback_example_id"]
    fixed = (fixed or "").strip()
    if verdict == "not_me" and fixed and fixed != msg["content"].strip() and not example_id:
        request = store.one(
            "SELECT content FROM messages WHERE conversation_id=? AND role='user' AND id<? ORDER BY id DESC LIMIT 1",
            (msg["conversation_id"], message_id),
        )
        if request:
            from app.dataset.schema import system_message

            settings = store.get_settings()
            lang = settings.get("language", "en")
            example_id = store.add_training_example(
                [
                    system_message(settings.get("user_name")),
                    {"role": "user", "content": request["content"]},
                    {"role": "assistant", "content": fixed[:20_000]},
                ],
                "correction",
                quality=0.9,
                actor="user",
                language=lang if lang in ("de", "en") else "en",
                source_kind="correction",
                generator="local",  # the text is the user's own, not the model's draft
            )
    store.x("UPDATE messages SET feedback=?, feedback_example_id=? WHERE id=?", (verdict, example_id, message_id))
    store.audit("me_now.feedback", f"message:{message_id}", {"verdict": verdict, "example_id": example_id})
    return {"message_id": message_id, "feedback": verdict, "example_id": example_id}
