"""Talk walk (Phase 4 spec 2.3): one long free-talk recording (up to 30 minutes) becomes
several entries, one per topic. Everything runs locally: Whisper for the transcript, then
a TextTiling-style split on the local embeddings plus spoken cue phrases ("another thing",
"übrigens"). No AI call, nothing leaves the computer.
"""

from __future__ import annotations

import re

import numpy as np

MAX_SECONDS = 30 * 60
AUTO_WALK_SECONDS = 5 * 60  # voice memos at least this long are treated as talk walks
WINDOW = 3  # sentences on each side of a possible boundary
MIN_WORDS = 60  # a part shorter than this is merged into its neighbour
MAX_WORDS = 700  # a part longer than this is split at its weakest point
DEPTH = 0.12  # bonus for a spoken cue phrase
MIN_DEPTH = 0.02  # a dip smaller than this is never a topic change
CUES = re.compile(
    r"^(anyway|another thing|something else|oh,? and|also,? |by the way|speaking of|now about|"
    r"übrigens|noch was|ach ja|apropos|anderes thema|was anderes|außerdem|jetzt zu)",
    re.IGNORECASE,
)
_SENT = re.compile(r"(?<=[.!?…])\s+|\n+")

# Tiny keyword map for a first topic tag per part (better tagging comes with data quality).
TOPIC_WORDS = {
    "work": "work job office project client boss meeting deadline team arbeit job büro projekt kunde chef meeting kollegen",
    "family": "mother father mom dad sister brother parents family grandma mutter vater mama papa schwester bruder eltern familie oma",
    "relationships": "partner girlfriend boyfriend wife husband love date freundin freund frau mann liebe beziehung",
    "friends": "friend friends party drinks freunde kumpel feier",
    "health": "sleep run running gym doctor tired sick bike cycling schlaf laufen arzt müde krank fahrrad sport",
    "money": "money rent salary save savings bills geld miete gehalt sparen rechnung",
    "learning": "learn course book reading study spanish lernen kurs buch lesen studium",
    "daily_life": "cook cooking dinner breakfast shopping market home kochen essen frühstück einkaufen markt wohnung",
    "decisions": "decide decision should choose option entscheiden entscheidung sollte wählen",
    "values": "believe important fair honest matters glaube wichtig fair ehrlich",
}
_TOPIC_SETS = {k: set(v.split()) for k, v in TOPIC_WORDS.items()}


def sentences(text: str) -> list[str]:
    return [s.strip() for s in _SENT.split(text or "") if s.strip()]


def _words(s: str) -> int:
    return len(s.split())


def guess_topic(text: str) -> str:
    words = re.findall(r"\w+", text.lower())
    scores = {k: sum(w in ws for w in words) for k, ws in _TOPIC_SETS.items()}
    best = max(scores, key=lambda k: scores[k])
    return best if scores[best] > 0 else "other"


def split(text: str, embed) -> list[str]:
    """Split a transcript into topic parts. `embed(list[str]) -> array` (normalised)."""
    sents = sentences(text)
    if sum(_words(s) for s in sents) < 2 * MIN_WORDS or len(sents) < 2 * WINDOW:
        return [text.strip()] if text.strip() else []
    vecs = np.asarray(embed(sents), dtype=np.float32)
    gaps = []  # similarity between the windows left and right of each gap
    for i in range(1, len(sents)):
        left = vecs[max(0, i - WINDOW) : i].mean(axis=0)
        right = vecs[i : i + WINDOW].mean(axis=0)
        denom = float(np.linalg.norm(left) * np.linalg.norm(right)) or 1.0
        gaps.append(float(left @ right) / denom)
    # TextTiling depth score: how far a gap dips below the peaks climbed to on each side
    depth = []
    for i, g in enumerate(gaps):
        lpk, j = g, i
        while j > 0 and gaps[j - 1] >= lpk:
            j -= 1
            lpk = gaps[j]
        rpk, j = g, i
        while j < len(gaps) - 1 and gaps[j + 1] >= rpk:
            j += 1
            rpk = gaps[j]
        d = (lpk - g) + (rpk - g)
        if CUES.match(sents[i + 1]):
            d += DEPTH  # a spoken "anyway…" is a strong hint
        depth.append(d)
    # Greedy: deepest dips first, as long as every part keeps at least MIN_WORDS.
    words = [_words(x) for x in sents]
    cuts: list[int] = []
    # Adaptive cut-off (TextTiling): clearly deeper than a typical dip in this talk. Works for
    # any embedding model, whose similarity levels differ.
    cutoff = max(MIN_DEPTH, float(np.mean(depth) + 0.5 * np.std(depth)))
    for i in sorted(range(len(depth)), key=lambda k: -depth[k]):
        if depth[i] < cutoff:
            break
        b = i + 1
        bounds = sorted([0, *cuts, b, len(sents)])
        if all(sum(words[x:y]) >= MIN_WORDS for x, y in zip(bounds, bounds[1:], strict=False)):
            cuts.append(b)
    cuts.sort()
    parts = [sents[a:b] for a, b in zip([0, *cuts], [*cuts, len(sents)], strict=True)]
    out: list[list[str]] = []
    start = 0
    for p in parts:
        out += _split_long(p, vecs[start : start + len(p)])
        start += len(p)
    return [" ".join(p) for p in out if p]


def _split_long(part: list[str], vecs) -> list[list[str]]:
    if sum(_words(s) for s in part) <= MAX_WORDS or len(part) < 4:
        return [part]
    sims = [float(vecs[i - 1] @ vecs[i]) for i in range(1, len(part))]
    mid = len(part) // 2
    lo, hi = max(1, mid // 2), min(len(part) - 1, mid + mid // 2)
    at = min(range(lo, hi + 1), key=lambda i: sims[i - 1])
    return _split_long(part[:at], vecs[:at]) + _split_long(part[at:], vecs[at:])


def split_entry(s, entry_id: int) -> dict:
    """After transcription: turn one talk-walk entry into one entry per topic. The first
    part stays in the original entry (with the recording); the others are new entries."""
    e = s.store.get_entry(entry_id)
    if not e or e["kind"] != "talk_walk" or not e["text"].strip():
        return {"skipped": "nothing to split"}
    meta = dict(e["meta"] or {})
    if meta.get("split"):
        return {"skipped": "already split"}
    parts = split(e["text"], lambda xs: s.retriever.embedder.embed(xs))
    ids = [entry_id]
    for i, text in enumerate(parts):
        topic = guess_topic(text)
        pm = {"walk": entry_id, "part": i + 1, "of": len(parts), "topic": topic, "split": True}
        if i == 0:
            s.store.update_entry(entry_id, actor="system", text=text)
            s.store.set_entry_meta(entry_id, {**meta, **pm})
        else:
            child = s.store.add_entry("talk_walk", text, created_at=e["created_at"], actor="system", meta=pm)
            ids.append(child["id"])
    for eid in ids:
        s.jobs.enqueue("embed", {"entry_id": eid})
        s.jobs.enqueue("extract", {"entry_id": eid}, dedupe=True)
    return {"entry_id": entry_id, "parts": len(parts), "entries": ids}
