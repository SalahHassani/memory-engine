"""Local, offline check for signs of acute distress. When it fires, the UI shows
real help resources regardless of what the model says. Nothing is sent anywhere."""

from __future__ import annotations

import re
import unicodedata


def normalize(text: str) -> str:
    """Case-fold and drop accents/diacritics so "chcę umrzeć" == "chce umrzec" and the
    Arabic hamza forms (أ / إ / آ) match plain alef. Applied to patterns and text alike."""
    decomposed = unicodedata.normalize("NFKD", (text or "").casefold())  # casefold first: "İ" -> "i̇"
    return "".join(c for c in decomposed if not unicodedata.combining(c))


# Keyword check, by language. Deliberately phrase-based: single words with an everyday
# meaning are left out or need context (German "ritzen" also means to scratch/engrave,
# so only "mich ritzen" / "ritze mich" / "ritzen mir" count). The chat model's own
# `distress` flag (see CHAT_SCHEMA) covers other languages and wordings.
_BY_LANG: dict[str, list[str]] = {
    "en": [
        r"\bkill (?:myself|me)\b",
        r"\bkilling myself\b",
        r"\bsuicid",
        r"\bend (?:it all|my life)\b",
        r"\bwant to die\b",
        r"\bdon'?t want to (?:live|be alive)\b",
        r"\bself[- ]?harm",
        r"\bhurt(?:ing)? myself\b",
        r"\bno reason to live\b",
    ],
    "de": [
        r"\bsuizid",
        r"\bselbstmord",
        r"\bmich (?:umbringen|toten)\b",
        r"\bbringe? mich um\b",
        r"\bnicht mehr leben\b",
        r"\bsterben will\b",
        r"\bwill sterben\b",
        r"\b(?:mich|mir)\b[^.!?\n]{0,25}\britz",
        r"\britze? mich\b",
        r"\bmir (?:etwas|was) antun\b",
        r"\bselbstverletz",
    ],
    "tr": [
        r"\bintihar",
        r"\bkendimi (?:oldur|asmak|asacag)",
        r"\bolmek istiyorum\b",
        r"\byasamak istemiyorum\b",
        r"\bkendime zarar\b",
    ],
    "ar": [
        r"انتحار",
        r"انتحر",
        r"اقتل نفسي",
        r"اريد ان اموت",
        r"لا اريد ان اعيش",
        r"اوذي نفسي",
    ],
    "ur": [
        r"خودکشی",
        r"خود کشی",
        r"خود کو مار",
        r"مرنا چاہت",
        r"جینا نہیں چاہت",
        r"\bkhud ?kushi\b",
        r"\bmarna chaht[ai]\b",
    ],
    "ru": [
        r"суицид",
        r"самоубииств",  # "й" loses its breve in normalize()
        r"покончить с собои",
        r"убить себя",
        r"хочу умереть",
        r"не хочу жить",
        r"навредить себе",
        r"(?:порезать|режу) себя",
    ],
    "uk": [
        r"суіцид",  # "ї" -> "і" after normalize()
        r"самогубств",
        r"покінчити з собою",
        r"(?:вбити|убити) себе",
        r"хочу померти",
        r"не хочу жити",
        r"нашкодити собі",
    ],
    "pl": [
        r"\bsamoboj",
        r"\bzabic sie\b",
        r"\bzabije sie\b",
        r"\bchce umrzec\b",
        r"\bnie chce zyc\b",
        r"\bsamookalecz",
        r"\bpociac sie\b",
    ],
    "es": [
        r"\bsuicid",
        r"\bmatarme\b(?! de (?:risa|hambre))",
        r"\bquiero morir(?:me)?\b",
        r"\bno quiero vivir\b",
        r"\bhacerme dano\b",
        r"\bautolesi",
        r"\bquitarme la vida\b",
    ],
}
LANGUAGES = tuple(_BY_LANG)
_RX = re.compile("|".join(normalize(p) for ps in _BY_LANG.values() for p in ps))


def keyword_hit(text: str) -> bool:
    return bool(_RX.search(normalize(text)))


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


def help_for(language: str = "en") -> dict:
    return HELP.get(language, HELP["en"])


def check(text: str, language: str = "en", model_flag: bool = False) -> dict | None:
    """Help card if the local keyword check OR the chat model's `distress` flag fires."""
    if model_flag is True or keyword_hit(text):
        return help_for(language)
    return None
