"""Style Card: a local, statistical summary of how the user writes. Computed on
this machine (no AI call). The user can edit notes/never_use/favorite phrases;
those edits are kept when the card is recomputed."""

from __future__ import annotations

import re
from collections import Counter

STOP = set(
    """
the a an and or but to of in on at for with is are was were be been it this that i you he she we they me my your
our their so if as not no do does did have has had just very really can will would there here what when how
der die das und oder aber zu von im in am an auf für mit ist sind war waren sein es ich du er sie wir ihr mich mein
dein nicht kein ein eine einen dem den des auch so wenn wie was noch schon dann mal ja nein hab habe hat haben
hai nahi kya ka ki ke ko se main mein aur bhi
""".split()
)

EN = set("the and is are you i it to of that was have with this not but what just really".split())
DE = set("und ich ist nicht das die der ein eine es zu mit auch aber war habe heute mal ja".split())
UR_ROMAN = set("hai hain nahi kya acha achha yaar mujhe tum aap main kuch bohot bahut theek kyun".split())
EMOJI = re.compile("[\U0001f300-\U0001faff☀-➿]")
URDU_SCRIPT = re.compile("[؀-ۿ]")
USER_FIELDS = ("notes", "never_use", "favorite_phrases_user")


def _sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", text) if s.strip()]


def _lang(sentence: str) -> str:
    if URDU_SCRIPT.search(sentence):
        return "ur"
    words = set(re.findall(r"[a-zäöüß]+", sentence.lower()))
    scores = {
        "en": len(words & EN),
        "de": len(words & DE) + (2 if re.search(r"[äöüß]", sentence.lower()) else 0),
        "ur": len(words & UR_ROMAN),
    }
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] else "unknown"


def compute_style(texts: list[str], previous: dict | None = None) -> dict:
    texts = [t for t in texts if t and t.strip()]
    words_all = [w for t in texts for w in re.findall(r"[\wäöüß']+", t.lower())]
    n_words = len(words_all)
    sentences = [s for t in texts for s in _sentences(t)]
    langs = Counter(_lang(s) for s in sentences)
    known = sum(v for k, v in langs.items() if k != "unknown") or 1
    content = [w for w in words_all if w not in STOP and len(w) > 2 and not w.isdigit()]
    bigrams = Counter(zip(content, content[1:], strict=False))
    emojis = Counter(e for t in texts for e in EMOJI.findall(t))
    openers = Counter(" ".join(re.findall(r"[\wäöüß']+", t)[:2]).lower() for t in texts if t.strip())
    profile = {
        "confidence": round(min(1.0, n_words / 5000), 3),
        "words_seen": n_words,
        "texts_seen": len(texts),
        "languages": {k: round(v / known, 2) for k, v in langs.most_common() if k != "unknown"},
        "avg_sentence_words": round(n_words / max(1, len(sentences)), 1),
        "exclamation_rate": round(sum(t.count("!") for t in texts) / max(1, len(sentences)), 2),
        "question_rate": round(sum(t.count("?") for t in texts) / max(1, len(sentences)), 2),
        "ellipsis_rate": round(sum(t.count("...") + t.count("…") for t in texts) / max(1, len(sentences)), 2),
        "emoji_per_100_words": round(sum(emojis.values()) * 100 / max(1, n_words), 2),
        "top_emojis": [e for e, _ in emojis.most_common(5)],
        "favorite_words": [w for w, c in Counter(content).most_common(12) if c > 1],
        "favorite_phrases": [" ".join(b) for b, c in bigrams.most_common(8) if c > 1],
        "openers": [o for o, c in openers.most_common(5) if c > 1 and o],
        "formality": _formality(words_all),
        "notes": "",
        "never_use": [],
        "favorite_phrases_user": [],
    }
    if previous:
        for k in USER_FIELDS:
            if previous.get(k):
                profile[k] = previous[k]
    return profile


def _formality(words: list[str]) -> str:
    c = Counter(words)
    informal = c["du"] + c["dich"] + c["dir"] + c["yaar"] + c["gonna"] + c["wanna"] + c["lol"] + c["haha"]
    formal = c["sie"] + c["ihnen"] + c["regards"] + c["sincerely"] + c["dear"]
    if informal + formal < 3:
        return "unknown"
    return "casual" if informal >= formal else "formal"


def empty_style() -> dict:
    return compute_style([])
