"""Global search (Ctrl+K, Phase 4 spec 6).

Entries, facts and episodes use the hybrid retriever (meaning + FTS words). Examples are
matched by meaning (their stored vectors) and by word. Goals and decisions are few and
short, so a word match is enough there.
"""

from __future__ import annotations

import json
import re

import numpy as np

PER_GROUP = 6
EXAMPLE_SCAN = 5000
MIN_SIM = 0.35


def _words(q: str) -> list[str]:
    return [w for w in re.findall(r"[\wäöüß]+", q.lower()) if len(w) >= 2][:6]


def _like(cols: list[str], words: list[str]) -> tuple[str, list[str]]:
    """Every word must appear in at least one of the columns."""
    parts, params = [], []
    for w in words:
        parts.append("(" + " OR ".join(f"lower({c}) LIKE ?" for c in cols) + ")")
        params += [f"%{w}%"] * len(cols)
    return " AND ".join(parts) or "0", params


def _snippet(text: str, words: list[str], n: int = 160) -> str:
    low = text.lower()
    pos = min((low.find(w) for w in words if w in low), default=0)
    start = max(0, pos - 40)
    out = text[start : start + n].replace("\n", " ")
    return ("…" if start else "") + out + ("…" if start + n < len(text) else "")


def _examples(s, q: str, words: list[str]) -> list[dict]:
    store = s.store
    found: dict[int, float] = {}
    if words:
        where, params = _like(["messages_json"], words)
        for r in store.q(
            f"SELECT id FROM training_examples WHERE status != 'rejected' AND {where} ORDER BY id DESC LIMIT ?",
            (*params, PER_GROUP),
        ):
            found[r["id"]] = 1.0
    rows = store.q(
        "SELECT id, vector FROM training_examples WHERE status != 'rejected' AND vector IS NOT NULL "
        "ORDER BY id DESC LIMIT ?",
        (EXAMPLE_SCAN,),
    )
    dim = getattr(s.retriever.embedder, "dim", None)
    rows = [r for r in rows if dim is None or len(r["vector"]) == 4 * dim]
    if rows:
        qv = np.asarray(s.retriever.embedder.embed([q], kind="query")[0], dtype=np.float32)
        mat = np.frombuffer(b"".join(r["vector"] for r in rows), dtype=np.float32).reshape(len(rows), -1)
        if mat.shape[1] == qv.shape[0]:
            sims = mat @ qv / (np.linalg.norm(mat, axis=1) * (np.linalg.norm(qv) or 1.0) + 1e-9)
            for i in np.argsort(-sims)[:PER_GROUP]:
                if sims[i] >= MIN_SIM:
                    rid = rows[int(i)]["id"]
                    found[rid] = max(found.get(rid, 0.0), float(sims[i]))
    ids = sorted(found, key=lambda i: -found[i])[:PER_GROUP]
    if not ids:
        return []
    by_id = {r["id"]: r for r in store.q(
        f"SELECT id, messages_json, status, topic, created_at FROM training_examples WHERE id IN ({','.join('?' * len(ids))})",
        ids,
    )}  # fmt: skip
    out = []
    for i in ids:
        r = by_id[i]
        msgs = json.loads(r["messages_json"])
        question = next((m["content"] for m in msgs if m["role"] == "user"), "")
        answer = next((m["content"] for m in msgs if m["role"] == "assistant"), "")
        out.append({"id": i, "title": question[:120], "text": _snippet(answer, words), "status": r["status"],
                    "date": r["created_at"][:10], "by": "word" if found[i] == 1.0 else "meaning"})  # fmt: skip
    return out


def search_everything(s, q: str) -> dict:
    q = q.strip()[:200]
    if not q:
        return {"query": q, "groups": {}}
    words = _words(q)
    store = s.store
    memories = s.retriever.search(q, kinds=("entry", "fact", "episode"), k=PER_GROUP * 2, include_secret=True)
    groups: dict[str, list[dict]] = {
        "entries": [
            {"id": m.id, "text": _snippet(m.text, words), "date": m.date} for m in memories if m.kind == "entry"
        ][:PER_GROUP],
        "memories": [
            {"id": m.id, "text": _snippet(m.text, words), "date": m.date} for m in memories if m.kind != "entry"
        ][:PER_GROUP],
    }
    if words:
        where, params = _like(["title", "why", "next_step"], words)
        groups["goals"] = [
            {"id": r["id"], "text": r["title"], "date": r["created_at"][:10], "status": r["status"]}
            for r in store.q(
                f"SELECT id, title, status, created_at FROM goals WHERE {where} ORDER BY id DESC LIMIT ?",
                (*params, PER_GROUP),
            )
        ]
        where, params = _like(["question", "chosen", "reason"], words)
        groups["decisions"] = [
            {"id": r["id"], "text": r["question"], "date": r["created_at"][:10]}
            for r in store.q(
                f"SELECT id, question, created_at FROM decisions WHERE {where} ORDER BY id DESC LIMIT ?",
                (*params, PER_GROUP),
            )
        ]
    groups["examples"] = _examples(s, q, words)
    from app.files.index import search_files

    groups["files"] = [
        {"id": f["id"], "title": f["name"], "text": f["snippet"], "path": f["path"], "doc_type": f["doc_type"]}
        for f in search_files(store, s.retriever.embedder, q, k=PER_GROUP)
    ]
    return {"query": q, "groups": {k: v for k, v in groups.items() if v}}
