"""Phase 3 step 4: Two Futures, decision journal, check-backs. Synthetic data; model mocked."""

import json
from datetime import UTC, datetime, timedelta

from app.ai.prompts import TWO_FUTURES_SCHEMA
from app.decisions import service as dec
from app.goals.service import create_goal

Q = {"question": "Should Alex stay in Munich or move to Hamburg?", "options": ["Stay in Munich", "Move to Hamburg"]}


def test_two_futures_one_card_per_option_and_never_a_recommendation(unlocked, fake_ai):
    client, state, _ = unlocked
    s = state.session
    create_goal(s.store, {"title": "Become head nurse", "why": "lead a team"})
    f = s.store.add_fact("me", "has_pin", "PIN 4711", status="confirmed", sensitivity="secret", topic="other")
    s.retriever.index_fact(f)
    r = client.post("/api/decisions/two-futures", json=Q)
    assert r.status_code == 200, r.text
    d = r.json()
    assert [f["option"] for f in d["futures"]] == Q["options"]
    assert d["gut_question"] == "What does your gut say?"
    # No recommendation field anywhere: not in the schema, not in the response.
    for bad in ("recommendation", "recommended", "best", "pick", "choice"):
        assert bad not in json.dumps(TWO_FUTURES_SCHEMA) and bad not in d
    assert "you should choose" not in json.dumps(d).lower()  # the fake writes one; it is removed
    assert d["summary"]["risks"][0] == "Munich: feeling stuck."
    sent = fake_ai.calls[-1]["system"]
    assert "Become head nurse" in sent and "4711" not in sent and "NEVER recommend" in sent


def test_two_futures_needs_two_or_three_options(unlocked, fake_ai):
    client, _, _ = unlocked
    assert client.post("/api/decisions/two-futures", json={**Q, "options": ["Only one"]}).status_code == 422
    r = client.post("/api/decisions/two-futures", json={**Q, "options": ["A", "  "]})
    assert r.status_code == 400


def test_saving_creates_followups_that_appear_when_due(unlocked, fake_ai):
    client, state, _ = unlocked
    s = state.session
    r = client.post(
        "/api/decisions",
        json={**Q, "chosen": "Move to Hamburg", "reason": "New start", "expectation": "Happier", "confidence": 70},
    )
    assert r.status_code == 200, r.text
    d = r.json()
    dues = [datetime.fromisoformat(x) for x in d["follow_up_dates"]]
    now = datetime.now(UTC)
    assert [round((x - now) / timedelta(days=1)) for x in dues] == [30, 182]
    assert len(d["followups"]) == 2
    assert client.get("/api/decisions/followups/due").json()["followups"] == []
    soon = dec.due_followups(s.store, now + timedelta(days=31))
    assert len(soon) == 1 and soon[0]["chosen"] == "Move to Hamburg"
    assert len(dec.due_followups(s.store, now + timedelta(days=200))) == 2
    # A decision training example (pending review) was created.
    ex = s.store.q("SELECT type, status FROM training_examples WHERE type='decision'")
    assert ex == [{"type": "decision", "status": "pending"}]
    assert client.post("/api/decisions", json={**Q, "chosen": "Berlin"}).status_code == 400


def test_answering_a_followup_and_configurable_days(unlocked, fake_ai):
    client, state, _ = unlocked
    s = state.session
    assert client.patch("/api/settings", json={"decision_followup_days": [7]}).status_code == 200
    d = client.post("/api/decisions", json={**Q, "chosen": "Stay in Munich", "confidence": 90}).json()
    assert len(d["followups"]) == 1
    fid = d["followups"][0]["id"]
    s.store.x("UPDATE decision_followups SET due_at=? WHERE id=?", ("2000-01-01T00:00:00+00:00", fid))
    due = client.get("/api/decisions/followups/due").json()["followups"]
    assert [x["id"] for x in due] == [fid]
    r = client.post(
        f"/api/decisions/followups/{fid}", json={"outcome": "Good, but rent hurts", "matched_expectation": 0.6}
    )
    assert r.status_code == 200 and r.json()["outcome"] == "Good, but rent hurts"
    assert client.get("/api/decisions/followups/due").json()["followups"] == []
    assert (
        client.post(f"/api/decisions/followups/{fid}", json={"outcome": "x", "matched_expectation": 1}).status_code
        == 400
    )
    assert client.patch("/api/settings", json={"decision_followup_days": [0]}).status_code == 400


def test_patterns_only_after_five_checked_back_decisions(unlocked, fake_ai):
    client, state, _ = unlocked
    s = state.session
    for i in range(5):
        d = dec.save_decision(s.store, {**Q, "question": f"Decision {i}", "chosen": "Stay in Munich", "confidence": 30})
        p = client.get("/api/decisions").json()["patterns"]
        assert p["available"] is False and p["checked"] == i
        dec.answer_followup(s.store, d["followups"][0]["id"], "Went great", 0.9)
    p = client.get("/api/decisions").json()["patterns"]
    assert p["available"] is True and p["tendency"] == "pessimistic" and p["avg_confidence"] == 30


def test_delete_decision(unlocked, fake_ai):
    client, _, _ = unlocked
    d = client.post("/api/decisions", json=Q).json()
    assert client.delete(f"/api/decisions/{d['id']}").status_code == 200
    assert client.get("/api/decisions").json()["decisions"] == []
