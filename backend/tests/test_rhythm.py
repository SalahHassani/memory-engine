"""Phase 3 step 5: morning check-in, evening reflection, weekly review. Synthetic data."""

from app.daily import rhythm
from app.db.store import today_local
from app.goals.service import create_goal


def test_morning_checkin_shows_goal_steps_and_saves_a_checkin_entry(unlocked, fake_ai):
    client, state, _ = unlocked
    s = state.session
    create_goal(s.store, {"title": "Reach German B2", "next_step": "Book the telc exam"})
    m = client.get("/api/daily/morning").json()
    assert m["question"].startswith("What's the one thing")
    assert m["goal_steps"] == [{"goal": "Reach German B2", "next_step": "Book the telc exam"}]
    assert m["done"] is False and m["yesterday"] is None
    e = client.post("/api/daily/checkin", json={"text": "Finish the vocab list"}).json()
    assert e["kind"] == "checkin"
    m = client.get("/api/daily/morning").json()
    assert m["done"] is True and m["intention"] == "Finish the vocab list"


def test_evening_questions_come_from_today_and_reflection_runs_process_today(unlocked, fake_ai):
    client, state, _ = unlocked
    s = state.session
    client.post("/api/daily/checkin", json={"text": "Finish the vocab list"})
    create_goal(s.store, {"title": "Reach German B2"})
    ev = client.get("/api/daily/evening").json()
    qs = ev["questions"]
    assert 2 <= len(qs) <= 3 and ev["done"] is False
    assert "Finish the vocab list" in qs[0] and "Reach German B2" in qs[1]
    r = client.post(
        "/api/daily/reflection",
        json={"answers": [{"question": qs[0], "answer": "Did half of it"}, {"question": qs[1], "answer": ""}]},
    ).json()
    assert r["saved"] == 1 and "Saved 1 reflections" in r["summary"]
    assert s.store.one("SELECT day FROM daily_reports WHERE day=?", (today_local(),))  # Process today ran
    assert client.get("/api/daily/evening").json()["done"] is True
    rows = s.store.q("SELECT kind, text FROM entries WHERE kind='reflection'")
    assert rows[0]["text"].endswith("Did half of it")


def test_weekly_review_is_saved_and_listed(unlocked, fake_ai):
    client, state, _ = unlocked
    s = state.session
    s.store.add_fact("me", "lives_in", "Munich", status="confirmed", topic="places")
    s.store.add_fact("me", "has_pin", "PIN 4711", status="confirmed", sensitivity="secret", topic="other")
    w = client.get("/api/daily/weekly").json()
    assert w["question"] == "What do you want next week to look like?"
    assert w["top_memories"] == ["me lives in Munich"]  # never secret
    assert w["week_start"] == rhythm.week_start(today_local())
    saved = client.post("/api/daily/weekly", json={"answer": "More walks, less screen"}).json()
    assert saved["answer"] == "More walks, less screen"
    reps = client.get("/api/daily/weekly/reports").json()
    assert len(reps) == 1 and reps[0]["answer"] == "More walks, less screen"
    client.post("/api/daily/weekly", json={"answer": "Updated"})
    assert [r["answer"] for r in client.get("/api/daily/weekly/reports").json()] == ["Updated"]


def test_german_texts(unlocked, fake_ai):
    client, _, _ = unlocked
    client.patch("/api/settings", json={"language": "de"})
    assert client.get("/api/daily/morning").json()["question"].startswith("Was ist das eine")
