"""Training examples written in my own words (Phase 4 spec 3 + 4).

Opinion "whys", practice replies and Life Story answers are already my words, so no
generator model is involved: the question and my answer are stored as they are, after the
same safety steps the generator uses (secret facts masked, people's names replaced by
roles, blocking PII rejected). Taps without words never come here.
"""

from __future__ import annotations

import numpy as np

from app.dataset import pii
from app.dataset.anonymize import anonymize
from app.dataset.schema import system_message
from app.memory.people import all_people

OWN_WORDS_QUALITY = 0.8
GOLD_QUALITY = 0.95


def _mask_secrets(text: str, secrets: list[str]) -> str:
    for v in sorted(secrets, key=len, reverse=True):
        if v and len(v) >= 3:
            text = text.replace(v, "[REDACTED]")
    return text


def add_example(
    s,
    question: str,
    answer: str,
    *,
    type_: str,
    topic: str,
    language: str,
    source_kind: str,
    entry_id: int | None = None,
    gold: bool = False,
    origin_quality: str = "own_words",
) -> int:
    store = s.store
    facts = store.list_facts()
    people = all_people(store)
    secrets = [f["object"] for f in facts if f["sensitivity"] == "secret"]
    q = anonymize(_mask_secrets(question.strip(), secrets), people, language)
    a = anonymize(_mask_secrets(answer.strip(), secrets), people, language)
    messages = [
        system_message(store.get_settings().get("user_name")),
        {"role": "user", "content": q},
        {"role": "assistant", "content": a},
    ]
    found = pii.blocking(pii.scan(q) + pii.scan(a))
    masked = "[REDACTED" in q + a
    problems = [f"contains {f.kind}" for f in found] + (["masked secret left in the text"] if masked else [])
    vec = s.retriever.embedder.embed([f"{q}\n{a}"])[0]
    return store.add_training_example(
        messages,
        type_,
        entry_id,
        quality=0.0 if problems else (GOLD_QUALITY if gold else OWN_WORDS_QUALITY),
        topic=topic,
        language=language,
        source_kind=source_kind,
        generator="none",
        status="rejected" if problems else "pending",
        quality_detail={"own_words": origin_quality == "own_words", "safe": not problems},
        reject_reason="; ".join(problems) or None,
        vector=np.asarray(vec, dtype=np.float32).tobytes(),
        origin_quality=origin_quality,
        gold=gold,
    )
