"""Synthetic 'Alex Beispiel' dataset for Phase 4 tests: deterministic, EN+DE, no PII."""

import json
import subprocess
import sys
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from app.dataset import pii, synthetic
from app.dataset import snapshot as snap
from app.dataset.schema import LANGUAGES, TOPICS, TYPES


def test_deterministic_unique_and_well_formed():
    a, b = synthetic.examples(1200, seed=7), synthetic.examples(1200, seed=7)
    assert a == b and len(a) == 1200
    assert len({r["uid"] for r in a}) == 1200
    assert len({json.dumps(r["messages"]) for r in a}) == 1200
    for r in a:
        assert r["type"] in TYPES and r["topic"] in TOPICS and r["language"] in LANGUAGES
        assert [m["role"] for m in r["messages"]] == ["system", "user", "assistant"]
        assert r["messages"][0]["content"] == "You are Alex Beispiel. Speak as yourself."
    assert synthetic.examples(50, seed=1) != synthetic.examples(50, seed=2)


def test_mix_is_realistic():
    rows = synthetic.examples(1200)
    langs = Counter(r["language"] for r in rows)
    assert set(langs) == {"en", "de"} and min(langs.values()) > 400
    topics = Counter(r["topic"] for r in rows)
    assert max(topics.values()) / len(rows) < 0.40  # balanced
    evals = sum(r["split"] == "eval" for r in rows)
    assert 80 <= evals <= 160
    assert 100 <= sum(r["generator"] == "claude" for r in rows) <= 260  # to test the exclusion
    assert any(r["type"] == "correction" for r in rows) and any(r["edited"] for r in rows)


def test_no_pii_findings():
    for r in synthetic.examples(1200):
        assert not [f for f in pii.scan_messages(r["messages"]) if f["kind"] in pii.BLOCKING]


def test_seed_store_then_freeze(unlocked):
    _, state, _ = unlocked
    store = state.session.store
    assert synthetic.seed_store(store, 300) == 300
    m = snap.freeze(store)["manifest"]
    assert m["counts"]["approved_examples"] == 300
    assert m["counts"]["eval_examples"] >= 30  # topped up to 10%
    assert set(m["counts"]["by_language"]) == {"en", "de"}


def test_cli_runs_standalone_with_stdlib_only(tmp_path):
    script = Path(synthetic.__file__)
    out = subprocess.run(
        [sys.executable, "-I", str(script), "--out", str(tmp_path), "--n", "200"],
        capture_output=True, text=True, check=True, cwd=tmp_path,
    )  # fmt: skip
    files = json.loads(out.stdout)
    train = (tmp_path / "train.jsonl").read_text().splitlines()
    evals = (tmp_path / "eval.jsonl").read_text().splitlines()
    assert files == {"train.jsonl": len(train), "eval.jsonl": len(evals)}
    assert not set(evals) & set(train)  # eval never in train
    assert json.loads((tmp_path / "manifest.json").read_text())["synthetic"] is True


def test_profile_entries_deterministic_and_clean():
    from app.dataset import synthetic_profile as sp

    end = datetime(2026, 12, 1, tzinfo=UTC)
    a, b = sp.entries(500, seed=3, end=end), sp.entries(500, seed=3, end=end)
    assert a == b and len(a) == 500
    assert {e["kind"] for e in a} <= {"text", "voice", "checkin", "reflection"}
    assert any(e["sensitivity"] == "secret" for e in sp.entries(2000))
    assert len({e["text"] for e in a}) > 450  # varied text, not copies
    assert a == sorted(a, key=lambda e: e["created_at"])
    for e in a:
        assert not pii.blocking(pii.scan(e["text"]))


def test_seed_profile_small(unlocked):
    from app.dataset.synthetic_profile import seed_profile

    client, state, _ = unlocked
    counts = seed_profile(state.session.store, state.session.retriever, entries_n=200, examples_n=100)
    assert counts["entries"] == 200 and counts["examples"] == 100
    assert len(client.get("/api/entries").json()) == 200
    hits = client.get("/api/search", params={"q": "Bruno"}).json()["results"]
    assert hits  # FTS + vectors were filled
    stats = client.get("/api/dataset/stats").json()
    assert stats
