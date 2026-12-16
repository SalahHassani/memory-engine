"""Home Today panel, global search and onboarding flag (Phase 4 spec 6). Synthetic data only."""

import pytest

from app.dataset import review
from app.db.store import today_local

SYS = {"role": "system", "content": "You are Alex Beispiel. Speak as yourself."}


@pytest.fixture
def alex(unlocked):
    client, state, _ = unlocked
    s = state.session
    s.store.set_settings({"user_name": "Alex Beispiel", "extract_on_save": False})
    return client, s


def test_today_counts_captures_streak_and_suggests_one_activity(alex):
    client, s = alex
    t = client.get("/api/daily/today-panel").json()
    assert t["captures"] == 0 and t["streak"] == 0
    assert t["suggestion"]["kind"] == "cards"  # the card bank is there from the start
    client.post("/api/entries", json={"text": "Night shift again, calm ward."})
    card = client.get("/api/opinions/deck").json()["cards"][0]
    client.post(
        f"/api/opinions/cards/{card['id']}/answer", json={"answer": "agree" if card["kind"] == "statement" else "a"}
    )
    t = client.get("/api/daily/today-panel").json()
    assert t["captures"] == 2 and t["streak"] == 1
    for i in range(6):
        s.store.add_training_example([SYS, {"role": "user", "content": f"q{i}"}, {"role": "assistant", "content": "a"}], "opinion")  # fmt: skip
    assert client.get("/api/daily/today-panel").json()["suggestion"] == {"kind": "review", "n": 6}
    client.get("/api/practice/today")
    assert client.get("/api/daily/today-panel").json()["suggestion"]["kind"] == "practice"
    assert t["day"] == today_local()


def test_global_search_groups_by_meaning_and_word(alex):
    client, s = alex
    client.post("/api/entries", json={"text": "Bought a new bike for the commute to the hospital."})
    client.post("/api/goals", json={"title": "Ride the bike to work twice a week", "area": "health"})
    client.post("/api/decisions", json={"question": "Which bike should I buy?", "options": ["city bike", "e-bike"],
                                        "chosen": "city bike"})  # fmt: skip
    tid = s.store.add_training_example(
        [SYS, {"role": "user", "content": "How do you get to work?"},
         {"role": "assistant", "content": "By bike, almost always, unless it snows."}], "habit", topic="work")  # fmt: skip
    review.approve(s.store, tid)
    r = client.get("/api/search/all", params={"q": "bike"}).json()
    g = r["groups"]
    assert g["entries"][0]["id"].startswith("entry:") and "bike" in g["entries"][0]["text"]
    assert g["goals"][0]["text"].startswith("Ride the bike")
    assert g["decisions"][0]["text"] == "Which bike should I buy?"
    assert g["examples"][0]["id"] == tid and g["examples"][0]["title"] == "How do you get to work?"
    assert client.get("/api/search/all", params={"q": "   "}).json()["groups"] == {}
    assert "zebra" not in str(client.get("/api/search/all", params={"q": "zebra"}).json()["groups"].get("goals", ""))


def test_onboarding_flag_is_a_setting(alex):
    client, _ = alex
    assert client.patch("/api/settings", json={"onboarding_done": True}).status_code == 200
    assert client.get("/api/settings").json().get("onboarding_done") is True
