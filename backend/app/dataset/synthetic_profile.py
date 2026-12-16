"""Synthetic profile "Alex Beispiel" at full size (Phase 4 step 1): entries, facts, goals and
training examples for the performance budget test and for trying the UI with a lot of data.

    seed_profile(store, retriever, entries=10_000, examples=5_000)

Deterministic (seeded). Made-up person only, no PII: Alex lives in Leipzig, designs apps,
cycles, has a sister (Mia) and a dog (Bruno). Rows are bulk-inserted (no per-row audit
lines) so 10,000 entries take seconds, and go through the same FTS triggers and vector
index as real data, so search is measured honestly.
"""

from __future__ import annotations

import json
import random
from datetime import UTC, datetime, timedelta

from app.dataset import synthetic

ENTRY_KINDS = (("text", 0.55), ("voice", 0.25), ("checkin", 0.1), ("reflection", 0.1))
MOODS = ("calm", "happy", "tired", "stressed", "curious", "sad", "proud", None)
SENSITIVITY = (("normal", 0.9), ("private", 0.08), ("secret", 0.02))
STATUS = (("approved", 0.5), ("pending", 0.35), ("rejected", 0.15))

DAY = {
    "en": [
        "Rode to the studio along the river, {w} out.",
        "Bruno woke me at six, as usual.",
        "Long call with Mia about her new flat.",
        "Worked on the onboarding screens for the bakery app.",
        "Cooked lentil soup, too much as always.",
        "Read on the balcony until it got dark.",
        "Team lunch, we talked about {topic} for an hour.",
        "Couldn't focus today. Too many tabs open, in every sense.",
        "Went to the climbing gym with Jonas.",
        "Spent the evening fixing my bike's gears.",
        "Market on Saturday: cherries, cheese, a plant I don't need.",
        "Wrote down three ideas for the side project.",
    ],
    "de": [
        "Mit dem Rad zum Studio, draußen {w}.",
        "Bruno hat mich um sechs geweckt, wie immer.",
        "Langes Telefonat mit Mia über ihre neue Wohnung.",
        "An den Onboarding-Screens für die Bäckerei-App gearbeitet.",
        "Linsensuppe gekocht, wie immer zu viel.",
        "Auf dem Balkon gelesen, bis es dunkel war.",
        "Teamessen, eine Stunde über {topic} geredet.",
        "Konnte mich heute nicht konzentrieren. Zu viele Tabs offen, in jeder Hinsicht.",
        "Mit Jonas in der Kletterhalle gewesen.",
        "Abends die Gangschaltung am Rad repariert.",
        "Samstagsmarkt: Kirschen, Käse, eine Pflanze, die ich nicht brauche.",
        "Drei Ideen für das Nebenprojekt aufgeschrieben.",
    ],
}
WEATHER = {"en": ["sunny", "grey", "rainy", "windy", "cold"], "de": ["sonnig", "grau", "Regen", "windig", "kalt"]}

FACTS = [
    ("Alex", "lives_in", "Leipzig", "places"),
    ("Alex", "works_as", "app designer", "work"),
    ("Alex", "has_sister", "Mia", "family"),
    ("Alex", "has_dog", "Bruno", "daily_life"),
    ("Alex", "likes", "cycling", "health"),
    ("Alex", "likes", "lentil soup", "daily_life"),
    ("Alex", "friend_of", "Jonas", "friends"),
    ("Alex", "values", "honesty", "values"),
    ("Alex", "learning", "Spanish", "learning"),
    ("Alex", "dislikes", "long meetings", "work"),
]
GOALS = [
    ("Ride 3,000 km this year", "health"),
    ("Ship the side project", "work"),
    ("Spanish at B1", "learning"),
    ("Visit Mia every month", "family"),
    ("Save for a cargo bike", "money"),
    ("Read 20 books", "learning"),
]


def _pick(rng: random.Random, weighted) -> str:
    r, acc = rng.random(), 0.0
    for value, w in weighted:
        acc += w
        if r < acc:
            return value
    return weighted[-1][0]


def _cores(lang: str) -> list[tuple[str, str]]:
    out = []
    for topic, (_types, by_lang) in synthetic.CONTENT.items():
        for _q, slots, a_tpl in by_lang[lang]:
            out += [(topic, a_tpl.format(x=x)) for x in slots]
    return out


def entries(n: int = 10_000, seed: int = 11, *, end: datetime | None = None, days: int = 3 * 365) -> list[dict]:
    """n journal-like entries spread over `days` days before `end`, EN and DE."""
    rng = random.Random(seed)
    end = end or datetime.now(UTC)
    cores = {lang: _cores(lang) for lang in ("en", "de")}
    rows = []
    for i in range(n):
        lang = "en" if rng.random() < synthetic.LANG_WEIGHTS["en"] else "de"
        topic, core = rng.choice(cores[lang])
        parts = [
            rng.choice(DAY[lang]).format(w=rng.choice(WEATHER[lang]), topic=topic.replace("_", " ")),
            core[0].upper() + core[1:],
        ]
        parts += rng.sample(DAY[lang], rng.randint(0, 3))
        text = " ".join(p.format(w=rng.choice(WEATHER[lang]), topic=topic.replace("_", " ")) for p in parts)
        created = end - timedelta(days=days * (n - i) / n, minutes=rng.randint(0, 900))
        rows.append(
            {
                "created_at": created.isoformat(timespec="seconds"),
                "kind": _pick(rng, ENTRY_KINDS),
                "text": text,
                "mood": rng.choice(MOODS),
                "status": "processed",
                "sensitivity": _pick(rng, SENSITIVITY),
            }
        )
    return rows


def seed_profile(store, retriever=None, *, entries_n: int = 10_000, examples_n: int = 5_000, seed: int = 11) -> dict:
    """Insert the whole synthetic profile into an empty (test) database. With a retriever,
    entries and facts are embedded too (batched), so vector search has real work to do."""
    rng = random.Random(seed)
    now = datetime.now(UTC)
    stamp = now.isoformat(timespec="seconds")
    ents = entries(entries_n, seed, end=now)
    exs = synthetic.examples(examples_n, seed, start=now, days=2 * 365)
    with store.lock:
        c = store.conn
        c.executemany(
            "INSERT INTO entries (created_at, kind, text, mood, status, sensitivity) VALUES (?,?,?,?,?,?)",
            [(e["created_at"], e["kind"], e["text"], e["mood"], e["status"], e["sensitivity"]) for e in ents],
        )
        entry_ids = [r[0] for r in c.execute("SELECT id FROM entries ORDER BY id").fetchall()]
        c.executemany(
            "INSERT INTO facts (subject, relation, object, topic, confidence, status, created_at, updated_at) "
            "VALUES (?,?,?,?,?,?,?,?)",
            [(s, r, o, t, 0.9, "confirmed", stamp, stamp) for s, r, o, t in FACTS],
        )
        c.executemany(
            "INSERT INTO goals (title, area, status, created_at, updated_at) VALUES (?,?,?,?,?)",
            [(g, a, "active", stamp, stamp) for g, a in GOALS],
        )
        ex_rows = []
        for r in exs:
            status = _pick(rng, STATUS)
            ex_rows.append(
                (
                    r["uid"],
                    r["created_at"],
                    json.dumps(r["messages"], ensure_ascii=False),
                    r["type"],
                    r["topic"],
                    r["language"],
                    rng.choice(entry_ids) if entry_ids and r["source_kind"] == "entry" else None,
                    r["source_kind"],
                    r["generator"],
                    r["quality"],
                    status,
                    r["edited"],
                    r["split"],
                    r["created_at"] if status != "pending" else None,
                )
            )
        c.executemany(
            "INSERT INTO training_examples (uid, created_at, messages_json, type, topic, language, source_entry_id, "
            "source_kind, generator, quality, status, edited, split, reviewed_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            ex_rows,
        )
        c.commit()
    if retriever is not None:
        _embed_all(store, retriever)
    return {
        "entries": len(ents),
        "facts": len(FACTS),
        "goals": len(GOALS),
        "examples": len(exs),
    }


def _embed_all(store, retriever, batch: int = 500) -> None:
    import numpy as np

    emb, index = retriever.embedder, retriever.index
    rows = [("entry", r["id"], r["text"]) for r in store.q("SELECT id, text FROM entries WHERE text != ''")]
    rows += [
        ("fact", r["id"], f"{r['subject']} {r['relation'].replace('_', ' ')} {r['object']}")
        for r in store.q("SELECT * FROM facts")
    ]
    with store.lock:
        c = store.conn
        for i in range(0, len(rows), batch):
            chunk = rows[i : i + batch]
            vecs = emb.embed([t for _, _, t in chunk])
            for (kind, oid, _), v in zip(chunk, vecs, strict=True):
                blob = np.asarray(v, dtype=np.float32).tobytes()
                cur = c.execute(
                    "INSERT INTO embeddings (owner_kind, owner_id, model, vector) VALUES (?,?,?,?)",
                    (kind, oid, emb.name, blob),
                )
                if index.use_vec:
                    c.execute("INSERT INTO embeddings_vec (rowid, embedding) VALUES (?, ?)", (cur.lastrowid, blob))
        c.commit()
