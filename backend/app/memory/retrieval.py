"""Memory retrieval for chat turns and search. Secret items are never returned,
so they can never be placed into an AI request."""

from __future__ import annotations

from dataclasses import dataclass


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

    def search(
        self, query: str, kinds=("entry", "fact", "episode"), k: int = 10, include_secret: bool = False
    ) -> list[Memory]:
        if not query.strip():
            return []
        qv = self.embedder.embed([query], kind="query")[0]
        hits = self.index.search(qv, tuple(kinds), k * 2, self.embedder.name)
        out = []
        for kind, oid, score in hits:
            m = self._load(kind, oid, score, include_secret)
            if m:
                out.append(m)
            if len(out) >= k:
                break
        return out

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
