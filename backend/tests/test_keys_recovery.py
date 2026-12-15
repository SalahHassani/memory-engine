"""Change passphrase, recovery kit, keyfile upgrade, backup reminder (spec section 8, items 1-3)."""

import json

from app.db.migrations import migrate
from app.security import keyslots
from app.security.kdf import KdfParams, save_params
from app.security.sqlcipher import open_encrypted
from tests.conftest import FAST_KDF, PASS

NEW = "a brand new passphrase 42"


def relock(client, state):
    client.post("/api/auth/lock")
    client.headers.pop("X-CSRF-Token", None)


def unlock(client, passphrase):
    r = client.post("/api/auth/unlock", json={"passphrase": passphrase})
    if r.status_code == 200:
        client.headers["X-CSRF-Token"] = r.json()["csrf"]
    return r


def test_change_passphrase_keeps_all_data(unlocked):
    client, state, config = unlocked
    eid = client.post("/api/entries", json={"text": "Alex Beispiel walked along the river today."}).json()["id"]
    media_id, _, _ = state.session.vault.put(b"voice bytes")
    assert (
        client.post("/api/settings/passphrase", json={"old_passphrase": "nope", "new_passphrase": NEW}).status_code
        == 401
    )
    r = client.post("/api/settings/passphrase", json={"old_passphrase": PASS, "new_passphrase": NEW})
    assert r.status_code == 200, r.text
    relock(client, state)
    assert unlock(client, PASS).status_code == 401
    assert unlock(client, NEW).status_code == 200
    assert state.session.store.get_entry(eid)["text"].startswith("Alex Beispiel walked")
    assert state.session.vault.get(media_id) == b"voice bytes"
    assert state.verify_passphrase(NEW) and not state.verify_passphrase(PASS)


def test_keyfile_holds_no_plain_keys(unlocked):
    _, state, config = unlocked
    kf = json.loads(config.keyfile_path.read_text())
    assert kf["version"] == 2 and set(kf["slots"]) == {"passphrase"}
    assert state.session.db_key.hex() not in config.keyfile_path.read_text()
    assert oct(config.keyfile_path.stat().st_mode & 0o777) == "0o600"


def test_recovery_code_unlocks_and_sets_a_new_passphrase(unlocked):
    client, state, config = unlocked
    eid = client.post("/api/entries", json={"text": "A memory I must not lose."}).json()["id"]
    assert client.post("/api/settings/recovery", json={"passphrase": "wrong"}).status_code == 401
    code = client.post("/api/settings/recovery", json={"passphrase": PASS}).json()["code"]
    assert len(code) == 35 and code.count("-") == 5
    assert client.get("/api/settings/recovery").json() == {"enabled": True}
    relock(client, state)
    assert client.get("/api/auth/status").json()["recovery_available"] is True
    bad = client.post("/api/auth/recover", json={"code": "AAAAA-AAAAA-AAAAA-AAAAA-AAAAA-AAAAA", "new_passphrase": NEW})
    assert bad.status_code == 401
    # typed sloppily: lower case, spaces, O for 0
    sloppy = code.lower().replace("-", " ").replace("0", "o")
    r = client.post("/api/auth/recover", json={"code": sloppy, "new_passphrase": NEW})
    assert r.status_code == 200, r.text
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    assert state.session.store.get_entry(eid)["text"] == "A memory I must not lose."
    relock(client, state)
    assert unlock(client, PASS).status_code == 401
    assert unlock(client, NEW).status_code == 200


def test_new_recovery_code_replaces_the_old_one_and_can_be_removed(unlocked):
    client, state, _ = unlocked
    old = client.post("/api/settings/recovery", json={"passphrase": PASS}).json()["code"]
    new = client.post("/api/settings/recovery", json={"passphrase": PASS}).json()["code"]
    assert old != new
    relock(client, state)
    assert client.post("/api/auth/recover", json={"code": old, "new_passphrase": NEW}).status_code == 401
    assert unlock(client, PASS).status_code == 200
    assert client.post("/api/settings/recovery/remove", json={"passphrase": PASS}).json() == {"enabled": False}
    relock(client, state)
    assert client.post("/api/auth/recover", json={"code": new, "new_passphrase": NEW}).status_code == 409


def test_recovery_code_survives_a_passphrase_change(unlocked):
    client, state, _ = unlocked
    code = client.post("/api/settings/recovery", json={"passphrase": PASS}).json()["code"]
    r = client.post("/api/settings/passphrase", json={"old_passphrase": PASS, "new_passphrase": NEW})
    assert r.json()["recovery_still_works"] is True
    relock(client, state)
    assert (
        client.post("/api/auth/recover", json={"code": code, "new_passphrase": "third passphrase here"}).status_code
        == 200
    )


def test_phase1_keyfile_is_upgraded_on_unlock(app_env):
    client, state, config = app_env
    config.home.mkdir(parents=True)
    params = KdfParams.new(**FAST_KDF)
    save_params(config.keyfile_path, params)  # version 1: bare Argon2 params
    db_key, _ = keyslots.legacy_keys(PASS, params)
    conn = open_encrypted(config.db_path, db_key)
    migrate(conn)
    conn.execute("INSERT INTO settings (key, value) VALUES ('user_name', '\"Alex Beispiel\"')")
    conn.close()
    assert unlock(client, "wrong passphrase").status_code == 401
    assert unlock(client, PASS).status_code == 200
    assert json.loads(config.keyfile_path.read_text())["version"] == 2
    assert state.session.store.get_settings()["user_name"] == "Alex Beispiel"
    relock(client, state)
    assert unlock(client, PASS).status_code == 200


def test_backup_reminder(unlocked):
    client, state, _ = unlocked
    st = client.get("/api/settings/backup-status").json()
    assert st["last_backup_at"] is None and st["due"] is False  # a brand-new install
    s = state.session
    s.store.x("UPDATE audit_log SET timestamp='2026-01-01T00:00:00+00:00'")
    assert client.get("/api/settings/backup-status").json()["due"] is True
    client.post("/api/settings/backup-status/snooze")
    assert client.get("/api/settings/backup-status").json()["due"] is False
    assert client.post("/api/settings/export", json={"passphrase": PASS}).status_code == 200
    st = client.get("/api/settings/backup-status").json()
    assert st["days_since"] == 0 and st["due"] is False and st["last_backup_at"]
