"""Local, offline check for signs of acute distress. When it fires, the UI shows
real help resources regardless of what the model says. Nothing is sent anywhere."""

from __future__ import annotations

import re

_PATTERNS = [
    r"\bkill (?:myself|me)\b",
    r"\bsuicid",
    r"\bend (?:it all|my life)\b",
    r"\bwant to die\b",
    r"\bdon'?t want to (?:live|be alive)\b",
    r"\bself[- ]?harm",
    r"\bhurt(?:ing)? myself\b",
    r"\bno reason to live\b",
    r"\bsuizid",
    r"\bumbringen\b",
    r"\bnicht mehr leben\b",
    r"\bsterben will\b",
    r"\bwill sterben\b",
    r"\britzen\b",
    r"\bmir (?:etwas|was) antun\b",
    r"\bselbstverletz",
]
_RX = re.compile("|".join(_PATTERNS), re.I)

HELP = {
    "en": {
        "title": "You don't have to go through this alone",
        "lines": [
            "TelefonSeelsorge (free, 24/7): 0800 111 0 111 or 0800 111 0 222",
            "Chat: online.telefonseelsorge.de",
            "In an emergency call 112",
        ],
    },
    "de": {
        "title": "Du musst da nicht allein durch",
        "lines": [
            "TelefonSeelsorge (kostenlos, rund um die Uhr): 0800 111 0 111 oder 0800 111 0 222",
            "Chat: online.telefonseelsorge.de",
            "Im Notfall: 112",
        ],
    },
}


def check(text: str, language: str = "en") -> dict | None:
    if _RX.search(text or ""):
        return HELP.get(language, HELP["en"])
    return None
