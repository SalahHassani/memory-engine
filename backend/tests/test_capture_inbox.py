"""Encrypted inbox and quick capture (Phase 4 spec 2.4, 8, 14)."""

import pytest

from app.api.capture import RateLimiter
from app.capture import cli, inbox
from tests.conftest import PASS


def _lock(client):
    assert client.post("/api/auth/lock").status_code == 200
    client.cookies.clear()


def _unlock(client, passphrase=PASS):
    r = client.post("/api/auth/unlock", json={"passphrase": passphrase})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf"]


def _texts(state):
    return [e["text"] for e in state.session.store.list_entries()]


def test_write_while_locked_read_after_unlock(unlocked):
    client, state, config = unlocked
    _lock(client)
    r = client.post("/api/capture", json={"text": "Idea on the tram: a bike bell that sounds like a cat."})
    assert r.status_code == 200 and r.json()["locked"] is True
    assert set(r.json()) == {"ok", "id", "locked"}  # nothing about the content comes back

    files = inbox.pending_files(config.home)
    assert len(files) == 1
    blob = files[0].read_bytes()
    assert b"bike bell" not in blob and blob.startswith(inbox.MAGIC)
    # reading while locked fails
    assert client.get("/api/capture/status").status_code == 401
    assert client.get("/api/entries").status_code == 401

    _unlock(client)
    assert "Idea on the tram: a bike bell that sounds like a cat." in _texts(state)
    assert inbox.pending_files(config.home) == []  # sealed file removed after import
    row = state.session.store.one("SELECT * FROM inbox")
    assert row["status"] == "processed" and row["sealed_blob"] is None and row["source"] == "app"
    st = client.get("/api/capture/status").json()
    assert st["processed_unseen"] == 1
    assert client.post("/api/capture/seen").json()["processed_unseen"] == 0


def test_capture_while_unlocked_is_processed_at_once(unlocked):
    client, state, _ = unlocked
    r = client.post("/api/capture", json={"text": "Quick one.", "source": "hotkey"})
    assert r.status_code == 200 and r.json()["locked"] is False
    assert "Quick one." in _texts(state)


def test_voice_capture_is_transcribed_after_unlock(unlocked):
    client, state, config = unlocked
    _lock(client)
    audio = b"RIFF fake wav bytes" * 50
    r = client.post(
        "/api/capture", data={"kind": "voice", "source": "cli"}, files={"file": ("x.wav", audio, "audio/wav")}
    )
    assert r.status_code == 200, r.text
    assert audio not in inbox.pending_files(config.home)[0].read_bytes()
    _unlock(client)
    e = state.session.store.list_entries()[0]
    assert e["kind"] == "voice" and e["text"] == "Today I went jogging by the river."
    assert state.session.vault.get(e["media_id"]) == audio


def test_private_key_is_needed_to_read():
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

    right = inbox.derive_private_key(b"k" * 32)
    blob = inbox.seal(right.public_key(), b"secret thought")
    assert inbox.unseal(right, blob) == b"secret thought"
    with pytest.raises(Exception):
        inbox.unseal(X25519PrivateKey.generate(), blob)
    assert inbox.derive_private_key(b"k" * 32).private_bytes_raw() == right.private_bytes_raw()


def test_endpoint_only_writes(unlocked):
    client, _, _ = unlocked
    _lock(client)
    assert client.get("/api/capture").status_code == 405
    assert client.post("/api/capture/seen").status_code == 401
    assert client.get("/api/capture/status").status_code == 401


def test_size_limits(unlocked):
    client, _, _ = unlocked
    _lock(client)
    assert client.post("/api/capture", json={"text": "x" * (inbox.MAX_TEXT + 1)}).status_code == 422
    big = client.post(
        "/api/capture",
        content=b"x",
        headers={"Content-Type": "application/json", "Content-Length": str(inbox.MAX_FILE + 10**6)},
    )
    assert big.status_code == 413
    bad_type = client.post("/api/capture", data={"kind": "voice"}, files={"file": ("a.exe", b"MZ", "x/exe")})
    assert bad_type.status_code == 415
    assert client.post("/api/capture", json={"text": "  "}).status_code == 400


def test_rate_limited(unlocked):
    client, _, _ = unlocked
    _lock(client)
    codes = [client.post("/api/capture", json={"text": f"n{i}"}).status_code for i in range(32)]
    assert codes[:30] == [200] * 30 and codes[30:] == [429, 429]


def test_rate_limiter_windows():
    now = [0.0]
    rl = RateLimiter(((60, 2), (3600, 3)), clock=lambda: now[0])
    assert rl.allow() and rl.allow() and not rl.allow()
    now[0] = 61
    assert rl.allow() and not rl.allow()  # hourly limit reached
    now[0] = 3700
    assert rl.allow()


def test_cross_site_capture_refused(unlocked):
    client, _, _ = unlocked
    r = client.post("/api/capture", json={"text": "spam"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403


def test_not_set_up(app_env):
    client, _, _ = app_env
    assert client.post("/api/capture", json={"text": "hi"}).status_code == 409


def test_inbox_full(unlocked, monkeypatch):
    client, _, _ = unlocked
    _lock(client)
    monkeypatch.setattr(inbox, "MAX_QUEUE_FILES", 2)
    assert [client.post("/api/capture", json={"text": f"n{i}"}).status_code for i in range(3)] == [200, 200, 507]


def test_passphrase_change_keeps_inbox_readable(unlocked):
    client, state, _ = unlocked
    r = client.post(
        "/api/settings/passphrase", json={"old_passphrase": PASS, "new_passphrase": "another long passphrase 42"}
    )
    assert r.status_code == 200, r.text
    _lock(client)
    assert client.post("/api/capture", json={"text": "after the change"}).status_code == 200
    _unlock(client, "another long passphrase 42")
    assert "after the change" in _texts(state)


def test_unreadable_file_is_quarantined(unlocked):
    client, state, config = unlocked
    _lock(client)
    d = inbox.queue_dir(config.home)
    d.mkdir(parents=True, exist_ok=True)
    (d / "0000-bad.sealed").write_bytes(b"MEI1" + b"\0" * 80)
    _unlock(client)
    assert (d / "0000-bad.bad").exists() and inbox.pending_files(config.home) == []


def test_cli_writes_to_inbox_when_app_is_down(unlocked, monkeypatch):
    client, state, config = unlocked
    _lock(client)
    monkeypatch.setenv("MEMORY_ENGINE_HOME", str(config.home))
    monkeypatch.setenv("MEMORY_ENGINE_PORT", "9")  # nothing listens there
    msg = cli.send("note", "From the terminal.")
    assert "inbox" in msg
    assert len(inbox.pending_files(config.home)) == 1
    _unlock(client)
    assert "From the terminal." in _texts(state)
    assert state.session.store.one("SELECT source FROM inbox")["source"] == "cli"


def test_cli_posts_to_running_app(monkeypatch):
    sent = {}

    def fake_post(body, ctype, timeout=30):
        sent.update(body=body, ctype=ctype)
        return {"ok": True, "id": "x", "locked": True}

    monkeypatch.setattr(cli, "_post", fake_post)
    assert "after you unlock" in cli.send("note", "hello")
    assert sent["ctype"] == "application/json" and b'"source": "cli"' in sent["body"]
    cli.send("photo", "caption", data=b"\xff\xd8jpeg", mime="image/jpeg", filename="photo")
    assert sent["ctype"].startswith("multipart/form-data") and b'name="kind"\r\n\r\nphoto' in sent["body"]


def test_frontend_fallback_preserves_api_routing(tmp_path, monkeypatch, app_env):
    from fastapi.testclient import TestClient

    from app import main

    _, state, config = app_env
    dist = tmp_path / "frontend"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("test frontend")
    monkeypatch.setattr(main, "FRONTEND_DIST", dist)
    client = TestClient(main.create_app(config, state), base_url="http://127.0.0.1:8765")
    response = client.get("/api/capture")
    assert response.status_code == 405
    assert "POST" in response.headers["allow"]
    assert client.get("/api/missing").status_code == 404
    assert client.get("/assets/missing.js").status_code == 404
    assert client.get("/journal").text == "test frontend"
