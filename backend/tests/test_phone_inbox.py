"""Phone inbox via Syncthing (Phase 4 spec 2.2, 8, 14)."""

import os
import time

from app.capture import inbox, phone
from tests.conftest import PASS


def _age(p, seconds):
    t = time.time() - seconds
    os.utime(p, (t, t))


def _lock(client):
    client.post("/api/auth/lock")
    client.cookies.clear()


def _unlock(client):
    r = client.post("/api/auth/unlock", json={"passphrase": PASS})
    client.headers["X-CSRF-Token"] = r.json()["csrf"]


def test_imports_encrypts_then_deletes_originals(unlocked):
    client, state, config = unlocked
    _lock(client)
    d = phone.phone_dir(config.home)
    d.mkdir(parents=True, exist_ok=True)
    (d / ".stfolder").mkdir()
    note = d / "Notes" / "tram idea.txt"
    note.parent.mkdir()
    note.write_text("Bike bell that sounds like a cat.\n", encoding="utf-8")
    memo = d / "Voice 012.m4a"
    memo.write_bytes(b"\0\0\0 ftypM4A fake audio" * 20)
    for p in (note, memo):
        _age(p, 60)

    res = phone.scan(config.home)
    assert res == {"imported": 2, "skipped": 0}
    assert not note.exists() and not memo.exists()  # originals removed -> Syncthing deletes them on the phone
    assert note.parent.is_dir() and (d / ".stfolder").is_dir()  # folders the phone app made stay
    sealed = inbox.pending_files(config.home)
    assert len(sealed) == 2
    assert all(b"Bike bell" not in p.read_bytes() and b"fake audio" not in p.read_bytes() for p in sealed)

    _unlock(client)
    store = state.session.store
    assert {r["source"] for r in store.q("SELECT source FROM inbox")} == {"phone"}
    texts = [e["text"] for e in store.list_entries()]
    assert "Bike bell that sounds like a cat." in texts
    assert any(e["kind"] == "voice" for e in store.list_entries())


def test_ignores_partial_and_syncthing_files(unlocked):
    _, _, config = unlocked
    d = phone.phone_dir(config.home)
    d.mkdir(parents=True, exist_ok=True)
    tmp = d / ".syncthing.Voice 013.m4a.tmp"
    tmp.write_bytes(b"half a file")
    win_tmp = d / "~syncthing~Voice 014.m4a.tmp"
    win_tmp.write_bytes(b"half a file")
    fresh = d / "just synced.txt"
    fresh.write_text("still arriving")  # mtime = now: not settled yet
    versions = d / ".stversions" / "old.txt"
    versions.parent.mkdir()
    versions.write_text("old version")
    for p in (tmp, win_tmp, versions):
        _age(p, 60)
    assert phone.scan(config.home) == {"imported": 0, "skipped": 0}
    assert tmp.exists() and win_tmp.exists() and fresh.exists() and versions.exists()
    _age(fresh, 60)
    assert phone.scan(config.home)["imported"] == 1 and not fresh.exists()


def test_unknown_files_stay_and_old_ones_are_warned_about(unlocked):
    client, _, config = unlocked
    d = phone.phone_dir(config.home)
    d.mkdir(parents=True, exist_ok=True)
    odd = d / "contract.pdf"
    odd.write_bytes(b"%PDF")
    _age(odd, 60)
    assert phone.scan(config.home) == {"imported": 0, "skipped": 1}
    assert odd.exists()
    assert client.get("/api/capture/phone").json()["old_files"] == 0
    _age(odd, 25 * 3600)
    st = client.get("/api/capture/phone").json()
    assert st["old_files"] == 1 and st["waiting"] == 1 and st["path"].endswith("inbox/phone")
    assert client.get("/api/capture/status").json()["phone_old_files"] == 1


def test_nothing_happens_before_setup(tmp_path):
    home = tmp_path / "home"
    d = phone.phone_dir(home)
    d.mkdir(parents=True)
    f = d / "a.txt"
    f.write_text("x")
    _age(f, 60)
    assert phone.scan(home) == {"imported": 0, "skipped": 0}
    assert f.exists()  # no inbox key yet: never delete what we couldn't seal


def test_phone_status_needs_session(unlocked):
    client, _, _ = unlocked
    _lock(client)
    assert client.get("/api/capture/phone").status_code == 401
