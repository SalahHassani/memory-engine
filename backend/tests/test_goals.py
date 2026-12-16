"""Phase 3 step 2: goals, suggestions from entries, links. Synthetic data only."""

import pytest

from app.goals import service as goals


def test_create_edit_and_delete_a_goal(unlocked):
    client, _, _ = unlocked
    r = client.post(
        "/api/goals",
        json={
            "title": "Reach German B2",
            "why": "So I can work as a nurse here",
            "area": "learning",
            "target_date": "2027-06-30",
            "next_step": "Book the telc exam",
        },
    )
    assert r.status_code == 200
    g = r.json()
    assert g["status"] == "active" and g["area"] == "learning"
    g2 = client.patch(f"/api/goals/{g['id']}", json={"status": "paused", "next_step": ""}).json()
    assert g2["status"] == "paused" and g2["next_step"] == "" and g2["title"] == "Reach German B2"
    assert client.patch(f"/api/goals/{g['id']}", json={"status": "someday"}).status_code == 400
    assert client.patch(f"/api/goals/{g['id']}", json={"target_date": "next year"}).status_code == 400
    assert client.post("/api/goals", json={"title": "  "}).status_code == 400
    assert client.get("/api/goals").json()["goals"][0]["id"] == g["id"]
    assert client.delete(f"/api/goals/{g['id']}").status_code == 200
    assert client.get("/api/goals").json()["goals"] == []


def _goal_fact(store, mentions: int, obj="learn German for B2", sensitivity="normal"):
    f = store.add_fact("me", "wants_to", obj, topic="goals", status="suggested", sensitivity=sensitivity)
    for i in range(mentions - 1):
        store.update_fact(f["id"], actor="system", note=f"reinforced by entry {100 + i}", confidence=0.8)
    return f


def test_goal_suggestions_are_only_saved_after_confirmation(unlocked):
    client, state, _ = unlocked
    store = state.session.store
    _goal_fact(store, 1, "run a marathon")  # mentioned once: not suggested
    f = _goal_fact(store, 4)
    _goal_fact(store, 3, "my bank PIN goal", sensitivity="secret")  # secret: never suggested
    sugg = client.get("/api/goals/suggestions").json()
    assert sugg == [{"fact_id": f["id"], "title": "Learn German for B2", "mentions": 4, "area": "other"}]
    assert store.q("SELECT * FROM goals") == []  # nothing saved yet
    g = client.post(f"/api/goals/suggestions/{f['id']}/accept", json={"area": "learning"}).json()
    assert g["title"] == "Learn German for B2" and g["area"] == "learning" and g["source_fact_id"] == f["id"]
    assert client.get("/api/goals/suggestions").json() == []
    assert client.post(f"/api/goals/suggestions/{f['id']}/accept").status_code == 404  # only once


def test_dismissed_suggestions_stay_away(unlocked):
    client, state, _ = unlocked
    f = _goal_fact(state.session.store, 2)
    client.post(f"/api/goals/suggestions/{f['id']}/dismiss")
    assert client.get("/api/goals/suggestions").json() == []
    assert state.session.store.q("SELECT * FROM goals") == []


@pytest.fixture
def linking(unlocked):
    client, state, config = unlocked
    object.__setattr__(config, "goal_link_similarity", 0.3)  # the test hash embedder scores lower than e5
    return client, state


def test_new_entries_are_linked_to_goals_as_suggestions(linking):
    client, state = linking
    g = client.post("/api/goals", json={"title": "German B2 exam", "why": "learn German vocabulary every day"}).json()
    e1 = client.post("/api/entries", json={"text": "Learned German vocabulary for the B2 exam today."}).json()
    client.post("/api/entries", json={"text": "Pizza with Sam, watched football."})
    got = client.get("/api/goals").json()["goals"][0]
    assert [x["entry_id"] for x in got["links"]] == [e1["id"]]
    assert got["links"][0]["status"] == "suggested"
    assert got["progress"] == {"linked_entries": 0, "suggested_links": 1, "last_activity": None}
    got = client.put(f"/api/goals/{g['id']}/links/{e1['id']}", json={"status": "confirmed"}).json()
    assert got["progress"]["linked_entries"] == 1 and got["progress"]["last_activity"]


def test_unlinked_entries_stay_unlinked(linking):
    client, state = linking
    g = client.post("/api/goals", json={"title": "German B2 exam", "why": "learn German vocabulary"}).json()
    e = client.post("/api/entries", json={"text": "German vocabulary again for B2."}).json()
    assert client.put(f"/api/goals/{g['id']}/links/{e['id']}", json={"status": "unlinked"}).status_code == 200
    s = state.session
    goals.link_entry(s.store, s.retriever.embedder, s.store.get_entry(e["id"]), 0.0)  # e.g. Process today again
    assert client.get("/api/goals").json()["goals"][0]["links"] == []


def test_paused_goals_get_no_link_suggestions(linking):
    client, _ = linking
    g = client.post("/api/goals", json={"title": "German B2 exam", "status": "paused"}).json()
    client.post("/api/entries", json={"text": "German B2 exam practice."})
    assert client.get("/api/goals").json()["goals"][0]["links"] == []
    assert g["status"] == "paused"


def test_goals_are_in_the_encrypted_backup(unlocked):
    client, state, _ = unlocked
    client.post("/api/goals", json={"title": "Reach German B2"})
    tables = {r["name"] for r in state.session.store.q("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"goals", "goal_links", "goal_suggestion_decisions"} <= tables  # same SQLCipher DB as everything else
