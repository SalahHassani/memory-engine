"""Near-duplicate entries (Phase 4 spec 4): the same thought captured twice is merged, but
only with my OK, and a merge can be undone.

Found locally: entries within WINDOW_DAYS of each other whose texts are the same after
normalising, or whose embeddings are at least SIMILARITY alike.
"""

from __future__ import annotations

import json
import re
from datetime import datetime

import numpy as np

from app.db.store import now_iso

SIMILARITY = 0.93
WINDOW_DAYS = 7
SCAN_LAST = 3000  # only recent entries are compared (keeps this fast at 10k+ entries)


def _norm(t: str) -> str:
    return re.sub(r"[^\wäöüß]+", " ", t.lower()).strip()


def _day(iso: str) -> float:
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() / 86400
    except ValueError:
        return 0.0


def find(store, limit: int = 20) -> list[dict]:
    rows = store.q(
        "SELECT e.id, e.created_at, e.kind, e.text, m.vector FROM entries e "
        "LEFT JOIN embeddings m ON m.owner_kind='entry' AND m.owner_id=e.id "
        "WHERE length(trim(e.text)) > 0 AND e.sensitivity != 'secret' ORDER BY e.id DESC LIMIT ?",
        (SCAN_LAST,),
    )
    if len(rows) < 2:
        return []
    dismissed = {(r["a_id"], r["b_id"]) for r in store.q("SELECT a_id, b_id FROM duplicate_dismissed")}
    days = np.array([_day(r["created_at"]) for r in rows])
    pairs: dict[tuple[int, int], float] = {}
    by_text: dict[str, int] = {}
    for i, r in enumerate(rows):
        key = _norm(r["text"])
        if key in by_text and abs(days[by_text[key]] - days[i]) <= WINDOW_DAYS:
            j = by_text[key]
            pairs[(min(rows[i]["id"], rows[j]["id"]), max(rows[i]["id"], rows[j]["id"]))] = 1.0
        by_text.setdefault(key, i)
    with_vec = [i for i, r in enumerate(rows) if r["vector"] is not None]
    if len(with_vec) >= 2:
        mat = np.stack([np.frombuffer(rows[i]["vector"], dtype=np.float32) for i in with_vec])
        mat = (mat / np.maximum(np.linalg.norm(mat, axis=1, keepdims=True), 1e-9)).astype(np.float32)
        sims = mat @ mat.T
        close = np.abs(days[with_vec][:, None] - days[with_vec][None, :]) <= WINDOW_DAYS
        hits = np.argwhere(np.triu((sims >= SIMILARITY) & close, k=1))
        for a, b in hits[:500]:
            ia, ib = rows[with_vec[a]]["id"], rows[with_vec[b]]["id"]
            key2 = (min(ia, ib), max(ia, ib))
            pairs[key2] = max(pairs.get(key2, 0.0), float(sims[a, b]))
    by_id = {r["id"]: r for r in rows}
    out = []
    for (a, b), sim in sorted(pairs.items(), key=lambda kv: -kv[1]):
        if (a, b) in dismissed:
            continue
        out.append(
            {
                "a": {k: by_id[a][k] for k in ("id", "created_at", "kind", "text")},
                "b": {k: by_id[b][k] for k in ("id", "created_at", "kind", "text")},
                "similarity": round(sim, 3),
            }
        )
        if len(out) >= limit:
            break
    return out


def dismiss(store, a: int, b: int) -> None:
    store.x(
        "INSERT OR IGNORE INTO duplicate_dismissed (a_id, b_id, created_at) VALUES (?,?,?)",
        (min(a, b), max(a, b), now_iso()),
    )


def merge(store, keep_id: int, remove_id: int) -> dict:
    """Keep one entry. Its text becomes the longer one, or both joined when neither contains
    the other. The removed entry is saved so the merge can be undone."""
    keep, rem = store.get_entry(keep_id), store.get_entry(remove_id)
    if not keep or not rem or keep_id == remove_id:
        raise LookupError("entry")
    k, r = keep["text"].strip(), rem["text"].strip()
    if _norm(r) in _norm(k):
        text = k
    elif _norm(k) in _norm(r):
        text = r
    else:
        text = f"{k}\n\n{r}"
    raw = store.one("SELECT * FROM entries WHERE id=?", (remove_id,))
    mid = store.x(
        "INSERT INTO entry_merges (kept_id, removed_id, kept_text_before, removed_json, created_at) VALUES (?,?,?,?,?)",
        (keep_id, remove_id, keep["text"], json.dumps(raw, ensure_ascii=False), now_iso()),
    )
    store.x(
        "UPDATE entry_tags SET entry_id=? WHERE entry_id=? AND NOT EXISTS (SELECT 1 FROM entry_tags t2 "
        "WHERE t2.entry_id=? AND t2.kind=entry_tags.kind AND t2.value=entry_tags.value)",
        (keep_id, remove_id, keep_id),
    )
    if text != keep["text"]:
        store.update_entry(keep_id, actor="user", text=text)
    store.delete_entry(remove_id)
    store.audit("entry.merge", f"entry:{keep_id}", {"removed": remove_id, "merge": mid})
    return {"merge_id": mid, "kept": store.get_entry(keep_id)}


def undo(store, merge_id: int) -> dict:
    m = store.one("SELECT * FROM entry_merges WHERE id=?", (merge_id,))
    if not m:
        raise LookupError(merge_id)
    if m["undone_at"]:
        raise ValueError("already undone")
    raw = json.loads(m["removed_json"])
    cols = [c for c in raw if c != "id"]
    store.x(
        f"INSERT INTO entries (id, {', '.join(cols)}) VALUES (?, {', '.join('?' * len(cols))})",
        (raw["id"], *[raw[c] for c in cols]),
    )
    store.update_entry(m["kept_id"], actor="user", text=m["kept_text_before"])
    store.x("UPDATE entry_merges SET undone_at=? WHERE id=?", (now_iso(), merge_id))
    store.audit("entry.merge_undo", f"entry:{m['kept_id']}", {"restored": raw["id"]})
    return {"restored": raw["id"], "kept": m["kept_id"]}
