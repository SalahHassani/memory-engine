"""File index (Phase 5 step 2): incremental indexing and hybrid search.

Indexing walks the watched folders, skips files whose size and mtime are unchanged,
re-reads changed ones (a content hash avoids re-extracting a file that was only touched),
splits the text into chunks, and stores chunk vectors (local embeddings) plus an FTS5
word index, all inside the encrypted database. Deleted files leave the index."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import numpy as np

from app.db.store import now_iso
from app.files.extract import ExtractError, extract_isolated
from app.files.folders import scan

CHUNK_CHARS = 900
MAX_CHUNKS = 400  # per file (~360k chars); the rest of a huge file is not searchable
RRF_K = 60


def chunk_text(text: str) -> list[tuple[int | None, str]]:
    """(page, chunk) pairs. Pages are separated by form feeds; paragraphs are kept together."""
    out: list[tuple[int | None, str]] = []
    pages = text.split("\f") if "\f" in text else [text]
    for pno, page in enumerate(pages, start=1):
        buf = ""
        for para in re.split(r"\n\s*\n|\n", page):
            para = para.strip()
            if not para:
                continue
            if len(buf) + len(para) + 1 > CHUNK_CHARS and buf:
                out.append((pno if len(pages) > 1 else None, buf))
                buf = ""
            while len(para) > CHUNK_CHARS:
                out.append((pno if len(pages) > 1 else None, para[:CHUNK_CHARS]))
                para = para[CHUNK_CHARS - 100 :]
            buf = f"{buf}\n{para}".strip()
        if buf:
            out.append((pno if len(pages) > 1 else None, buf))
    return out[:MAX_CHUNKS]


def _hash(data: bytes) -> str:
    return hashlib.blake2b(data, digest_size=20).hexdigest()


def index_one(store, embedder, folder_id: int, path: Path, size: int, mtime: float) -> str:
    """Index or refresh one file. Returns 'skipped' | 'touched' | 'indexed' | 'error'."""
    row = store.one("SELECT id, size, mtime, hash, status FROM files WHERE path=?", (str(path),))
    if row and row["size"] == size and abs(row["mtime"] - mtime) < 1e-6 and row["status"] != "new":
        return "skipped"
    try:
        data = path.read_bytes()
    except OSError:
        return "error"
    digest = _hash(data)
    if row and row["hash"] == digest and row["status"] == "indexed":
        store.x("UPDATE files SET size=?, mtime=? WHERE id=?", (size, mtime, row["id"]))
        return "touched"
    if row:
        fid = row["id"]
        store.x("DELETE FROM file_chunks WHERE file_id=?", (fid,))
        store.x(
            "UPDATE files SET size=?, mtime=?, hash=?, status='new', error=NULL, understood_at=NULL WHERE id=?",
            (size, mtime, digest, fid),
        )
    else:
        fid = store.x(
            "INSERT INTO files (folder_id, path, name, ext, size, mtime, hash) VALUES (?,?,?,?,?,?,?)",
            (folder_id, str(path), path.name, path.suffix.lower(), size, mtime, digest),
        )
    try:
        out = extract_isolated(path.name, data)
    except ExtractError as exc:
        store.x("UPDATE files SET status='error', error=?, indexed_at=? WHERE id=?", (str(exc)[:300], now_iso(), fid))
        return "error"
    text = out.get("text") or ""
    chunks = chunk_text(f"{path.stem.replace('_', ' ')}\n{text}")
    vecs = embedder.embed([c for _, c in chunks]) if chunks else []
    with store.lock:
        for i, ((page, c), v) in enumerate(zip(chunks, vecs, strict=False)):
            store.conn.execute(
                "INSERT INTO file_chunks (file_id, seq, page, text, vector) VALUES (?,?,?,?,?)",
                (fid, i, page, c, np.asarray(v, dtype=np.float32).tobytes()),
            )
    status = "needs_ocr" if out.get("needs_ocr") and len(text) < 20 else "indexed"
    store.x(
        "UPDATE files SET status=?, title=?, pages=?, indexed_at=? WHERE id=?",
        (status, (out.get("title") or "")[:300], out.get("pages"), now_iso(), fid),
    )
    return "indexed"


def index_all(store, embedder, ctx=None) -> dict[str, int]:
    """Incremental pass over every folder with 'read contents' on."""
    counts = {"skipped": 0, "touched": 0, "indexed": 0, "error": 0, "removed": 0}
    folders = store.q("SELECT id, path FROM watched_folders WHERE index_content=1")
    seen: set[str] = set()
    found = []
    for f in folders:
        for item in scan(Path(f["path"])):
            found.append((f["id"], item))
    for n, (folder_id, item) in enumerate(found, start=1):
        if ctx is not None:
            ctx.check_cancelled()
            if n % 20 == 0:
                ctx.progress(n / max(1, len(found)), f"{n}/{len(found)} files")
        seen.add(str(item.path))
        counts[index_one(store, embedder, folder_id, item.path, item.size, item.mtime)] += 1
    for r in store.q("SELECT id, path FROM files"):  # deleted, excluded, or folder no longer read
        if r["path"] not in seen:
            store.x("DELETE FROM files WHERE id=?", (r["id"],))
            counts["removed"] += 1
    return counts


def _fts_query(q: str) -> str:
    words = re.findall(r"[\wäöüßÄÖÜ]+", q)[:8]
    return " OR ".join(f'"{w}"' for w in words if len(w) >= 2)


def search_files(store, embedder, q: str, k: int = 10, include_secret: bool = True) -> list[dict[str, Any]]:
    """Hybrid search: word matches (FTS5 bm25) and meaning (vectors), fused by rank."""
    q = q.strip()[:300]
    if not q or not store.one("SELECT 1 FROM files LIMIT 1"):
        return []
    sens = "" if include_secret else " AND f.sensitivity != 'secret'"
    ranks: dict[int, float] = {}
    best_chunk: dict[int, tuple[float, dict]] = {}
    fq = _fts_query(q)
    if fq:
        rows = store.q(
            "SELECT c.id, c.file_id, c.text, c.page, bm25(file_fts) AS s FROM file_fts "
            f"JOIN file_chunks c ON c.id = file_fts.rowid JOIN files f ON f.id = c.file_id "
            f"WHERE file_fts MATCH ?{sens} ORDER BY s LIMIT 60",
            (fq,),
        )
        for rank, r in enumerate(rows):
            ranks[r["file_id"]] = ranks.get(r["file_id"], 0.0) + 1.0 / (RRF_K + rank)
            best_chunk.setdefault(r["file_id"], (0.0, r))
    rows = store.q(
        f"SELECT c.id, c.file_id, c.text, c.page, c.vector FROM file_chunks c JOIN files f ON f.id = c.file_id "
        f"WHERE c.vector IS NOT NULL{sens}"
    )
    dim = getattr(embedder, "dim", None)
    rows = [r for r in rows if dim is None or len(r["vector"]) == 4 * dim]
    if rows:
        qv = np.asarray(embedder.embed([q], kind="query")[0], dtype=np.float32)
        mat = np.frombuffer(b"".join(r["vector"] for r in rows), dtype=np.float32).reshape(len(rows), -1)
        sims = mat @ qv / (np.linalg.norm(mat, axis=1) * (np.linalg.norm(qv) or 1.0) + 1e-9)
        order = np.argsort(-sims)[:60]
        rank = 0
        seen_files: set[int] = set()
        for i in order:
            r = rows[int(i)]
            if sims[i] < 0.2 or r["file_id"] in seen_files:
                continue
            seen_files.add(r["file_id"])
            ranks[r["file_id"]] = ranks.get(r["file_id"], 0.0) + 1.0 / (RRF_K + rank)
            rank += 1
            if r["file_id"] not in best_chunk or best_chunk[r["file_id"]][0] < float(sims[i]):
                best_chunk[r["file_id"]] = (float(sims[i]), r)
    ids = sorted(ranks, key=lambda i: -ranks[i])[:k]
    if not ids:
        return []
    meta = {
        r["id"]: r
        for r in store.q(
            f"SELECT id, path, name, ext, title, doc_type, summary, sensitivity, mtime, pages, status FROM files "
            f"WHERE id IN ({','.join('?' * len(ids))})",
            ids,
        )
    }
    out = []
    for i in ids:
        m, c = meta[i], best_chunk[i][1]
        out.append({**m, "score": round(ranks[i], 4), "snippet": c["text"][:240], "page": c["page"]})
    return out


def file_memories(store, embedder, message: str, k: int = 3) -> list[dict]:
    """Chat context: where matching files are (name, type, folder, date), never their
    contents and never secret files. Content questions go through /api/files/ask."""
    from datetime import datetime

    out = []
    for f in search_files(store, embedder, message, k=k, include_secret=False):
        if f["score"] < 1.5 / (RRF_K + 1):  # needs both a word and a meaning match, or a top hit
            continue
        when = datetime.fromtimestamp(f["mtime"]).date().isoformat()
        folder = str(Path(f["path"]).parent).replace(str(Path.home()), "~")
        kind = f["doc_type"] if f["doc_type"] != "other" else f["ext"].lstrip(".")
        out.append({
            "id": f"file:{f['id']}", "kind": "file", "date": when, "confirmed": True, "source_entry_id": None,
            "text": f'File "{f["name"]}" ({kind}) in {folder}',
        })  # fmt: skip
    return out
