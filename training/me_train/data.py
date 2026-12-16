"""Load the bundle's chat JSONL and make the system line match the one used at runtime."""

from __future__ import annotations

import json


def persona_line(user_name: str | None) -> str:
    # Same text as backend app/dataset/schema.system_message and the runtime prompt for my model.
    name = (user_name or "").strip() or "me"
    return f"You are {name}. Speak as yourself."


def load_jsonl(text: str, user_name: str | None) -> list[dict]:
    rows = []
    system = {"role": "system", "content": persona_line(user_name)}
    for line in text.splitlines():
        if not line.strip():
            continue
        msgs = [m for m in json.loads(line)["messages"] if m["role"] != "system"]
        if not any(m["role"] == "assistant" for m in msgs):
            continue
        rows.append({"messages": [system, *({"role": m["role"], "content": m["content"]} for m in msgs)]})
    return rows
