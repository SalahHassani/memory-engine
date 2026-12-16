"""Writing Practice (Phase 4 spec 3.3, 14)."""

import json

from app.ai.ollama_client import OllamaClient
from app.collect import practice
from tests.test_ollama import fake_ollama, refuse_all


def test_three_a_day_adapted_to_my_life_and_never_repeated(unlocked):
    client, state, _ = unlocked
    s = state.session
    s.local_ai = OllamaClient(s.store, transport=refuse_all())
    s.store.add_fact("me", "works_as", "app designer", topic="work", status="confirmed")
    s.store.add_fact("me", "lives_in", "Leipzig", topic="places", status="confirmed")
    seen = set()
    for d in range(1, 6):
        items = practice.today(s, f"2026-03-0{d}")["items"]
        assert len(items) == practice.PER_DAY
        assert len({i["scenario_id"] for i in items}) == practice.PER_DAY
        for i in items:
            assert i["scenario_id"] not in seen
            seen.add(i["scenario_id"])
            assert "{job}" not in i["message"] and "{city}" not in i["message"] + i["sender"]
    assert practice.today(s, "2026-03-01")["items"][0]["scenario_id"] in seen  # same day: same set
    msgs = " ".join(
        i["message"] + i["sender"] for d in range(1, 6) for i in practice.today(s, f"2026-03-0{d}")["items"]
    )
    assert "app designer" in msgs and "Leipzig" in msgs
    assert practice.today(s, "2026-03-06")["items"] == []  # bank used up, no local model


def test_practice_reply_is_gold_own_words_without_generator(unlocked, fake_ai):
    client, state, _ = unlocked
    seen_local: list = []
    state.session.local_ai = OllamaClient(
        state.session.store, transport=fake_ollama({"scenarios": []}, seen=seen_local)
    )
    state.session.store.add_fact("me", "has_sister", "Mia (sister)", topic="people", status="confirmed")
    item = client.get("/api/practice/today").json()["items"][0]
    calls_before, local_before = len(fake_ai.calls), len(seen_local)
    r = client.post(f"/api/practice/{item['id']}/reply", json={"reply": "Sure, Mia will be home on Tuesday. Thanks!"})
    assert r.status_code == 200, r.text
    assert len(fake_ai.calls) == calls_before and len(seen_local) == local_before  # no model involved
    ex = state.session.store.one("SELECT * FROM training_examples WHERE id=?", (r.json()["example_id"],))
    assert (ex["type"], ex["source_kind"], ex["origin_quality"], ex["gold"], ex["generator"]) == (
        "style", "practice", "own_words", 1, "none")  # fmt: skip
    msgs = json.loads(ex["messages_json"])
    assert item["message"] in msgs[1]["content"]
    assert msgs[2]["content"].startswith("Sure, my sister will be home") and "Mia" not in msgs[2]["content"]
    assert client.post(f"/api/practice/{item['id']}/reply", json={"reply": "again again"}).status_code == 422
    assert client.get("/api/practice/today").json()["stats"]["answered"] == 1


def test_too_short_reply_and_skip(unlocked):
    client, state, _ = unlocked
    state.session.local_ai = OllamaClient(state.session.store, transport=refuse_all())
    items = client.get("/api/practice/today").json()["items"]
    assert client.post(f"/api/practice/{items[0]['id']}/reply", json={"reply": "ok"}).status_code == 422
    assert client.post(f"/api/practice/{items[1]['id']}/skip").json() == {"ok": True}
    assert client.post("/api/practice/999/skip").status_code == 404
    assert state.session.store.q("SELECT id FROM training_examples") == []


def test_local_scenarios_only_from_ollama_and_deduped(unlocked):
    _, state, _ = unlocked
    s = state.session
    practice.seed_bank(s.store)
    seen: list = []
    reply = {
        "scenarios": [
            {
                "channel": "email",
                "sender": "Your gym",
                "message": "Your membership renews next month. Want to keep it?",
            },
            {"channel": "fax", "sender": "Old office", "message": "Please confirm receipt of this document."},
            {"channel": "sms", "sender": "x", "message": "too short"},
        ]
    }
    s.local_ai = OllamaClient(s.store, transport=fake_ollama(reply, seen=seen))
    assert practice.generate_scenarios(s, "en")["added"] == 1
    assert practice.generate_scenarios(s, "en")["added"] == 0  # duplicate
    assert len(seen) == 2
