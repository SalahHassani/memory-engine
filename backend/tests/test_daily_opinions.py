"""Daily Question, Opinion Cards and the values profile (Phase 4 spec 3.2, 3.4, 14)."""

import json
from datetime import date, timedelta

from app.ai.ollama_client import OllamaClient
from app.collect import daily, opinions
from tests.test_ollama import fake_ollama, refuse_all


def _no_local(state):
    state.session.local_ai = OllamaClient(state.session.store, transport=refuse_all())


def _examples(store):
    return store.q("SELECT * FROM training_examples ORDER BY id")


# ---- Daily Question ------------------------------------------------------------------
def test_daily_question_is_stable_for_the_day_and_answer_becomes_entry(unlocked):
    client, state, _ = unlocked
    _no_local(state)
    q1 = client.get("/api/daily-question").json()["question"]
    assert q1 and q1["text"].endswith("?") and q1["status"] == "open"
    assert client.get("/api/daily-question").json()["question"]["id"] == q1["id"]

    r = client.post(f"/api/daily-question/{q1['id']}/answer", json={"text": "Fresh bread at my grandmother's."})
    assert r.status_code == 200, r.text
    entry = r.json()["entry"]
    assert entry["kind"] == "daily_question" and entry["context"] == q1["text"]
    assert client.get("/api/daily-question").json()["question"]["status"] == "answered"
    assert client.post(f"/api/daily-question/{q1['id']}/answer", json={"text": "again"}).status_code == 409
    assert client.post("/api/daily-question/9999/skip").status_code == 404


def test_daily_question_never_repeats_and_rotates_areas(unlocked):
    _, state, _ = unlocked
    s = state.session
    _no_local(state)
    s.store.x(
        "INSERT INTO interview_questions (area, text, language, source, created_at) VALUES (?,?,?,?,?)",
        ("childhood", daily.BANK["en"]["childhood"][0], "en", "bank", "2026-01-01T00:00:00+00:00"),
    )
    start = date(2026, 1, 1)
    seen, areas = set(), []
    bank_size = sum(len(v) for v in daily.BANK["en"].values())
    for i in range(bank_size + 3):
        q = daily.today(s, (start + timedelta(days=i)).isoformat())
        if q is None:
            break
        assert q["text"] not in seen
        seen.add(q["text"])
        areas.append(q["area"])
    assert daily.BANK["en"]["childhood"][0] not in seen  # asked in an interview already
    assert len(seen) == bank_size - 1  # bank used up, local model unreachable: no question
    first_week = areas[: daily.ROTATION_DAYS]
    assert len(set(first_week)) == len(first_week)  # no area twice within a week


def test_daily_question_from_local_model_when_bank_is_used_up(unlocked):
    _, state, _ = unlocked
    s = state.session
    for i, (area, qs) in enumerate(daily.BANK["en"].items()):
        for j, q in enumerate(qs):
            s.store.x(
                "INSERT INTO daily_questions (day, area, language, text) VALUES (?,?,?,?)",
                (f"2025-{i + 1:02d}-{j + 1:02d}" if i < 12 else f"2024-{i - 11:02d}-{j + 1:02d}", area, "en", q),
            )
    seen: list = []
    reply = {"question": "Which sound makes you feel at home?"}
    s.local_ai = OllamaClient(s.store, transport=fake_ollama(reply, seen=seen))
    q = daily.today(s, "2026-03-01")
    assert q["text"] == reply["question"] and q["source"] == "local"
    assert len(seen) == 1  # local Ollama only


# ---- Opinion Cards ---------------------------------------------------------------------
def test_deck_interleaves_areas_and_uses_the_language(unlocked):
    client, state, _ = unlocked
    _no_local(state)
    cards = client.get("/api/opinions/deck").json()["cards"]
    assert len(cards) == opinions.DECK_SIZE
    assert all(c["language"] == "en" for c in cards)
    first = [c["area"] for c in cards[:8]]
    assert len(set(first)) == len(first)  # round robin over areas
    client.patch("/api/settings", json={"language": "de"})
    assert client.get("/api/opinions/deck").json()["cards"][0]["language"] == "de"


def test_opinion_taps_without_why_never_become_examples(unlocked):
    client, state, _ = unlocked
    _no_local(state)
    store = state.session.store
    entries_before = store.one("SELECT COUNT(*) n FROM entries")["n"]
    for c in client.get("/api/opinions/deck").json()["cards"]:
        ans = "agree" if c["kind"] == "statement" else "a"
        assert client.post(f"/api/opinions/cards/{c['id']}/answer", json={"answer": ans}).status_code == 200
    # a "why" that is too short to say anything is a tap too
    c = client.get("/api/opinions/deck").json()["cards"][0]
    client.post(f"/api/opinions/cards/{c['id']}/answer", json={"answer": "skip", "why": "because I really think so"})
    assert _examples(store) == []
    assert store.one("SELECT COUNT(*) n FROM entries")["n"] == entries_before
    prof = client.get("/api/opinions/profile").json()
    assert prof["count"] == opinions.DECK_SIZE and prof["version"]


def test_opinion_with_why_becomes_own_words_example_without_generator(unlocked):
    client, state, _ = unlocked
    _no_local(state)
    store = state.session.store
    store.add_fact("me", "has_sister", "Lena (sister)", topic="people", status="confirmed")
    calls_before = len(state.session.ai.client.messages.calls) if hasattr(state.session.ai, "client") else None
    card = next(c for c in client.get("/api/opinions/deck").json()["cards"] if c["kind"] == "statement")
    why = "Lena taught me that people mostly mean well."
    r = client.post(f"/api/opinions/cards/{card['id']}/answer", json={"answer": "agree", "why": why})
    assert r.status_code == 200, r.text
    ex = _examples(store)
    assert len(ex) == 1
    e = ex[0]
    assert (e["source_kind"], e["generator"], e["origin_quality"], e["status"]) == (
        "opinion",
        "none",
        "own_words",
        "pending",
    )
    msgs = json.loads(e["messages_json"])
    assert card["text"] in msgs[1]["content"]
    assert msgs[2]["content"].startswith("I agree.") and "Lena" not in msgs[2]["content"]
    entry = store.one("SELECT * FROM entries WHERE id=?", (r.json()["entry_id"],))
    assert entry["kind"] == "opinion" and entry["examples_generated_at"]
    if calls_before is not None:
        assert not any(
            "examples" in json.dumps(c).lower() for c in state.session.ai.client.messages.calls[calls_before:]
        )


def test_profile_edit_and_remove_make_versions_but_no_examples(unlocked):
    client, state, _ = unlocked
    _no_local(state)
    card = next(c for c in client.get("/api/opinions/deck").json()["cards"] if c["kind"] == "choice")
    client.post(f"/api/opinions/cards/{card['id']}/answer", json={"answer": "a"})
    v1 = client.get("/api/opinions/profile").json()
    assert v1["areas"][0]["items"][0]["label"] == card["option_a"]
    v2 = client.put(f"/api/opinions/profile/{card['id']}", json={"answer": "b", "why": "ignored on edit"}).json()
    assert v2["version"] > v1["version"] and v2["areas"][0]["items"][0]["label"] == card["option_b"]
    v3 = client.put(f"/api/opinions/profile/{card['id']}", json={"answer": "skip"}).json()
    assert v3["count"] == 0
    versions = client.get("/api/opinions/profile/versions").json()["versions"]
    assert [v["count"] for v in versions] == [0, 1, 1]
    old = client.get(f"/api/opinions/profile/versions/{v1['version']}").json()["items"]
    assert old[0]["answer"] == "a"
    assert _examples(state.session.store) == []
    assert client.put(f"/api/opinions/profile/{card['id']}", json={"answer": "agree"}).status_code == 422


def test_local_cards_for_weak_areas_only_from_ollama(unlocked):
    _, state, _ = unlocked
    s = state.session
    opinions.seed_bank(s.store)
    seen: list = []
    reply = {
        "cards": [
            {"kind": "choice", "text": "Mountains or sea?", "option_a": "Mountains", "option_b": "Sea"},
            {"kind": "statement", "text": "Tea or coffee?"},  # already in the bank
            {"kind": "choice", "text": "Cats or dogs?"},  # options missing
        ]
    }
    s.local_ai = OllamaClient(s.store, transport=fake_ollama(reply, seen=seen))
    assert opinions.generate_cards(s, "en", n_areas=1)["added"] == 1
    assert seen and s.store.one("SELECT origin FROM opinion_cards WHERE text='Mountains or sea?'")["origin"] == "local"
    _no_local(state)
    assert opinions.generate_cards(s, "en")["added"] == 0
