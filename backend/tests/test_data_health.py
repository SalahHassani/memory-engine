"""Data Health screen (Phase 4 spec 5). Synthetic data only ("Alex Beispiel")."""

from datetime import date, timedelta

import pytest

from app.collect import practice
from app.dataset import review
from app.memory import people
from app.quality import health

SYS = {"role": "system", "content": "You are Alex Beispiel. Speak as yourself."}


@pytest.fixture
def alex(unlocked):
    client, state, _ = unlocked
    s = state.session
    s.store.set_settings({"user_name": "Alex Beispiel", "extract_on_save": False})
    return client, s


def _approve(s, n, topic="family", origin="own_words"):
    for i in range(n):
        tid = s.store.add_training_example(
            [SYS, {"role": "user", "content": f"q{i}"}, {"role": "assistant", "content": "a"}],
            "opinion", topic=topic, origin_quality=origin,
        )  # fmt: skip
        review.approve(s.store, tid)


def test_empty_health_is_honest(alex):
    client, _ = alex
    h = client.get("/api/data-health").json()
    assert h["totals"]["entries"] == 0 and h["totals"]["own_words_ratio"] is None
    assert len(h["weekly"]) == health.WEEKS and h["weekly"][-1]["total"] == 0
    assert h["meter"]["weeks_to_trial"] is None  # no pace yet: no made-up estimate
    assert set(h["sources"]) >= {"journal", "voice", "photo", "life_story", "opinions", "practice", "imports", "chat"}


def test_totals_growth_meter_and_pace(alex):
    client, s = alex
    s.store.add_media("m1", "voice", "x", "h", "audio/webm", duration=150)
    s.store.add_entry("voice", "Walked to the river.", media_id="m1")
    s.store.add_entry("text", "Night shift again.")
    s.store.add_entry("photo", "Sunset")
    old = (date.today() - timedelta(weeks=3)).isoformat() + "T12:00:00Z"
    s.store.add_entry("text", "Older note", created_at=old)
    _approve(s, 8)
    _approve(s, 2, origin="generated")
    h = client.get("/api/data-health").json()
    t = h["totals"]
    assert (t["entries"], t["voice_minutes"], t["photos"], t["approved"]) == (4, 2.5, 1, 10)
    assert t["own_words_ratio"] == 0.8
    this_week = h["weekly"][-1]["by_source"]
    assert (this_week["journal"], this_week["voice"], this_week["photo"]) == (1, 1, 1)
    assert sum(w["by_source"]["journal"] for w in h["weekly"]) == 2
    m = h["meter"]
    assert m["per_week"] == 2.5 and m["weeks_to_trial"] == 116 and m["weeks_to_recommended"] == 396


def test_suggestions_weak_area_practice_one_tap(alex):
    client, s = alex
    practice.seed_bank(s.store)
    _approve(s, 5, topic="work")
    people.add(s.store, "Lena", "sister")
    h = client.get("/api/data-health").json()
    assert h["people"]["total"] == 1 and h["people"]["untold"] == 1 and "Lena" not in str(h["people"])
    sug = h["suggestions"]
    assert sug[0]["kind"] in ("practice", "interview") and sug[0]["area"] != "work"
    assert any(x["kind"] == "people" for x in sug)
    area = next(x["area"] for x in sug if x["kind"] == "practice")
    r = client.post("/api/practice/focus", json={"area": area}).json()
    assert 1 <= r["added"] <= 3 and len(r["items"]) == r["added"]
    assert client.post("/api/practice/focus", json={"area": "nope"}).status_code == 422


def test_low_own_words_suggests_own_words_first(alex):
    client, s = alex
    _approve(s, 1)
    _approve(s, 3, origin="generated")
    assert client.get("/api/data-health").json()["suggestions"][0] == {"kind": "own_words", "ratio": 0.25}
