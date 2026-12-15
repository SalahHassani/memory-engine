"""Vector index on top of the encrypted DB: sqlite-vec when available, numpy otherwise."""

from __future__ import annotations

import numpy as np

from app.security.sqlcipher import has_vec


class VectorIndex:
    def __init__(self, store, dim: int):
        self.store = store
        self.dim = dim
        self.use_vec = has_vec(store.conn)
        if self.use_vec:
            store.x(
                f"CREATE VIRTUAL TABLE IF NOT EXISTS embeddings_vec USING vec0(embedding float[{dim}] distance_metric=cosine)"
            )

    def upsert(self, kind: str, owner_id: int, vec: np.ndarray, model: str) -> None:
        blob = np.asarray(vec, dtype=np.float32).tobytes()
        with self.store.lock:
            old = self.store.one("SELECT id FROM embeddings WHERE owner_kind=? AND owner_id=?", (kind, owner_id))
            if old:
                self.store.x("UPDATE embeddings SET vector=?, model=? WHERE id=?", (blob, model, old["id"]))
                rid = old["id"]
                if self.use_vec:
                    self.store.x("DELETE FROM embeddings_vec WHERE rowid=?", (rid,))
            else:
                rid = self.store.x(
                    "INSERT INTO embeddings (owner_kind, owner_id, model, vector) VALUES (?,?,?,?)",
                    (kind, owner_id, model, blob),
                )
            if self.use_vec:
                self.store.x("INSERT INTO embeddings_vec (rowid, embedding) VALUES (?, ?)", (rid, blob))

    def delete(self, kind: str, owner_id: int) -> None:
        with self.store.lock:
            r = self.store.one("SELECT id FROM embeddings WHERE owner_kind=? AND owner_id=?", (kind, owner_id))
            if r:
                self.store.x("DELETE FROM embeddings WHERE id=?", (r["id"],))
                if self.use_vec:
                    self.store.x("DELETE FROM embeddings_vec WHERE rowid=?", (r["id"],))

    def prune_orphans(self) -> None:
        """Drop vectors whose entry/fact/episode no longer exists."""
        for kind, table in (("entry", "entries"), ("fact", "facts"), ("episode", "episodes")):
            for r in self.store.q(
                f"SELECT e.owner_id FROM embeddings e LEFT JOIN {table} t ON t.id=e.owner_id "
                f"WHERE e.owner_kind=? AND t.id IS NULL",
                (kind,),
            ):
                self.delete(kind, r["owner_id"])

    def search(self, vec: np.ndarray, kinds: tuple[str, ...], k: int, model: str) -> list[tuple[str, int, float]]:
        """Returns (kind, owner_id, similarity) sorted best-first."""
        q = np.asarray(vec, dtype=np.float32)
        if self.use_vec:
            rows = self.store.q(
                "SELECT v.rowid AS rid, v.distance AS d, e.owner_kind, e.owner_id, e.model FROM embeddings_vec v "
                "JOIN embeddings e ON e.id = v.rowid WHERE v.embedding MATCH ? AND k = ? ORDER BY v.distance",
                (q.tobytes(), max(k * 5, 20)),
            )
            out = [
                (r["owner_kind"], r["owner_id"], 1.0 - float(r["d"]))
                for r in rows
                if r["owner_kind"] in kinds and r["model"] == model
            ]
            return out[:k]
        rows = self.store.q(
            f"SELECT owner_kind, owner_id, vector FROM embeddings WHERE model=? AND owner_kind IN ({','.join('?' * len(kinds))})",
            (model, *kinds),
        )
        if not rows:
            return []
        mat = np.stack([np.frombuffer(r["vector"], dtype=np.float32) for r in rows])
        sims = mat @ q
        order = np.argsort(-sims)[:k]
        return [(rows[i]["owner_kind"], rows[i]["owner_id"], float(sims[i])) for i in order]
