"""Automatic quality checks for generated examples (Phase 2 spec 2.4).

Every example gets a score 0-1 from four checks:
- faithful: the answer is supported by the source entry. Local checks (no new names,
  numbers or dates that aren't in the source; word overlap; embedding similarity) plus
  the model's own support check when one was run.
- voice: matches the Style Card (sentence length, emoji use, languages, words never used).
- not duplicate: embedding similarity < 0.92 to existing examples.
- safe: no secrets (PII scanner), no secret-tagged facts, no known third-party names,
  no redaction placeholders left.
Unsafe or duplicate examples score 0. Below 0.5 an example is auto-rejected, but it
stays visible in the "rejected" list.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from difflib import SequenceMatcher

import numpy as np

from app.dataset import pii
from app.dataset.anonymize import Person, names_left
from app.dataset.schema import DUPLICATE_SIMILARITY, QUALITY_THRESHOLD

_WORD = re.compile(r"[\wäöüßÄÖÜ']+")
STOP = set(
    """the a an and or but to of in on at for with is are was were be been it this that i you he she we they me my
your our so if as not no do does did have has had just very really can will would there here what when how about
from by up out into over than then too also its i'm im it's dont don't der die das und oder aber zu von im in am an
auf für mit ist sind war waren es ich du er sie wir ihr mich mir mein meine dein nicht kein ein eine einen dem den des
auch so wenn wie was noch schon dann mal ja nein hab habe hat haben bin bist sehr""".split()
)
SENTENCE_START = re.compile(r"(?:^|[.!?]\s+|\n)([A-ZÄÖÜ][\wäöüß]+)")


def _content_words(text: str) -> list[str]:
    return [w for w in (t.lower() for t in _WORD.findall(text)) if w not in STOP and len(w) > 2]


def _specifics(text: str, language: str = "en") -> set[str]:
    """Names, numbers and dates: things that are either in the source or invented.
    In German every noun is capitalised, so there only numbers and dates count."""
    nums = set(re.findall(r"\b\d+(?:[.,:/]\d+)*\b", text))
    if language == "de":
        return nums
    starts = {m.group(1) for m in SENTENCE_START.finditer(text)}
    caps = {w for w in re.findall(r"\b[A-ZÄÖÜ][\wäöüß]{2,}\b", text) if w not in starts}
    return {w.lower() for w in caps | nums}


@dataclass
class Check:
    faithful: float
    voice: float
    duplicate_of: float  # max similarity to an existing example
    safe: bool
    problems: list[str] = field(default_factory=list)
    verbatim: float = 1.0  # share of my own wording (see verbatim_ratio)

    @property
    def score(self) -> float:
        if not self.safe or self.duplicate_of >= DUPLICATE_SIMILARITY:
            return 0.0
        return round(min(1.0, 0.7 * self.faithful + 0.3 * self.voice), 3)

    @property
    def passed(self) -> bool:
        return self.score >= QUALITY_THRESHOLD

    def detail(self) -> dict:
        return {
            "faithful": round(self.faithful, 3),
            "voice": round(self.voice, 3),
            "duplicate_similarity": round(self.duplicate_of, 3),
            "safe": self.safe,
            "verbatim": self.verbatim,
            "problems": self.problems,
        }


# Phase 4 spec 4: how much of the answer is literally my wording from the source.
OWN_WORDS_MIN = 0.85  # at least this share of the answer's words, in order, from the source
LIGHT_EDIT_MIN = 0.55
PARAPHRASE_MIN = 0.35  # below: the answer is too far from my words and is rejected


def verbatim_ratio(answer: str, source: str) -> float:
    """Share of the answer's words that appear in the same order in the source (0..1)."""
    a = [w.lower() for w in _WORD.findall(answer)]
    b = [w.lower() for w in _WORD.findall(source)]
    if not a:
        return 0.0
    blocks = SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks()
    return round(sum(m.size for m in blocks) / len(a), 3)


def origin_quality(ratio: float) -> str:
    if ratio >= OWN_WORDS_MIN:
        return "own_words"
    return "light_edit" if ratio >= LIGHT_EDIT_MIN else "generated"


def faithfulness(
    answer: str, source: str, sim: float, model_supported: bool | None, language: str = "en"
) -> tuple[float, list[str]]:
    problems = []
    src_lower = source.lower()
    invented = sorted(s for s in _specifics(answer, language) if s not in src_lower)
    if invented:
        problems.append("not in source: " + ", ".join(invented[:5]))
    words = _content_words(answer)
    src_words = set(_content_words(source))
    overlap = sum(1 for w in words if w in src_words) / len(words) if words else 0.0
    score = 0.6 * overlap + 0.4 * max(0.0, sim)
    if invented:
        score = min(score, 0.2)  # a made-up name/number/date sinks the example
    if model_supported is False:
        problems.append("model check: not supported by the entry")
        score = min(score, 0.3)
    elif model_supported is True:
        score = min(1.0, score + 0.15)
    return round(min(1.0, score), 3), problems


def voice_match(answer: str, style: dict | None, language: str) -> tuple[float, list[str]]:
    if not style or not style.get("confidence"):
        return 0.7, []  # no Style Card yet: neutral
    problems, score = [], 1.0
    sentences = [s for s in re.split(r"(?<=[.!?])\s+|\n+", answer) if s.strip()]
    avg = len(_WORD.findall(answer)) / max(1, len(sentences))
    target = float(style.get("avg_sentence_words") or avg)
    if target and not (0.4 * target <= avg <= 2.2 * target):
        score -= 0.25
        problems.append("sentence length unlike yours")
    emojis = len(re.findall("[\U0001f300-\U0001faff☀-➿]", answer))
    if emojis and float(style.get("emoji_per_100_words") or 0) == 0:
        score -= 0.2
        problems.append("uses emojis you don't use")
    langs = style.get("languages") or {}
    if langs and language not in langs and language != "other":
        score -= 0.25
        problems.append(f"language '{language}' not one you write in")
    lowered = answer.lower()
    banned = [w for w in style.get("never_use") or [] if w and re.search(rf"\b{re.escape(w.lower())}\b", lowered)]
    if banned:
        score -= 0.3
        problems.append("uses words you never use: " + ", ".join(banned[:3]))
    return max(0.0, round(score, 3)), problems


def safety(texts: list[str], secrets: list[str], people: list[Person]) -> tuple[bool, list[str]]:
    problems = []
    joined = "\n".join(texts)
    for f in pii.blocking(pii.scan(joined)):
        problems.append(f"secret found: {f.kind}")
    low = joined.lower()
    if any(s and len(s) >= 3 and s.lower() in low for s in secrets):
        problems.append("contains a secret-tagged fact")
    left = names_left(joined, people)
    if left:
        problems.append("third-party name left: " + ", ".join(left[:3]))
    return not problems, problems


def max_similarity(vec: np.ndarray, others: list[np.ndarray]) -> float:
    if not others:
        return 0.0
    mat = np.stack(others)
    return float(np.max(mat @ vec))


def check(
    *,
    question: str,
    answer: str,
    source: str,
    language: str,
    style: dict | None,
    secrets: list[str],
    people: list[Person],
    vec: np.ndarray,
    source_vec: np.ndarray,
    dedupe_vec: np.ndarray | None = None,
    existing: list[np.ndarray],
    model_supported: bool | None = None,
) -> Check:
    sim = float(vec @ source_vec)
    f, p1 = faithfulness(answer, source, sim, model_supported, language)
    v, p2 = voice_match(answer, style, language)
    safe, p3 = safety([question, answer], secrets, people)
    dup = max_similarity(vec if dedupe_vec is None else dedupe_vec, existing)
    problems = p1 + p2 + p3 + (["near-duplicate of an existing example"] if dup >= DUPLICATE_SIMILARITY else [])
    ratio = verbatim_ratio(answer, source)
    if ratio < PARAPHRASE_MIN:
        problems.append("paraphrases too much (not enough of my own words)")
        f = min(f, 0.3)
    return Check(faithful=f, voice=v, duplicate_of=dup, safe=safe, problems=problems, verbatim=ratio)
