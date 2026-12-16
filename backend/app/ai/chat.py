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
from app.ai.prompts import CHAT_SCHEMA, build_chat_system_parts
from app.memory.retrieval import fact_text

VALID_MOODS = {"neutral", "happy", "curious", "concerned"}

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
) -> dict:
    settings = store.get_settings()
    lang = settings.get("language", "en")
    if conversation_id is None or not store.one("SELECT id FROM conversations WHERE id=?", (conversation_id,)):
        conversation_id = store.new_conversation(mode)
    memories = [m.as_dict() for m in retriever.context_for_chat(message, config.context_token_budget)]
    stable, per_turn = build_chat_system_parts(
        settings["avatar"].get("name", "Doppel"), mode, store.latest_style(), memories, settings.get("user_name", "")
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
    store.add_message(conversation_id, "assistant", reply, mode, mood, used)
    return {
        "conversation_id": conversation_id,
        "reply": reply,
        "mood": mood,
        "used_memories": [by_id[i] for i in used],
        "help": help_info,
        "request_log_id": res.log_id,
        "correction": _correction(store, data, message, by_id),
        "offline": offline,
    }
