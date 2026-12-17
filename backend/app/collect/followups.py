"""Deeper follow-ups on short answers (Phase 4 spec 3.5): "Tell me more: why did that matter?"

Local and free: a short answer gets one follow-up that quotes its first words, so it is
personal and never a repeat. Long answers and secret ones get none.
"""

from __future__ import annotations

import re
import zlib

SHORT_WORDS = 15
TEMPLATES = {
    "en": [
        "You said “{q}”. Tell me more: why did that matter to you?",
        "You said “{q}”. What happened next?",
        "You said “{q}”. How did that feel at the time?",
        "You said “{q}”. Can you give me one concrete example?",
        "You said “{q}”. What does that say about you?",
    ],
    "de": [
        "Du hast gesagt: „{q}“. Erzähl mehr: Warum war dir das wichtig?",
        "Du hast gesagt: „{q}“. Was ist danach passiert?",
        "Du hast gesagt: „{q}“. Wie hat sich das damals angefühlt?",
        "Du hast gesagt: „{q}“. Kannst du ein konkretes Beispiel geben?",
        "Du hast gesagt: „{q}“. Was sagt das über dich?",
    ],
}


def is_short(text: str) -> bool:
    return 0 < len(text.split()) < SHORT_WORDS


def follow_up(text: str, language: str = "en", sensitivity: str = "normal") -> str | None:
    text = re.sub(r"\s+", " ", text).strip()
    if sensitivity == "secret" or not is_short(text):
        return None
    words = text.split()
    quote = " ".join(words[:8]).rstrip(".,!?;:") + ("…" if len(words) > 8 else "")
    options = TEMPLATES.get(language, TEMPLATES["en"])
    return options[zlib.crc32(text.encode()) % len(options)].format(q=quote)
