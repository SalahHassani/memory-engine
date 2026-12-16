"""Phase 5 step 3: document types, sensitivity, key dates, Coming up."""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace

import pytest

from app.ai.client import AIResult
from app.files.index import index_all
from app.files.understand import classify, coming_up, find_dates, understand_pending
from app.memory.embeddings import HashEmbedder
from tests import docfixtures as d

TODAY = date(2026, 12, 17)


def test_classify_german_documents():
    assert classify("mietvertrag.pdf", d.MIETVERTRAG) == "contract"
    assert classify("scan_001.pdf", d.AUFENTHALT) == "id_residence"
    assert classify("brief.docx", d.FINANZAMT) == "tax"
    assert classify("einkauf.md", "Milch, Brot") == "other"


def test_key_dates_need_a_cue_and_must_be_ahead():
    assert find_dates(d.AUFENTHALT, TODAY) == [{"kind": "expiry", "date": "2027-09-15"}]
    assert find_dates(d.FINANZAMT, TODAY) == [{"kind": "deadline", "date": "2027-03-15"}]
    assert find_dates(d.MIETVERTRAG, TODAY) == []  # Mietbeginn 01.04.2026: past and no cue
    assert find_dates("Die Rechnung ist fällig am 3. Januar 2027.", TODAY) == [
        {"kind": "payment", "date": "2027-01-03"}
    ]


class Router:
    def __init__(self, backend, ready=True):
        self.backend, self.ready, self.calls = backend, ready, []

    def backend_for(self, task):
        return self.backend

    def local_ready(self):
        return self.ready

    def complete(self, **kw):
        self.calls.append(kw)
        return AIResult(text="", data={"summary": "A letter.", "dates": []})


@pytest.fixture
def indexed(unlocked, tmp_path):
    _, state, _ = unlocked
    store = state.session.store
    root = tmp_path / "home" / "Documents"
    root.mkdir(parents=True)
    (root / "aufenthalt.pdf").write_bytes(d.pdf(d.AUFENTHALT))
    (root / "finanzamt.docx").write_bytes(d.docx(d.FINANZAMT))
    store.x("INSERT INTO watched_folders (path, added_at) VALUES (?, '2026-01-01')", (str(root),))
    index_all(store, HashEmbedder(384))
    return store


def test_secret_documents_never_go_to_claude(indexed):
    r = Router("claude")
    understand_pending(indexed, r)
    sent = " ".join(c["messages"][0]["content"] for c in r.calls)
    assert len(r.calls) == 1 and "Belege" in sent and "Aufenthaltstitel" not in sent
    rows = {x["name"]: x for x in indexed.q("SELECT name, doc_type, sensitivity, summary FROM files")}
    assert rows["aufenthalt.pdf"]["sensitivity"] == "secret" and rows["aufenthalt.pdf"]["summary"] == ""
    assert rows["finanzamt.docx"]["summary"] == "A letter."


def test_no_model_call_when_local_model_is_off(indexed):
    r = Router("local", ready=False)
    understand_pending(indexed, r)
    assert r.calls == []
    assert indexed.one("SELECT COUNT(*) c FROM doc_dates")["c"] >= 1  # rules still find dates


def test_dates_are_suggested_until_confirmed(unlocked, indexed):
    c, _, _ = unlocked
    understand_pending(indexed, SimpleNamespace(backend_for=lambda t: "local", local_ready=lambda: False))
    up = c.get("/api/files/coming-up").json()
    assert up["confirmed"] == [] and {x["kind"] for x in up["suggested"]} >= {"deadline"}
    did = next(x["id"] for x in up["suggested"] if x["kind"] == "deadline")
    assert c.patch(f"/api/files/dates/{did}", json={"status": "confirmed"}).status_code == 200
    soon = coming_up(indexed, days=120, today=date(2027, 2, 13))
    assert soon["confirmed"][0]["days_left"] == 30 and soon["confirmed"][0]["remind"]
