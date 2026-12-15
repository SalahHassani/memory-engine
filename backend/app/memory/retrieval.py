"""Memory retrieval for chat turns and search. Secret items are never returned,
so they can never be placed into an AI request."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from datetime import date

KIND_CODE = {"entry": 1, "fact": 2, "episode": 3}
CODE_KIND = {v: k for k, v in KIND_CODE.items()}
RRF_K = 60  # reciprocal rank fusion constant
RECENCY_WEIGHT = 0.3  # up to +30% for something from today
RECENCY_HALF_LIFE_DAYS = 45
_WORD = re.compile(r"\w{3,}", re.UNICODE)


def fts_query(text: str, max_terms: int = 24) -> str:
    """User text -> a safe FTS5 query: quoted words OR-ed together (no FTS syntax passes through)."""
    words = []
    for w in _WORD.findall(text.lower()):
        if w not in words:
            words.append(w)
    return " OR ".join(f'"{w}"' for w in words[:max_terms])


def recency_boost(day: str | None, today: date | None = None) -> float:
    if not day:
        return 1.0
    try:
        age = ((today or date.today()) - date.fromisoformat(day[:10])).days
    except ValueError:
        return 1.0
    return 1.0 + RECENCY_WEIGHT * math.exp(-max(0, age) * math.log(2) / RECENCY_HALF_LIFE_DAYS)


@dataclass
class Memory:
    id: str  # "fact:12", "entry:3", "episode:7"
    kind: str
    text: str
    date: str | None
    source_entry_id: int | None
    score: float = 0.0
    confirmed: bool = False

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def _tokens(text: str) -> int:
    return max(1, len(text) // 4)


def fact_text(f: dict) -> str:
    rel = f["relation"].replace("_", " ")
    return f"{f['subject']} {rel} {f['object']}"


class Retriever:
    def __init__(self, store, index, embedder):
        self.store = store
        self.index = index
        self.embedder = embedder

    # ---- indexing ---------------------------------------------------------
    def index_entry(self, entry: dict) -> None:
        if entry["text"].strip():
            self.index.upsert("entry", entry["id"], self.embedder.embed([entry["text"]])[0], self.embedder.name)

    def index_fact(self, fact: dict) -> None:
        self.index.upsert("fact", fact["id"], self.embedder.embed([fact_text(fact)])[0], self.embedder.name)

    def index_episode(self, ep_id: int, summary: str) -> None:
        self.index.upsert("episode", ep_id, self.embedder.embed([summary])[0], self.embedder.name)

    def reindex_missing(self) -> int:
        """Embed anything that has no vector yet or one from another model."""
        n = 0
        model = self.embedder.name
        for e in self.store.q(
            "SELECT e.* FROM entries e LEFT JOIN embeddings m ON m.owner_kind='entry' AND m.owner_id=e.id "
            "WHERE (m.id IS NULL OR m.model != ?) AND e.text != ''",
            (model,),
        ):
            self.index_entry(e)
            n += 1
        for f in self.store.q(
            "SELECT f.* FROM facts f LEFT JOIN embeddings m ON m.owner_kind='fact' AND m.owner_id=f.id "
            "WHERE m.id IS NULL OR m.model != ?",
            (model,),
        ):
            self.index_fact(f)
            n += 1
        for ep in self.store.q(
            "SELECT p.* FROM episodes p LEFT JOIN embeddings m ON m.owner_kind='episode' AND m.owner_id=p.id "
            "WHERE m.id IS NULL OR m.model != ?",
            (model,),
        ):
            self.index_episode(ep["id"], ep["summary"])
            n += 1
        return n

    # ---- lookup -----------------------------------------------------------
    def _load(self, kind: str, oid: int, score: float, include_secret: bool) -> Memory | None:
        if kind == "fact":
            f = self.store.get_fact(oid)
            if not f or f["status"] in ("rejected", "outdated"):
                return None
            if f["sensitivity"] == "secret" and not include_secret:
                return None
            return Memory(
                f"fact:{oid}",
                "fact",
                fact_text(f),
                f["valid_from"] or f["created_at"][:10],
                f["source_entry_id"],
                score,
                f["status"] == "confirmed",
            )
        if kind == "entry":
            e = self.store.get_entry(oid)
            if not e or (e["sensitivity"] == "secret" and not include_secret):
                return None
            return Memory(f"entry:{oid}", "entry", e["text"], e["created_at"][:10], oid, score, True)
        if kind == "episode":
            p = self.store.one("SELECT * FROM episodes WHERE id=?", (oid,))
            if not p or (p["sensitivity"] == "secret" and not include_secret):
                return None
            return Memory(f"episode:{oid}", "episode", p["summary"], p["happened_on"], p["entry_id"], score, True)
        return None

    def keyword_hits(self, query: str, kinds: tuple, limit: int) -> list[tuple[str, int, float]]:
        q = fts_query(query)
        if not q:
            return []
        codes = tuple(KIND_CODE[k] for k in kinds)
        rows = self.store.q(
            f"SELECT rowid, bm25(search_fts) AS rank FROM search_fts WHERE search_fts MATCH ? "
            f"AND rowid % 4 IN ({','.join('?' * len(codes))}) ORDER BY rank LIMIT ?",
            (q, *codes, limit),
        )
        return [(CODE_KIND[r["rowid"] % 4], r["rowid"] // 4, -r["rank"]) for r in rows]

    def search(
        self, query: str, kinds=("entry", "fact", "episode"), k: int = 10, include_secret: bool = False
    ) -> list[Memory]:
        """Hybrid search: vector hits and keyword (FTS5) hits fused by reciprocal rank, then a
        gentle recency boost. Secret items are dropped unless include_secret."""
        if not query.strip():
            return []
        kinds = tuple(kinds)
        qv = self.embedder.embed([query], kind="query")[0]
        vector = self.index.search(qv, kinds, k * 3, self.embedder.name)
        keyword = self.keyword_hits(query, kinds, k * 3)
        fused: dict[tuple[str, int], float] = {}
        for hits in (vector, keyword):
            for rank, (kind, oid, _score) in enumerate(hits):
                fused[(kind, oid)] = fused.get((kind, oid), 0.0) + 1.0 / (RRF_K + rank + 1)
        out = []
        for (kind, oid), score in fused.items():
            m = self._load(kind, oid, score, include_secret)
            if m:
                m.score = round(score * recency_boost(m.date) * (RRF_K + 1) / 2, 4)  # ~1.0 = top in both
                out.append(m)
        out.sort(key=lambda m: m.score, reverse=True)
        return out[:k]

    def context_for_chat(self, message: str, budget_tokens: int = 2000) -> list[Memory]:
        """Semantic hits + recent episodes + top confirmed facts, within budget. Never secret."""
        picked: dict[str, Memory] = {}
        for m in self.search(message, k=8):
            picked.setdefault(m.id, m)
        for p in self.store.recent_episodes(3):
            ep = self._load("episode", p["id"], 0.0, False)
            if ep:
                picked.setdefault(ep.id, ep)
        for f in self.store.q(
            "SELECT id FROM facts WHERE status='confirmed' AND sensitivity != 'secret' "
            "ORDER BY confidence DESC, updated_at DESC LIMIT 12"
        ):
            fm = self._load("fact", f["id"], 0.0, False)
            if fm:
                picked.setdefault(fm.id, fm)
        out, used = [], 0
        for m in picked.values():
            text = m.text if len(m.text) <= 600 else m.text[:600] + "…"
            cost = _tokens(text) + 8
            if used + cost > budget_tokens:
                continue
            m.text = text
            out.append(m)
            used += cost
        return out
