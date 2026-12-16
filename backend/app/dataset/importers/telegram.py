"""Telegram Desktop export (result.json): a single chat or the full account export."""

from __future__ import annotations

import json
from datetime import datetime

from app.dataset.importers import Files, ImportFormatError, decode, expand_zips, guess_owner


def _want(name: str) -> bool:
    return name.lower().endswith(".json")


def _text(t) -> str:
    if isinstance(t, str):
        return t
    if isinstance(t, list):
        return "".join(p if isinstance(p, str) else str(p.get("text", "")) for p in t if isinstance(p, str | dict))
    return ""


def _date(m: dict) -> str | None:
    raw = m.get("date")
    if not isinstance(raw, str):
        return None
    try:
        return datetime.fromisoformat(raw).astimezone().isoformat(timespec="seconds")
    except ValueError:
        return None


def parse(files: Files, owner_name: str | None = None) -> dict:
    docs, skipped = expand_zips(files, _want)
    messages: list[dict] = []
    senders: dict[str, str] = {}
    owner: str | None = None
    found = False
    for name, data in docs:
        try:
            root = json.loads(decode(data))
        except json.JSONDecodeError:
            skipped += 1
            continue
        if not isinstance(root, dict):
            skipped += 1
            continue
        me = root.get("personal_information")
        if isinstance(me, dict) and me.get("user_id"):
            owner = f"user{me['user_id']}"
            full = " ".join(str(me.get(k) or "") for k in ("first_name", "last_name")).strip()
            if full:
                senders[owner] = full
        chats = root.get("chats", {}).get("list") if isinstance(root.get("chats"), dict) else None
        for chat in chats if isinstance(chats, list) else [root]:
            if not isinstance(chat, dict) or not isinstance(chat.get("messages"), list):
                continue
            found = True
            conv = f"{name}:{chat.get('id', '')}"
            for m in chat["messages"]:
                if not isinstance(m, dict):
                    continue
                key = str(m.get("from_id") or m.get("actor_id") or "")
                if m.get("type") != "message":
                    messages.append(
                        {"conv": conv, "sender": "", "text": "", "date": _date(m), "type": "system", "quote": None}
                    )
                    continue
                if key and m.get("from"):
                    senders.setdefault(key, str(m["from"]))
                body = _text(m.get("text")).strip()
                kind = (
                    "text"
                    if body
                    else "media"
                    if (m.get("media_type") or m.get("photo") or m.get("file"))
                    else "deleted"
                )
                messages.append(
                    {"conv": conv, "sender": key, "text": body, "date": _date(m), "type": kind, "quote": None}
                )
    if not found:
        raise ImportFormatError("No Telegram export found. In Telegram Desktop: Export chat history → format JSON.")
    return {
        "source": "telegram",
        "kind": "chat",
        "messages": messages,
        "senders": senders,
        "owner_guess": owner if owner in senders else guess_owner(senders, owner_name),
        "files": {"read": len(docs), "skipped": skipped},
    }
