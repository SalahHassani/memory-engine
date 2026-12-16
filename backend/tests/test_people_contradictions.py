"""Smarter follow-ups, contradictions and the people map (Phase 4 spec 3.5, 14)."""

import json
from pathlib import Path

from app.collect import followups
from app.dataset.generator import Backend, generate_for_source, pending_sources
from app.memory import contradictions, people
from app.memory.facts import ExtractedFact, merge_fact
from tests.test_dataset_generation import ScriptedClient, ex

FIXTURE = json.loads((Path(__file__).parent / "fixtures" / "alex_contradictions.json").read_text())


def _merge(store, f):
    s, r, o, t = f
    return merge_fact(store, ExtractedFact(s, r, o, topic=t, confidence=0.7), None)[1]


def _seed(store):
    for f in FIXTURE["earlier"]:
        fact = _merge(store, f)
        store.update_fact(fact["id"], status="confirmed")


# ---- contradictions -------------------------------------------------------------------
def test_contradiction_detection_on_fixtures(unlocked):
    _, state, _ = unlocked
    store = state.session.store
    _seed(store)
    for item in FIXTURE["later"]:
        before = store.one("SELECT COUNT(*) n FROM contradictions")["n"]
        new = _merge(store, item["fact"])
        rows = store.q("SELECT * FROM contradictions WHERE new_fact_id=?", (new["id"],))
        if item["contradicts"] is None:
            assert store.one("SELECT COUNT(*) n FROM contradictions")["n"] == before, item
            continue
        assert len(rows) == 1 and rows[0]["kind"] == item["kind"], item
        old = store.get_fact(rows[0]["old_fact_id"])
        assert f"{old['relation']} {old['object']}" == item["contradicts"]
    qs = contradictions.open_items(store, "en")
    assert len(qs) == 2
    assert "you live in Leipzig" in qs[0]["question"] and "you live in Berlin" in qs[0]["question"]
    assert qs[0]["question"].endswith("Did something change?")
    de = contradictions.open_items(store, "de")[0]["question"]
    assert de.startswith("Im ") and "Hat sich etwas geändert?" in de


def test_secret_facts_never_raise_a_question(unlocked):
    _, state, _ = unlocked
    store = state.session.store
    old = _merge(store, ["me", "works_at", "Firma A", "work"])
    store.update_fact(old["id"], sensitivity="secret")
    _merge(store, ["me", "works_at", "Firma B", "work"])
    assert contradictions.open_items(store) == []


def test_changed_with_my_words_becomes_correction_data(unlocked):
    client, state, _ = unlocked
    store = state.session.store
    _seed(store)
    store.add_fact("me", "has_sister", "Mia (sister)", topic="people", status="confirmed")
    _merge(store, ["me", "lives_in", "Berlin", "places"])
    item = client.get("/api/contradictions").json()["items"][0]
    r = client.post(
        f"/api/contradictions/{item['id']}",
        json={"outcome": "changed", "answer": "Yes, I moved to Berlin in May to be closer to Mia."},
    )
    assert r.status_code == 200, r.text
    assert store.get_fact(item["new"]["id"])["status"] == "confirmed"
    assert store.get_fact(item["old"]["id"])["status"] == "outdated"
    ex_row = store.one("SELECT * FROM training_examples WHERE id=?", (r.json()["example_id"],))
    assert (ex_row["type"], ex_row["source_kind"], ex_row["origin_quality"]) == (
        "correction",
        "correction",
        "own_words",
    )
    msgs = json.loads(ex_row["messages_json"])
    assert "Leipzig" in msgs[1]["content"] and "Mia" not in msgs[2]["content"] and "my sister" in msgs[2]["content"]
    assert client.post(f"/api/contradictions/{item['id']}", json={"outcome": "both"}).status_code == 409
    assert client.get("/api/contradictions").json()["items"] == []


def test_old_still_true_and_both(unlocked):
    client, state, _ = unlocked
    store = state.session.store
    _seed(store)
    _merge(store, ["me", "lives_in", "Berlin", "places"])
    _merge(store, ["me", "dislikes", "long meetings", "work"])
    first, second = client.get("/api/contradictions").json()["items"]
    client.post(f"/api/contradictions/{first['id']}", json={"outcome": "old_true"})
    assert store.get_fact(first["new"]["id"])["status"] == "rejected"
    assert store.get_fact(first["old"]["id"])["status"] == "confirmed"
    ex_row = store.one("SELECT * FROM training_examples ORDER BY id DESC LIMIT 1")
    assert "Still: you live in Leipzig" in json.loads(ex_row["messages_json"])[2]["content"]
    n = store.one("SELECT COUNT(*) n FROM training_examples")["n"]
    client.post(f"/api/contradictions/{second['id']}", json={"outcome": "both"})
    assert store.one("SELECT COUNT(*) n FROM training_examples")["n"] == n  # no example for "both"


# ---- people map ----------------------------------------------------------------------
def test_people_map_from_facts_and_by_hand_one_question_at_a_time(unlocked):
    client, state, _ = unlocked
    store = state.session.store
    store.add_fact("me", "has_sister", "Mia (sister)", topic="people", status="confirmed")
    store.add_entry("text", "Long call with Mia about her new flat.")
    client.post("/api/people", json={"display_name": "Jonas", "role": "Friend", "notes": "climbing on Tuesdays"})
    ppl = {p["display_name"]: p for p in client.get("/api/people").json()["people"]}
    assert ppl["Mia"]["role"] == "sister" and ppl["Mia"]["mentions"] == 1
    assert ppl["Jonas"]["role"] == "friend" and ppl["Jonas"]["source"] == "user"
    nxt = client.get("/api/people/next-question").json()["next"]
    assert nxt["question"] == "Tell me about Mia, your sister."
    client.post(f"/api/people/{nxt['person']['id']}/answer", json={"text": "She is two years older and very funny."})
    nxt2 = client.get("/api/people/next-question").json()["next"]
    assert nxt2["person"]["display_name"] == "Jonas"
    entry = store.one("SELECT * FROM entries WHERE context=?", (nxt["question"],))
    assert entry and entry["kind"] == "reflection"
    client.patch("/api/settings", json={"language": "de"})
    assert people.question_for(ppl["Mia"], "de") == "Erzähl mir von Mia, deine Schwester."
    # hide + restore
    assert client.delete(f"/api/people/{ppl['Jonas']['id']}").json() == {"ok": True}
    assert "Jonas" not in {p["display_name"] for p in client.get("/api/people").json()["people"]}
    client.post(f"/api/people/{ppl['Jonas']['id']}/restore")
    assert "Jonas" in {p["display_name"] for p in client.get("/api/people").json()["people"]}


def test_names_from_people_map_never_appear_in_examples(unlocked):
    client, state, _ = unlocked
    s = state.session
    s.store.set_settings({"extract_on_save": False})
    # Only on the map (no fact), and hidden: the name must still never reach an example.
    jonas = client.post("/api/people", json={"display_name": "Jonas", "role": "friend"}).json()
    client.delete(f"/api/people/{jonas['id']}")
    # generator path
    s.store.add_entry("text", "Climbing with Jonas again. I love how he never gives up on a route.")
    scripted = ScriptedClient(
        [ex("Who do you climb with?", "I climb with Jonas, he never gives up.", "habit", "friends")]
    )
    generate_for_source(s, pending_sources(s.store)[0], Backend(scripted, "m", "local"))
    assert "Jonas" not in scripted.calls[0]["messages"][0]["content"]
    # own-words path (opinion why)
    card = next(c for c in client.get("/api/opinions/deck").json()["cards"] if c["kind"] == "statement")
    client.post(f"/api/opinions/cards/{card['id']}/answer", json={"answer": "agree", "why": "Jonas showed me that."})
    texts = " ".join(r["messages_json"] for r in s.store.q("SELECT messages_json FROM training_examples"))
    assert s.store.one("SELECT COUNT(*) n FROM training_examples")["n"] == 2
    assert "Jonas" not in texts and "my friend" in texts


# ---- follow-ups ----------------------------------------------------------------------
def test_follow_up_only_on_short_answers():
    assert followups.follow_up("Coffee.", "en").startswith("You said “Coffee”.")
    long = " ".join(["word"] * 20)
    assert followups.follow_up(long) is None
    assert followups.follow_up("Short one", sensitivity="secret") is None
    de = followups.follow_up("Meine Oma.", "de")
    assert de.startswith("Du hast gesagt: „Meine Oma“.")


def test_interview_short_answer_gets_one_follow_up(unlocked):
    client, state, _ = unlocked
    q = client.post("/api/interview/start").json()["questions"][0]
    r = client.post(f"/api/interview/questions/{q['id']}/answer", json={"text": "My grandmother."}).json()
    fu = r["follow_up"]
    assert fu and fu["area"] == q["area"] and fu["source"] == "followup" and "My grandmother" in fu["text"]
    assert client.post("/api/interview/start").json()["questions"][0]["id"] == fu["id"]  # asked next
    r2 = client.post(f"/api/interview/questions/{fu['id']}/answer", json={"text": "She raised me."}).json()
    assert r2["follow_up"] is None  # never a follow-up on a follow-up


def test_daily_question_follow_up(unlocked):
    client, state, _ = unlocked
    q = client.get("/api/daily-question").json()["question"]
    r = client.post(f"/api/daily-question/{q['id']}/answer", json={"text": "Fresh bread."}).json()
    assert r["follow_up"]
    more = client.post(f"/api/daily-question/{q['id']}/more", json={"text": "Every Saturday at the bakery corner."})
    assert more.status_code == 200 and more.json()["entry"]["context"] == r["follow_up"]
    assert client.post(f"/api/daily-question/{q['id']}/more", json={"text": "again"}).status_code == 409
