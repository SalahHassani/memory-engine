import json

from tests.conftest import PASS


def test_first_run_and_unlock(app_env, memory_keyring):
    client, state, config = app_env
    assert client.get("/api/auth/status").json() == {
        "initialized": False,
        "unlocked": False,
        "recovery_available": False,
    }
    assert client.post("/api/auth/setup", json={"passphrase": "short"}).status_code == 422
    r = client.post("/api/auth/setup", json={"passphrase": PASS, "language": "de", "api_key": "sk-ant-abc-123"})
    assert r.status_code == 200
    assert r.json()["settings"]["language"] == "de" and r.json()["has_api_key"]
    assert memory_keyring.data[("memory-engine", "anthropic_api_key")] == "sk-ant-abc-123"
    assert "sk-ant-abc" not in config.keyfile_path.read_text()
    assert client.post("/api/auth/setup", json={"passphrase": PASS}).status_code == 409
    csrf = r.json()["csrf"]
    assert client.post("/api/auth/lock", headers={"X-CSRF-Token": csrf}).json() == {"unlocked": False}
    assert state.session is None
    assert client.get("/api/entries").status_code == 401
    assert client.post("/api/auth/unlock", json={"passphrase": "wrong passphrase!"}).status_code == 401
    r = client.post("/api/auth/unlock", json={"passphrase": PASS})
    assert r.status_code == 200
    assert client.get("/api/entries").status_code == 200


def test_csrf_required_for_changes(unlocked):
    client, _, _ = unlocked
    del client.headers["X-CSRF-Token"]
    assert client.post("/api/entries", json={"text": "hello"}).status_code == 403
    assert client.get("/api/entries").status_code == 200


def test_entry_extraction_confirm_and_history(unlocked, fake_ai):
    client, _, _ = unlocked
    r = client.post("/api/entries", json={"text": "I started as a nurse! We moved to Munich in November."})
    assert r.status_code == 200
    entry = client.get("/api/entries").json()[0]
    assert entry["status"] == "processed" and entry["mood"] == "excited"
    facts = client.get("/api/facts").json()
    assert {f["object"] for f in facts} == {"nurse", "Munich"}
    assert all(f["status"] == "suggested" for f in facts)
    assert facts[0]["source"]["id"] == entry["id"]
    munich = next(f for f in facts if f["object"] == "Munich")
    assert client.post(f"/api/facts/{munich['id']}/confirm").json()["status"] == "confirmed"
    # a new, contradicting value is only suggested; confirming it outdates the old one
    fake_ai.extraction = {
        "facts": [
            {
                "subject": "me",
                "relation": "lives_in",
                "object": "Berlin",
                "topic": "places",
                "confidence": 0.9,
                "sensitivity": "normal",
                "valid_from": "2027-01-01",
            }
        ],
        "episode": {"summary": "Moved to Berlin.", "happened_on": "2026-12-15"},
        "mood": None,
    }
    client.post("/api/entries", json={"text": "Big news, we moved to Berlin."})
    berlin = next(f for f in client.get("/api/facts").json() if f["object"] == "Berlin")
    assert berlin["status"] == "suggested"
    assert client.get(f"/api/facts/{munich['id']}").status_code in (404, 405)  # no single-fact GET
    res = client.post(f"/api/facts/{berlin['id']}/confirm").json()
    assert res["outdated"] == [munich["id"]]
    hist = client.get(f"/api/facts/{munich['id']}/history").json()
    assert [h["change"] for h in hist][0] == "created"
    assert any(h["change"] == "status:outdated" for h in hist)
    # user edit = correction, recorded in history
    nurse = next(f for f in client.get("/api/facts").json() if f["object"] == "nurse")
    edited = client.patch(f"/api/facts/{nurse['id']}", json={"object": "nurse (night shifts)"}).json()
    assert edited["status"] == "confirmed" and edited["confidence"] == 1.0
    assert client.post(f"/api/facts/{nurse['id']}/reject").json()["status"] == "rejected"
    assert client.delete(f"/api/facts/{nurse['id']}").status_code == 200


def test_rejected_fact_not_resuggested(unlocked, fake_ai):
    client, _, _ = unlocked
    client.post("/api/entries", json={"text": "I work as a nurse."})
    nurse = next(f for f in client.get("/api/facts").json() if f["object"] == "nurse")
    client.post(f"/api/facts/{nurse['id']}/reject")
    client.post("/api/entries", json={"text": "Long shift at work again."})
    objs = [f["object"] for f in client.get("/api/facts").json()]
    assert "nurse" not in objs


def test_chat_uses_memories_redacts_and_logs(unlocked, fake_ai):
    client, state, _ = unlocked
    client.post("/api/entries", json={"text": "I work as a nurse in Munich."})
    for f in client.get("/api/facts").json():
        client.post(f"/api/facts/{f['id']}/confirm")
    r = client.post("/api/chat", json={"message": "Hi! My email is sam@example.org, remember my job?"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mood"] == "curious"
    assert "sam@example.org" in body["reply"]  # placeholder restored locally
    assert all(m["id"] != "fact:99999" for m in body["used_memories"])  # invented ids dropped
    assert body["used_memories"] and body["used_memories"][0]["kind"] == "fact"
    sent = fake_ai.calls[-1]
    assert "sam@example.org" not in json.dumps(sent)  # never left the machine
    assert "[EMAIL_1]" in sent["messages"][-1]["content"]
    assert "<user_data>" in sent["messages"][-1]["content"]
    assert sent["model"] == "claude-sonnet-5-5"
    assert sent["output_config"]["format"]["type"] == "json_schema"
    log = client.get("/api/settings/ai-log").json()
    assert log[0]["task"] == "chat" and log[0]["redaction_counts"] == {"email": 1}
    assert log[0]["cost_eur"] > 0 and "sam@example.org" not in json.dumps(log[0])
    # conversation continues
    client.post("/api/chat", json={"message": "thanks", "conversation_id": body["conversation_id"]})
    assert len(fake_ai.calls[-1]["messages"]) == 3


def test_distress_shows_help(unlocked):
    client, _, _ = unlocked
    r = client.post("/api/chat", json={"message": "Ich will nicht mehr leben"}).json()
    assert r["help"] and "0800 111 0 111" in " ".join(r["help"]["lines"])
    assert r["mood"] == "concerned"


def test_spending_cap(unlocked, fake_ai):
    client, _, _ = unlocked
    client.patch("/api/settings", json={"spending_cap_eur": 0})
    n = len(fake_ai.calls)
    r = client.post("/api/chat", json={"message": "hello"})
    assert r.status_code == 402 and "cap" in r.json()["detail"]
    assert len(fake_ai.calls) == n  # nothing was sent
    client.patch("/api/settings", json={"spending_cap_eur": 1})
    assert client.post("/api/chat", json={"message": "hello"}).status_code == 200


def test_no_api_key(unlocked, memory_keyring):
    client, state, _ = unlocked
    state.session.ai._transport = None
    memory_keyring.data.clear()
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 428


def test_voice_note_flow(unlocked):
    client, state, config = unlocked
    audio = b"\x1aE\xdf\xa3fake-webm-bytes" * 100
    r = client.post("/api/entries/voice", files={"audio": ("note.webm", audio, "audio/webm")})
    assert r.status_code == 200
    entry = client.get("/api/entries").json()[0]
    assert entry["kind"] == "voice" and entry["text"] == "Today I went jogging by the river."
    assert entry["status"] == "processed"
    files = list(config.vault_dir.iterdir())
    assert len(files) == 1 and b"fake-webm" not in files[0].read_bytes() and "note" not in files[0].name
    media = client.get("/api/vault").json()[0]
    assert client.get(f"/api/vault/{media['id']}").content == audio
    assert (
        client.post("/api/entries/voice", files={"audio": ("x.exe", b"MZ", "application/x-msdownload")}).status_code
        == 415
    )
    client.delete(f"/api/entries/{entry['id']}")
    assert list(config.vault_dir.iterdir()) == []


def test_process_today_and_report(unlocked, fake_ai):
    client, state, _ = unlocked
    client.patch("/api/settings", json={"extract_on_save": False, "example_generator": "off"})
    client.post("/api/entries", json={"text": "So tired today. I work as a nurse and I'm tired of night shifts."})
    client.post("/api/entries", json={"text": "Still tired, but the walk helped."})
    r = client.post("/api/daily/process").json()
    st = r["steps"]
    assert st["extract"]["entries"] == 2 and st["extract"]["facts_added"] == 2
    assert st["training_examples"]["skipped"] == "example_generator is off"
    assert st["style"]["words_seen"] > 10
    rep = r["report"]
    assert rep["learned_count"] == 2 and rep["streak_days"] == 1
    assert rep["insight"] and "tired" in rep["insight"]
    assert rep["twin_score"]["score"] is None and rep["twin_score"]["due"] is True  # no Twin Test yet
    assert client.get("/api/daily/reports").json()[0]["day"] == rep["day"]
    assert client.get("/api/style").json()["words_seen"] > 10
    # user edits to the style card survive recomputation
    client.put("/api/style", json={"notes": "I say 'yaar' a lot", "never_use": ["synergy"]})
    client.post("/api/daily/process")
    assert client.get("/api/style").json()["never_use"] == ["synergy"]


def test_process_today_stops_cleanly_at_cap(unlocked):
    client, _, _ = unlocked
    client.patch("/api/settings", json={"extract_on_save": False, "spending_cap_eur": 0})
    client.post("/api/entries", json={"text": "I like tea."})
    r = client.post("/api/daily/process").json()
    assert "cap" in r["steps"]["extract"]["stopped"]
    assert client.get("/api/entries").json()[0]["status"] == "new"


def test_secret_entry_never_sent(unlocked, fake_ai):
    client, _, _ = unlocked
    n = len(fake_ai.calls)
    client.post("/api/entries", json={"text": "My bank PIN is 1234", "sensitivity": "secret"})
    assert len(fake_ai.calls) == n
    assert client.get("/api/entries").json()[0]["status"] == "processed"


def test_settings_defaults_and_validation(unlocked):
    client, _, _ = unlocked
    s = client.get("/api/settings").json()
    assert s["example_generator"] == "local" and "terms" in s["terms_note"].lower()
    assert s["spending_cap_eur"] == 1.0 and s["autolock_minutes"] == 15
    s = client.patch("/api/settings", json={"redaction_allowed": ["email", "bogus"], "avatar": {"name": "Momo"}}).json()
    assert s["redaction_allowed"] == ["email"] and s["avatar"]["name"] == "Momo"
    assert client.patch("/api/settings", json={"example_generator": "gpt"}).status_code == 422
    assert client.get("/api/settings/audit-log").json()[0]["action"] == "settings.update"


def test_autolock(unlocked):
    client, state, _ = unlocked
    state.session.last_active -= 16 * 60
    assert state.autolock_if_idle() is True
    assert state.session is None
    assert client.get("/api/entries").status_code == 401


def test_semantic_search_endpoint(unlocked):
    client, _, _ = unlocked
    client.patch("/api/settings", json={"extract_on_save": False})
    client.post("/api/entries", json={"text": "Went swimming in the lake"})
    client.post("/api/entries", json={"text": "Paid the electricity bill"})
    r = client.get("/api/search", params={"q": "swimming", "kinds": "entry"}).json()
    assert r["results"][0]["text"] == "Went swimming in the lake"


def test_export_import_round_trip(unlocked, tmp_path):
    client, state, config = unlocked
    client.patch("/api/settings", json={"extract_on_save": False})
    client.post("/api/entries", json={"text": "Entry before backup"})
    assert client.post("/api/settings/export", json={"passphrase": "nope"}).status_code == 401
    r = client.post("/api/settings/export", json={"passphrase": PASS})
    assert r.status_code == 200 and r.content.startswith(b"MEBK1")
    blob = r.content
    assert b"Entry before backup" not in blob
    client.post("/api/entries", json={"text": "Entry after backup"})
    bad = client.post(
        "/api/settings/import",
        data={"passphrase": "wrong"},
        files={"file": ("b.mebackup", blob, "application/octet-stream")},
    )
    assert bad.status_code == 400
    r = client.post("/api/auth/unlock", json={"passphrase": PASS})
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    r = client.post(
        "/api/settings/import",
        data={"passphrase": PASS},
        files={"file": ("b.mebackup", blob, "application/octet-stream")},
    )
    assert r.status_code == 200 and r.json()["previous_data_kept_at"]
    r = client.post("/api/auth/unlock", json={"passphrase": PASS})
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    texts = [e["text"] for e in client.get("/api/entries").json()]
    assert texts == ["Entry before backup"]


def test_delete_everything(unlocked, memory_keyring):
    client, state, config = unlocked
    client.post("/api/entries/voice", files={"audio": ("n.webm", b"abc" * 50, "audio/webm")})
    assert client.post("/api/settings/delete-everything", json={"confirm": "yes"}).status_code == 400
    r = client.post("/api/settings/delete-everything", json={"confirm": "DELETE EVERYTHING"})
    assert r.status_code == 200
    assert not config.home.exists()
    assert memory_keyring.data == {}
    assert client.get("/api/auth/status").json() == {
        "initialized": False,
        "unlocked": False,
        "recovery_available": False,
    }


def test_push_to_talk_chat(unlocked, fake_ai):
    client, _, config = unlocked
    r = client.post("/api/chat/voice", files={"audio": ("ptt.webm", b"x" * 500, "audio/webm")})
    assert r.status_code == 200, r.text
    assert r.json()["transcript"] == "Today I went jogging by the river."
    assert "jogging" in fake_ai.calls[-1]["messages"][-1]["content"]
    assert not config.vault_dir.exists() or list(config.vault_dir.iterdir()) == []


def test_fact_correction_becomes_training_example(unlocked):
    client, state, _ = unlocked
    client.post("/api/entries", json={"text": "I work as a nurse."})
    nurse = next(f for f in client.get("/api/facts").json() if f["object"] == "nurse")
    client.patch(f"/api/facts/{nurse['id']}", json={"object": "paramedic"})
    rows = state.session.store.q("SELECT * FROM training_examples")
    assert len(rows) == 1 and rows[0]["type"] == "correction" and rows[0]["status"] == "pending"
    msgs = json.loads(rows[0]["messages_json"])
    assert msgs[0]["role"] == "system" and "nurse" in msgs[1]["content"] and "paramedic" in msgs[2]["content"]
    # status-only changes and secret facts never create examples
    client.patch(f"/api/facts/{nurse['id']}", json={"topic": "work"})
    client.patch(f"/api/facts/{nurse['id']}", json={"sensitivity": "secret", "object": "surgeon"})
    assert len(state.session.store.q("SELECT * FROM training_examples")) == 1
