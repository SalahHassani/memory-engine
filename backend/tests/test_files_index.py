"""Phase 5 step 2: file index, incremental refresh, hybrid search, chat context."""

from __future__ import annotations

import os

import pytest

from app.files.index import chunk_text, file_memories, index_all, search_files
from app.memory.embeddings import HashEmbedder
from tests import docfixtures as d


@pytest.fixture
def docs(tmp_path):
    root = tmp_path / "home" / "Documents"
    (root / "Wohnen").mkdir(parents=True)
    (root / "Wohnen" / "mietvertrag.pdf").write_bytes(d.pdf(d.MIETVERTRAG))
    (root / "finanzamt_brief.docx").write_bytes(d.docx(d.FINANZAMT))
    (root / "einkauf.md").write_text("Milch, Brot, Tomaten")
    return root


def add(store, root):
    store.x("INSERT INTO watched_folders (path, added_at) VALUES (?, '2026-01-01')", (str(root),))


def test_chunking_keeps_pages():
    chunks = chunk_text("page one text\fpage two " + "x" * 2000)
    assert chunks[0] == (1, "page one text") and all(p == 2 for p, _ in chunks[1:])


def test_index_search_incremental_and_removal(unlocked, docs, monkeypatch):
    _, state, _ = unlocked
    store, emb = state.session.store, HashEmbedder(384)
    add(store, docs)
    assert index_all(store, emb)["indexed"] == 3
    hits = search_files(store, emb, "Kaltmiete Mietvertrag")
    assert hits and hits[0]["name"] == "mietvertrag.pdf" and "780" in hits[0]["snippet"]

    calls = []
    import app.files.index as idx

    real = idx.extract_isolated
    monkeypatch.setattr(idx, "extract_isolated", lambda n, b: calls.append(n) or real(n, b))
    assert index_all(store, emb)["skipped"] == 3 and calls == []  # unchanged: not re-read
    f = docs / "einkauf.md"
    st = f.stat()
    os.utime(f, (st.st_atime, st.st_mtime + 10))  # touched, same content
    assert index_all(store, emb)["touched"] == 1 and calls == []
    f.write_text("Milch, Brot, Kaffee")
    assert index_all(store, emb)["indexed"] == 1 and calls == ["einkauf.md"]
    f.unlink()
    assert index_all(store, emb)["removed"] == 1


def test_secret_files_never_in_chat_context(unlocked, docs):
    _, state, _ = unlocked
    store, emb = state.session.store, HashEmbedder(384)
    add(store, docs)
    index_all(store, emb)
    assert any(m["id"].startswith("file:") for m in file_memories(store, emb, "Mietvertrag Kaltmiete"))
    store.x("UPDATE files SET sensitivity='secret'")
    assert file_memories(store, emb, "Mietvertrag Kaltmiete") == []
    mem = file_memories  # contents never appear in chat context
    store.x("UPDATE files SET sensitivity='normal'")
    assert all("780" not in m["text"] for m in mem(store, emb, "Mietvertrag Kaltmiete"))


def test_api_folder_add_indexes_and_search(unlocked, docs, monkeypatch):
    c, state, _ = unlocked
    from pathlib import Path

    monkeypatch.setattr(Path, "home", lambda: docs.parent)
    assert c.post("/api/files/folders", json={"path": str(docs)}).status_code == 200  # inline job indexes
    assert c.get("/api/files/stats").json()["total"] == 3
    r = c.get("/api/files/search", params={"q": "Belege Finanzamt"}).json()["results"]
    assert r[0]["name"] == "finanzamt_brief.docx"
    groups = c.get("/api/search/all", params={"q": "Mietvertrag"}).json()["groups"]
    assert groups["files"][0]["title"] == "mietvertrag.pdf"
