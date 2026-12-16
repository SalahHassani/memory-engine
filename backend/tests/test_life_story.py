"""Life Story chapters (Phase 4 spec 3.1)."""

import json

from app.ai.ollama_client import OllamaClient
from app.collect import life_story
from tests.test_ollama import fake_ollama, refuse_all


def test_chapters_progress_pause_and_resume(unlocked):
    client, state, _ = unlocked
    chs = client.get("/api/life-story").json()["chapters"]
    assert len(chs) == 15 and all(5 <= c["total"] <= 15 for c in chs)
    assert chs[0]["status"] == "not_started" and chs[0]["progress"] == 0
    r = client.post("/api/life-story/childhood/answer", json={"index": 0, "text": "In a small town near Leipzig."})
    assert r.status_code == 200, r.text
    r = client.post("/api/life-story/childhood/answer", json={"index": 1, "skip": True}).json()
    assert r["status"] == "in_progress" and r["next_index"] == 2 and r["progress"] == round(100 * 2 / 7)
    # pause: reload later and pick up at the next question
    again = client.get("/api/life-story/childhood").json()
    assert again["next_question"] == life_story.QUESTIONS["en"]["childhood"][2]
    assert client.post("/api/life-story/childhood/answer", json={"index": 0, "text": "x"}).status_code == 409
    assert client.post("/api/life-story/nope/answer", json={"index": 0, "text": "x"}).status_code == 404
    assert client.post("/api/life-story/childhood/answer", json={"index": 2, "text": "  "}).status_code == 422


def test_answers_become_story_examples_but_secret_ones_do_not(unlocked, fake_ai):
    client, state, _ = unlocked
    store = state.session.store
    store.add_fact("me", "has_sister", "Mia (sister)", topic="people", status="confirmed")
    before = len(fake_ai.calls)
    client.post("/api/life-story/family/answer", json={"index": 0, "text": "My parents, Mia and our dog Bruno."})
    client.post(
        "/api/life-story/family/answer",
        json={"index": 4, "text": "Something nobody should ever read about.", "sensitivity": "secret"},
    )
    ex = store.q("SELECT * FROM training_examples")
    assert len(ex) == 1
    e = ex[0]
    assert (e["type"], e["source_kind"], e["origin_quality"], e["generator"]) == (
        "story",
        "life_story",
        "own_words",
        "none",
    )
    assert "Mia" not in json.loads(e["messages_json"])[2]["content"]
    entries = store.q("SELECT kind, sensitivity, examples_generated_at FROM entries WHERE kind='life_story'")
    assert len(entries) == 2 and {x["sensitivity"] for x in entries} == {"normal", "secret"}
    assert all(x["examples_generated_at"] for x in entries)  # the generator never re-uses them
    assert not any("examples" in json.dumps(c).lower() for c in fake_ai.calls[before:])


def _answer_all(client, key="food"):
    for i in range(6):
        client.post(
            f"/api/life-story/{key}/answer", json={"index": i, "text": f"Answer {i} about lentil soup and Sundays."}
        )


def test_summary_written_myself_is_own_words_and_a_story_memory(unlocked):
    client, state, _ = unlocked
    store = state.session.store
    _answer_all(client)
    assert client.get("/api/life-story/food").json()["status"] == "summary"
    assert client.post("/api/life-story/food/summary", json={"text": "Too short."}).status_code == 409
    text = "Food for me is Sunday lentil soup at my grandmother's table, slow and warm and always too much."
    r = client.post("/api/life-story/food/summary", json={"text": text}).json()
    assert r["status"] == "done" and r["progress"] == 100
    ep = store.one("SELECT * FROM episodes ORDER BY id DESC LIMIT 1")
    assert ep["summary"].startswith("Food: ") and "lentil soup" in ep["summary"]
    ex = store.one("SELECT * FROM training_examples ORDER BY id DESC LIMIT 1")
    assert ex["origin_quality"] == "own_words" and ex["type"] == "story"
    summary_entry = store.one("SELECT * FROM entries ORDER BY id DESC LIMIT 1")
    assert summary_entry["context"] == "Life Story: Food (summary)"
    assert client.post("/api/life-story/food/summary", json={"text": text}).status_code == 409


def test_local_draft_marks_origin(unlocked):
    client, state, _ = unlocked
    s = state.session
    seen: list = []
    draft = "I grew up on lentil soup and Sunday dinners. Cooking is how I say I care, and I still make it for friends."
    s.local_ai = OllamaClient(s.store, transport=fake_ollama({"summary": draft}, seen=seen))
    assert client.post("/api/life-story/food/draft").status_code == 409  # nothing answered yet
    _answer_all(client)
    assert client.post("/api/life-story/food/draft").json()["draft"] == draft
    assert len(seen) == 1 and "<user_data>" in seen[0]["messages"][-1]["content"]
    client.post("/api/life-story/food/summary", json={"text": draft})
    assert (
        s.store.one("SELECT origin_quality FROM training_examples ORDER BY id DESC LIMIT 1")["origin_quality"]
        == "generated"
    )
    _answer_all(client, "music")
    client.post("/api/life-story/music/draft")
    client.post("/api/life-story/music/summary", json={"text": draft + " Music too, mostly old jazz records."})
    assert (
        s.store.one("SELECT origin_quality FROM training_examples ORDER BY id DESC LIMIT 1")["origin_quality"]
        == "light_edit"
    )
    s.local_ai = OllamaClient(s.store, transport=refuse_all())
    _answer_all(client, "places")
    assert client.post("/api/life-story/places/draft").status_code == 409


def test_dictation_returns_text_and_stores_nothing(unlocked):
    client, state, _ = unlocked
    media_before = state.session.store.one("SELECT COUNT(*) n FROM media")["n"]
    r = client.post("/api/life-story/dictate", files={"audio": ("a.webm", b"fake-audio", "audio/webm")})
    assert r.status_code == 200 and r.json()["text"]
    assert state.session.store.one("SELECT COUNT(*) n FROM media")["n"] == media_before
