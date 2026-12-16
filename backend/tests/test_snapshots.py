"""Snapshots and export (Phase 2 step 8). Synthetic data only ("Alex Beispiel")."""

import io
import json
import stat
import zipfile

import pytest

from app.dataset import review
from app.dataset import snapshot as snap
from app.tools import open_export
from tests.conftest import FAST_KDF, PASS

SYS = {"role": "system", "content": "You are Alex Beispiel. Speak as yourself."}


@pytest.fixture
def alex(unlocked):
    client, state, config = unlocked
    s = state.session
    s.store.set_settings({"user_name": "Alex Beispiel", "extract_on_save": False})
    return client, s, config


def add(s, i, **kw):
    tid = s.store.add_training_example(
        [SYS, {"role": "user", "content": f"What do you think about topic {i}?"},
         {"role": "assistant", "content": f"My real answer number {i}: it depends on the day."}],
        "opinion", None, topic=kw.pop("topic", "work"), language=kw.pop("language", "en"), **kw,
    )  # fmt: skip
    return tid


def approve_n(s, n, start=0, **kw):
    ids = [add(s, i, **kw) for i in range(start, start + n)]
    for tid in ids:
        review.approve(s.store, tid)
    return ids


def lines(text):
    return [json.loads(x) for x in text.splitlines() if x.strip()]


def stored(s, sid):
    return s.store.one("SELECT * FROM dataset_snapshots WHERE id=?", (sid,))


def test_eval_examples_are_never_in_train_jsonl(alex):
    _, s, _ = alex
    approve_n(s, 40)
    snapshot = snap.freeze(s.store)
    row = stored(s, snapshot["id"])
    train = [json.dumps(x, sort_keys=True) for x in lines(row["train_jsonl"])]
    evals = [json.dumps(x, sort_keys=True) for x in lines(row["eval_jsonl"])]
    assert len(evals) == 4 and len(train) == 36
    assert not set(train) & set(evals)
    for x in lines(row["train_jsonl"]) + lines(row["eval_jsonl"]):
        assert [m["role"] for m in x["messages"]] == ["system", "user", "assistant"]
        assert set(x) == {"messages"}


def test_only_approved_examples_and_edited_ones_weigh_double(alex):
    _, s, _ = alex
    ids = approve_n(s, 10)
    add(s, 99)  # pending: not in the snapshot
    rejected = add(s, 98)
    review.reject(s.store, rejected)
    train_ids = [
        r["id"] for r in s.store.q("SELECT id FROM training_examples WHERE split='train' AND status='approved'")
    ]
    review.edit(s.store, s.retriever.embedder, train_ids[0], None, "An answer I fixed myself, in my own words.")
    snapshot = snap.freeze(s.store)
    m = snapshot["manifest"]
    assert m["counts"]["approved_examples"] == 10
    assert m["counts"]["edited"] == 1
    train = lines(stored(s, snapshot["id"])["train_jsonl"])
    fixed = [x for x in train if "fixed myself" in x["messages"][-1]["content"]]
    assert len(fixed) == snap.EDITED_WEIGHT
    assert m["files"]["train.jsonl"] == m["counts"]["train_examples"] + 1
    assert not any("number 99" in x["messages"][-1]["content"] for x in train)
    assert len(ids) == 10


def test_manifest_counts_version_and_hash(alex):
    _, s, _ = alex
    approve_n(s, 6, topic="family", language="de", generator="claude")
    approve_n(s, 4, start=10, topic="work")
    first = snap.freeze(s.store, note="first try")
    m = first["manifest"]
    assert first["version"].startswith("ds-") and first["version"].endswith("-v1")
    assert m["counts"]["by_topic"] == {"family": 6, "work": 4}
    assert m["counts"]["by_language"] == {"de": 6, "en": 4}
    assert m["generator_mix"] == {"claude": 6, "local": 4}
    assert m["date_range"]["from"] <= m["date_range"]["to"]
    assert m["eval_never_in_train"] is True and m["note"] == "first try"
    row = stored(s, first["id"])
    import hashlib

    assert m["sha256"] == hashlib.sha256(row["train_jsonl"].encode() + b"\x00" + row["eval_jsonl"].encode()).hexdigest()
    with pytest.raises(snap.ExportError, match="Nothing changed"):
        snap.freeze(s.store)
    approve_n(s, 1, start=50)
    assert snap.freeze(s.store)["version"].endswith("-v2")
    assert [x["version"][-2:] for x in snap.list_snapshots(s.store)] == ["v2", "v1"]


def test_a_snapshot_stays_frozen_when_examples_change(alex):
    _, s, _ = alex
    ids = approve_n(s, 5)
    first = snap.freeze(s.store)
    before = stored(s, first["id"])["train_jsonl"]
    for tid in ids:
        review.reject(s.store, tid)
    assert stored(s, first["id"])["train_jsonl"] == before


def test_freeze_needs_approved_examples(alex):
    client, s, _ = alex
    add(s, 1)
    r = client.post("/api/dataset/snapshots", json={})
    assert r.status_code == 409


def test_export_is_encrypted_by_default_and_opens_with_the_passphrase(alex, monkeypatch, tmp_path):
    client, s, config = alex
    approve_n(s, 12)
    sid = client.post("/api/dataset/snapshots", json={}).json()["id"]
    r = client.post(f"/api/dataset/snapshots/{sid}/export", json={"passphrase": PASS})
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["encrypted"] is True and out["path"].endswith(".meexport")
    path = config.export_dir / f"{out['version']}.meexport"
    assert str(path) == out["path"]
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    blob = path.read_bytes()
    assert blob.startswith(snap.MAGIC)
    assert b"Alex Beispiel" not in blob and b"messages" not in blob  # nothing readable
    with zipfile.ZipFile(io.BytesIO(snap.decrypt_archive(blob, PASS))) as zf:
        assert sorted(zf.namelist()) == ["eval.jsonl", "manifest.json", "train.jsonl"]
        assert json.loads(zf.read("manifest.json"))["version"] == out["version"]
    with pytest.raises(snap.ExportError):
        snap.decrypt_archive(blob, "not my passphrase")
    # the CLI writes only the three known files
    monkeypatch.setattr(open_export.getpass, "getpass", lambda prompt="": PASS)
    dest = tmp_path / "opened"
    assert open_export.main([str(path), str(dest)]) == 0
    assert sorted(p.name for p in dest.iterdir()) == ["eval.jsonl", "manifest.json", "train.jsonl"]


def test_encrypted_export_rejects_a_wrong_passphrase(alex):
    client, s, config = alex
    approve_n(s, 3)
    sid = client.post("/api/dataset/snapshots", json={}).json()["id"]
    assert client.post(f"/api/dataset/snapshots/{sid}/export", json={}).status_code == 401
    r = client.post(f"/api/dataset/snapshots/{sid}/export", json={"passphrase": "guess"})
    assert r.status_code == 401
    assert not config.export_dir.exists() or not any(config.export_dir.iterdir())


def test_plain_export_requires_confirmation(alex):
    client, s, config = alex
    approve_n(s, 3)
    sid = client.post("/api/dataset/snapshots", json={}).json()["id"]
    r = client.post(f"/api/dataset/snapshots/{sid}/export", json={"encrypted": False})
    assert r.status_code == 409 and "personal data" in r.json()["detail"]
    assert not config.export_dir.exists() or not any(config.export_dir.iterdir())
    with pytest.raises(snap.ExportError):
        snap.export(s.store, config, sid, passphrase=None)
    r = client.post(f"/api/dataset/snapshots/{sid}/export", json={"encrypted": False, "confirm_plain": True})
    assert r.status_code == 200 and r.json()["encrypted"] is False
    folder = config.export_dir / r.json()["version"]
    assert sorted(p.name for p in folder.iterdir()) == ["eval.jsonl", "manifest.json", "train.jsonl"]
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in folder.iterdir())
    actions = [r["action"] for r in s.store.q("SELECT action FROM audit_log")]
    assert "dataset.export" in actions


def test_default_export_dir_is_outside_the_repo(monkeypatch):
    from pathlib import Path

    from app.config import load_config

    monkeypatch.delenv("MEMORY_ENGINE_HOME", raising=False)
    export_dir = load_config().export_dir
    repo = Path(__file__).resolve().parents[2]
    assert export_dir == Path.home() / ".memory-engine" / "exports"
    assert repo not in export_dir.parents


def test_encrypt_roundtrip_with_fast_kdf():
    blob = snap.encrypt_archive(b"hello", "pw", FAST_KDF)
    assert snap.decrypt_archive(blob, "pw") == b"hello"
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(snap.ExportError):
        snap.decrypt_archive(tampered, "pw")


def test_pii_scanner_blocks_freeze_and_export(alex):
    client, s, config = alex
    approve_n(s, 3)
    leaky = add(s, 7)
    s.store.x(
        "UPDATE training_examples SET status='approved', messages_json=? WHERE id=?",
        (json.dumps([SYS, {"role": "user", "content": "Bank?"},
                     {"role": "assistant", "content": "Pay to DE89 3704 0044 0532 0130 00 please"}]), leaky),
    )  # fmt: skip
    r = client.post("/api/dataset/snapshots", json={})
    assert r.status_code == 409 and "iban" in r.json()["detail"] and f"#{leaky}" in r.json()["detail"]
    assert snap.list_snapshots(s.store) == []
    # a version stored before the check (or tampered with) is still blocked at export
    s.store.x("UPDATE training_examples SET status='rejected' WHERE id=?", (leaky,))
    sid = snap.freeze(s.store)["id"]
    s.store.x("UPDATE dataset_snapshots SET train_jsonl=train_jsonl || ? WHERE id=?",
              (json.dumps({"messages": [{"role": "assistant", "content": "key sk-ant-api03-abcdefghijklmnopqrstuvwxyz0123"}]}) + "\n", sid))  # fmt: skip
    r = client.post(f"/api/dataset/snapshots/{sid}/export", json={"encrypted": False, "confirm_plain": True})
    assert r.status_code == 409 and "secret" in r.json()["detail"]
    assert not config.export_dir.exists() or not any(config.export_dir.iterdir())
