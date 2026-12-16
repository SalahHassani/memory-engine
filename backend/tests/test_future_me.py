"""Phase 3 step 3: Future Me mode and the healthy-use guardrail. Synthetic data; model mocked."""

from app.ai.prompts import PERSONAS
from app.goals.service import create_goal


def _chat(client, msg, **kw):
    return client.post("/api/chat", json={"message": msg, "mode": "future_me", **kw}).json()


def test_future_me_prompt_has_the_reflection_rules():
    p = PERSONAS["future_me"]
    assert "not a prediction" in p and "Never state real future events" in p
    assert "doctor" in p and "lawyer" in p and "financial advisor" in p
    assert "ONLY from what is given" in p


def test_future_me_uses_active_goals_and_only_confirmed_facts(unlocked, fake_ai):
    client, state, _ = unlocked
    s = state.session
    create_goal(s.store, {"title": "Reach German B2", "why": "work as a nurse here", "next_step": "Book the exam"})
    create_goal(s.store, {"title": "Old dropped goal", "status": "dropped"})
    for obj, status, sens in (
        ("Munich", "confirmed", "normal"),
        ("Bremen", "suggested", "normal"),
        ("PIN 4711", "confirmed", "secret"),
    ):
        f = s.store.add_fact("me", "lives_in", obj, status=status, sensitivity=sens, topic="places")
        s.retriever.index_fact(f)
    r = _chat(client, "Where do I live, Munich or Bremen? PIN?", future_years=12)
    system = fake_ai.calls[-1]["system"]
    assert "12 years from now" in system
    assert "Reach German B2" in system and "work as a nurse here" in system and "Book the exam" in system
    assert "Old dropped goal" not in system
    assert "Munich" in system
    assert "Bremen" not in system  # unconfirmed guesses are left out for Future Me
    assert "4711" not in system  # never secret facts
    assert r["future_years"] == 12 and r["mode"] == "future_me"
    blocks = fake_ai.calls[-1]["system_blocks"]
    assert "<goals>" in blocks[0]["text"]  # goals are part of the cached, stable block


def test_years_default_from_settings_and_changing_years_starts_a_new_conversation(unlocked):
    client, _, _ = unlocked
    client.patch("/api/settings", json={"future_years": 5})
    r1 = _chat(client, "hi")
    assert r1["future_years"] == 5
    r2 = _chat(client, "and now?", conversation_id=r1["conversation_id"], future_years=20)
    assert r2["conversation_id"] != r1["conversation_id"] and r2["future_years"] == 20
    assert client.post("/api/chat", json={"message": "x", "mode": "future_me", "future_years": 31}).status_code == 422
    assert client.patch("/api/settings", json={"future_years": 0}).status_code == 422


def test_healthy_use_nudge_after_many_messages(unlocked, fake_ai):
    client, _, _ = unlocked
    client.patch("/api/settings", json={"healthy_use_daily_messages": 5})
    for i in range(4):
        r = _chat(client, f"message {i}")
        assert r["nudge"] is False
        assert "Healthy use" not in fake_ai.calls[-1]["system"]
    r = _chat(client, "message 5")
    assert r["nudge"] is True and "Healthy use" in fake_ai.calls[-1]["system"]
    # the nudge is per turn, outside the cached block
    assert "Healthy use" not in fake_ai.calls[-1]["system_blocks"][0]["text"]


def test_healthy_use_can_be_turned_off(unlocked, fake_ai):
    client, _, _ = unlocked
    client.patch("/api/settings", json={"healthy_use_daily_messages": 5, "healthy_use": False})
    for i in range(7):
        r = _chat(client, f"message {i}")
    assert r["nudge"] is False and "Healthy use" not in fake_ai.calls[-1]["system"]


def test_companion_never_gets_goals_or_nudges(unlocked, fake_ai):
    client, state, _ = unlocked
    create_goal(state.session.store, {"title": "Reach German B2"})
    r = client.post("/api/chat", json={"message": "hi"}).json()
    assert "<goals>\n" not in fake_ai.calls[-1]["system"] and r["future_years"] is None
