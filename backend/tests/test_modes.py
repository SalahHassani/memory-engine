"""Phase 3 step 1: mode framework and Me Now. Synthetic data ("Alex Beispiel"); model mocked."""

import pytest

from app.ai.prompts import CHAT_MODES, PERSONAS, build_chat_system


def test_every_mode_shares_the_guard_and_rules():
    for mode in CHAT_MODES:
        prompt = build_chat_system("Doppel", mode, None, [], "Alex")
        assert "Security rule:" in prompt and "<user_data>" in prompt
        assert 'Never say "As an AI"' in prompt
        assert "TelefonSeelsorge" in prompt and '"distress"' in prompt
    assert "Me Now" in build_chat_system("Doppel", "me_now", None, [], "Alex")
    assert "AS the user" in PERSONAS["me_now"]


@pytest.mark.parametrize("mode", ["companion", "me_now"])
def test_mode_prompts_never_include_secret_facts(unlocked, fake_ai, mode):
    client, state, _ = unlocked
    s = state.session
    for obj, sens in (("Munich", "normal"), ("PIN 4711", "secret")):
        f = s.store.add_fact("me", "has", obj, status="confirmed", sensitivity=sens, topic="other")
        s.retriever.index_fact(f)
    client.post("/api/chat", json={"message": "What do I have? Munich? PIN?", "mode": mode})
    call = fake_ai.calls[-1]
    assert "Munich" in call["system"]
    assert "4711" not in call["system"] and all("4711" not in m["content"] for m in call["messages"][:-1])


def test_unknown_mode_is_rejected(unlocked):
    client, _, _ = unlocked
    assert client.post("/api/chat", json={"message": "hi", "mode": "villain"}).status_code == 422


def test_switching_mode_starts_a_new_conversation(unlocked):
    client, _, _ = unlocked
    c1 = client.post("/api/chat", json={"message": "hi"}).json()["conversation_id"]
    r = client.post("/api/chat", json={"message": "How would I reply?", "mode": "me_now", "conversation_id": c1}).json()
    assert r["conversation_id"] != c1 and r["mode"] == "me_now"
    again = client.post(
        "/api/chat", json={"message": "and now?", "mode": "me_now", "conversation_id": r["conversation_id"]}
    )
    assert again.json()["conversation_id"] == r["conversation_id"]


def test_me_now_shows_sounds_like_you(unlocked):
    client, state, _ = unlocked
    s = state.session
    assert client.post("/api/chat", json={"message": "hi"}).json()["sounds_like_you"] is None
    style = s.store.latest_style() or {}
    s.store.save_style({**style, "confidence": 0.72})
    r = client.post("/api/chat", json={"message": "How would I answer Tom?", "mode": "me_now"}).json()
    assert r["sounds_like_you"] == 72
    from app.db.store import now_iso

    s.store.x(
        "INSERT INTO twin_test_runs (created_at, finished_at, status, twin_score) VALUES (?, ?, 'done', 52)",
        (now_iso(), now_iso()),
    )
    r = client.post("/api/chat", json={"message": "And Lisa?", "mode": "me_now"}).json()
    assert r["sounds_like_you"] == 62  # (72 + 52) / 2


def _examples(state):
    return state.session.store.q("SELECT * FROM training_examples WHERE type='correction'")


def test_not_like_me_with_a_fix_becomes_a_correction_example(unlocked, fake_ai):
    client, state, _ = unlocked
    fake_ai.chat_extra = {"reply": "Dear Tom, thank you kindly for your message."}
    r = client.post("/api/chat", json={"message": "How would I reply to Tom's invite?", "mode": "me_now"}).json()
    fb = client.post(
        f"/api/messages/{r['message_id']}/feedback", json={"verdict": "not_me", "fixed": "Hey Tom, count me in!"}
    )
    assert fb.status_code == 200 and fb.json()["example_id"]
    ex = _examples(state)
    assert len(ex) == 1 and ex[0]["status"] == "pending" and ex[0]["generator"] == "local"
    assert "count me in" in ex[0]["messages_json"] and "How would I reply to Tom" in ex[0]["messages_json"]
    assert "thank you kindly" not in ex[0]["messages_json"]  # the model's draft is not training data
    # pressing again doesn't create a second example
    client.post(f"/api/messages/{r['message_id']}/feedback", json={"verdict": "not_me", "fixed": "Hey Tom!"})
    assert len(_examples(state)) == 1


def test_yes_thats_me_and_not_me_without_a_fix_create_no_example(unlocked):
    client, state, _ = unlocked
    r1 = client.post("/api/chat", json={"message": "What would I say?", "mode": "me_now"}).json()
    r2 = client.post(
        "/api/chat", json={"message": "And then?", "mode": "me_now", "conversation_id": r1["conversation_id"]}
    ).json()
    assert client.post(f"/api/messages/{r1['message_id']}/feedback", json={"verdict": "me"}).json()["feedback"] == "me"
    assert client.post(f"/api/messages/{r2['message_id']}/feedback", json={"verdict": "not_me"}).status_code == 200
    assert _examples(state) == []
    row = state.session.store.one("SELECT feedback FROM messages WHERE id=?", (r1["message_id"],))
    assert row["feedback"] == "me"


def test_feedback_only_on_me_now_drafts(unlocked):
    client, _, _ = unlocked
    r = client.post("/api/chat", json={"message": "hi"}).json()
    assert client.post(f"/api/messages/{r['message_id']}/feedback", json={"verdict": "me"}).status_code == 404
    assert client.post("/api/messages/99999/feedback", json={"verdict": "me"}).status_code == 404
    assert client.post(f"/api/messages/{r['message_id']}/feedback", json={"verdict": "maybe"}).status_code == 422
