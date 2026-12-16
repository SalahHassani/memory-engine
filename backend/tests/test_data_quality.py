"""Data quality (Phase 4 spec 4, 14). Synthetic data only ("Alex Beispiel")."""

import json

import pytest

from app.dataset import quality, review
from app.dataset import snapshot as snap
from app.dataset.generator import Backend, generate_for_source, pending_sources
from app.quality import duplicates, tags
from tests.test_dataset_generation import ScriptedClient, ex

SYS = {"role": "system", "content": "You are Alex Beispiel. Speak as yourself."}


@pytest.fixture
def alex(unlocked):
    client, state, _ = unlocked
    s = state.session
    s.store.set_settings({"user_name": "Alex Beispiel", "extract_on_save": False})
    return client, s


def _gen(s, answers):
    client = ScriptedClient(
        [ex(f"What do you think about your job, part {i}?", a, "opinion", "work") for i, a in enumerate(answers)]
    )
    generate_for_source(s, pending_sources(s.store)[0], Backend(client, "m", "local"))
    return s.store.q("SELECT * FROM training_examples ORDER BY id")


# ---- own-words ratio ---------------------------------------------------------------------
def test_verbatim_ratio_and_origin():
    src = "I honestly think night shifts are the hardest part of nursing, but I like the calm at 3am."
    assert quality.verbatim_ratio("I honestly think night shifts are the hardest part of nursing.", src) == 1.0
    assert quality.origin_quality(1.0) == "own_words"
    assert quality.origin_quality(0.6) == "light_edit"
    assert quality.origin_quality(0.2) == "generated"
    assert quality.verbatim_ratio("Working overnight in healthcare is tough for me personally.", src) < 0.35


def test_generator_tags_origin_and_rejects_paraphrase(alex):
    _, s = alex
    s.store.add_entry("text", "Night shifts are the hardest part of nursing. I like how calm the ward is at 3am.")
    rows = _gen(
        s,
        [
            "Night shifts are the hardest part of nursing.",
            "Overnight duty in healthcare wears a person down considerably.",
        ],
    )
    own, para = rows
    assert own["origin_quality"] == "own_words" and own["status"] == "pending"
    assert para["status"] == "rejected" and "paraphrases too much" in para["reject_reason"]


def test_my_edit_turns_generated_into_light_edit(alex):
    _, s = alex
    tid = s.store.add_training_example(
        [SYS, {"role": "user", "content": "Q?"}, {"role": "assistant", "content": "A generated answer."}], "opinion"
    )
    assert (
        s.store.one("SELECT origin_quality FROM training_examples WHERE id=?", (tid,))["origin_quality"] == "generated"
    )
    review.edit(s.store, s.retriever.embedder, tid, None, "My own fixed answer.")
    assert (
        s.store.one("SELECT origin_quality FROM training_examples WHERE id=?", (tid,))["origin_quality"] == "light_edit"
    )


def test_snapshot_reports_own_words_and_weights_gold(alex):
    _, s = alex
    for i, (origin, gold) in enumerate([("own_words", True), ("own_words", False), ("generated", False)]):
        tid = s.store.add_training_example(
            [SYS, {"role": "user", "content": f"Q {i}?"}, {"role": "assistant", "content": f"My answer {i} here."}],
            "style", None, origin_quality=origin, gold=gold,
        )  # fmt: skip
        review.approve(s.store, tid)
    s.store.x("UPDATE training_examples SET split='train'")
    out = snap.freeze(s.store)
    m = (
        out["manifest"]
        if "manifest" in out
        else json.loads(s.store.one("SELECT manifest_json FROM dataset_snapshots")["manifest_json"])
    )
    assert m["own_words_ratio"] == round(2 / 3, 3) and m["counts"]["gold"] == 1
    assert m["counts"]["by_origin"] == {"generated": 1, "own_words": 2}
    assert m["files"]["train.jsonl"] == 4  # gold counts twice


# ---- smarter review order ---------------------------------------------------------------
def test_review_queue_gold_then_weak_areas_batched(alex):
    client, s = alex
    for i in range(3):  # "work" is strong already
        tid = s.store.add_training_example([SYS, {"role": "user", "content": f"w{i}"}, {"role": "assistant", "content": "x"}], "opinion", topic="work")  # fmt: skip
        review.approve(s.store, tid)

    def add(topic, type_, q, gold=False):
        return s.store.add_training_example(
            [SYS, {"role": "user", "content": q}, {"role": "assistant", "content": "a"}], type_, topic=topic, quality=q_, gold=gold
        )  # fmt: skip

    q_ = 0.9
    a = add("work", "opinion", "work high")
    b = add("family", "story", "family story")
    c = add("family", "opinion", "family opinion")
    d = add("work", "style", "gold practice", gold=True)
    e = add("family", "story", "family story 2")
    got = [x["id"] for x in client.get("/api/dataset/examples?status=pending&order=smart").json()["examples"]]
    assert got[0] == d  # gold first
    assert got.index(b) < got.index(a) and got.index(c) < got.index(a)  # weak area before strong
    assert abs(got.index(b) - got.index(e)) == 1  # same area+type batched together
    assert (
        client.get("/api/dataset/examples?status=pending&order=smart")
        .json()["examples"][1]["batch"]
        .startswith("family:")
    )


# ---- tags ---------------------------------------------------------------------------------
def test_entry_tags_topics_roles_language_time_never_names(alex):
    client, s = alex
    s.store.add_fact("me", "has_sister", "Mia (sister)", topic="people", status="confirmed")
    s.store.add_fact("me", "lives_in", "Leipzig", topic="places", status="confirmed")
    e = s.store.add_entry("text", "Long call with Mia about her new job and the team meeting. Then cycling in Leipzig.")
    t = tags.tag_entry(s.store, e)
    got = {(x["kind"], x["value"]) for x in t}
    assert ("topic", "work") in got and ("person", "sister") in got and ("place", "Leipzig") in got
    assert ("language", "en") in got and any(k == "time" for k, _ in got)
    assert not any("Mia" in v for _, v in got)
    listed = client.get("/api/entries").json()
    assert any(x["value"] == "sister" for x in listed[0]["tags"])
    assert client.post(f"/api/entries/{e['id']}/tags", json={"kind": "person", "value": "Mia"}).status_code == 422
    r = client.post(f"/api/entries/{e['id']}/tags", json={"kind": "mood", "value": "happy"}).json()
    assert {"kind": "mood", "value": "happy", "status": "confirmed"}.items() <= next(
        x for x in r["tags"] if x["kind"] == "mood"
    ).items()
    tid = next(x["id"] for x in r["tags"] if x["kind"] == "topic")
    client.post(f"/api/tags/{tid}/dismiss")
    tags.tag_entry(s.store, s.store.get_entry(e["id"]))  # re-tagging keeps my dismissal
    assert tid not in {x["id"] for x in client.get(f"/api/entries/{e['id']}/tags").json()["tags"]}


def test_short_entries_are_mood_only(alex):
    _, s = alex
    e = s.store.add_entry("text", "so tired today")
    assert ("mood", "so tired today") in {(x["kind"], x["value"]) for x in tags.tag_entry(s.store, e)}
    s.store.add_entry("text", "ok fine whatever...")
    assert pending_sources(s.store) == []


def test_sensitive_entries_wait_for_my_ok_and_secret_never_becomes_examples(alex):
    client, s = alex
    e = s.store.add_entry("text", "Talked to my lawyer today about the court date and how worried I feel about it all.")
    tg = tags.tag_entry(s.store, e)
    sug = next(x for x in tg if x["kind"] == "sensitivity")
    assert sug["value"] == "secret" and sug["status"] == "suggested"
    assert pending_sources(s.store) == []  # held back until I decide
    assert client.get("/api/quality/sensitive").json()["items"][0]["entry_id"] == e["id"]
    client.post(f"/api/tags/{sug['id']}/confirm")
    assert s.store.get_entry(e["id"])["sensitivity"] == "secret"
    assert pending_sources(s.store) == []  # secret: never a source for examples
    assert client.get("/api/quality/sensitive").json()["items"] == []
    # a dismissed suggestion lets the entry through
    e2 = s.store.add_entry("text", "My salary talk went well and I feel calm and ready for the next steps now.")
    sug2 = next(x for x in tags.tag_entry(s.store, e2) if x["kind"] == "sensitivity")
    client.post(f"/api/tags/{sug2['id']}/dismiss")
    assert [p.ref for p in pending_sources(s.store)] == [e2["id"]]
    assert tags.sensitivity_suggestion("my bank PIN is 4711") == ("secret", "credentials")
    assert tags.sensitivity_suggestion("Ich pinne den Zettel an die Tür") is None


# ---- duplicates -----------------------------------------------------------------------------
def test_near_duplicates_merge_with_ok_and_undo(alex):
    client, s = alex
    a = s.store.add_entry("text", "Idea: call Mia about the birthday trip.")
    b = s.store.add_entry("text", "idea - call Mia about the birthday trip")
    c = s.store.add_entry("text", "Something completely different about bread.")
    for x in (a, b, c):
        s.retriever.index_entry(x)
    pairs = client.get("/api/quality/duplicates").json()["pairs"]
    assert len(pairs) == 1 and {pairs[0]["a"]["id"], pairs[0]["b"]["id"]} == {a["id"], b["id"]}
    r = client.post("/api/quality/duplicates/merge", json={"keep_id": a["id"], "remove_id": b["id"]}).json()
    assert s.store.get_entry(b["id"]) is None and r["kept"]["text"] == a["text"]
    assert client.get("/api/quality/duplicates").json()["pairs"] == []
    client.post(f"/api/quality/merges/{r['merge_id']}/undo")
    assert s.store.get_entry(b["id"])["text"] == b["text"]
    assert client.post(f"/api/quality/merges/{r['merge_id']}/undo").status_code == 409
    client.post("/api/quality/duplicates/dismiss", json={"a": a["id"], "b": b["id"]})
    assert duplicates.find(s.store) == []


def test_quality_stats(alex):
    client, s = alex
    tid = s.store.add_training_example([SYS, {"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}], "style", origin_quality="own_words", gold=True)  # fmt: skip
    review.approve(s.store, tid)
    st = client.get("/api/quality/stats").json()
    assert st["own_words_ratio"] == 1.0 and st["gold"] == 1 and st["own_words_target"] == 0.6
