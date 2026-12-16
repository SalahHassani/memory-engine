"""Training readiness (Phase 4 step 2). Synthetic data only."""

import json
from datetime import UTC, datetime

from app.dataset import synthetic
from app.models_registry import readiness as rd


def _store(unlocked):
    return unlocked[1].session.store


def _check(r, id_):
    return next(c for c in r["checks"] if c["id"] == id_)


def test_empty_dataset_is_not_ready(unlocked):
    r = rd.compute(_store(unlocked))
    assert r["verdict"]["level"] == rd.RED
    assert r["verdict"]["text"] == "Not yet: 300 more approved examples needed."


def test_thresholds_trial_and_ready(unlocked):
    store = _store(unlocked)
    synthetic.seed_store(store, 450)
    store.set_settings({"train_include_claude_examples": True})
    r = rd.compute(store)
    assert 300 <= r["counts"]["train"] < 1000
    assert _check(r, "size")["status"] == rd.AMBER
    assert r["verdict"]["text"] == "Ready for a trial, better at 1,000."

    store.x("DELETE FROM training_examples")
    synthetic.seed_store(store, 1300)
    r = rd.compute(store)
    assert r["counts"]["train"] >= 1000 and _check(r, "size")["status"] == rd.GREEN
    assert r["verdict"] == {"level": rd.GREEN, "text": "Ready.", "days": None, "key": "ready"}
    assert all(c["status"] != rd.RED for c in r["checks"])
    est = r["estimate"]
    assert est["local_gpu"]["cost_eur"] == 0 and est["rented_gpu"]["cost_eur"] > 0
    assert est["rented_gpu"]["minutes"] > 0 and est["local_gpu"]["minutes"] > 0


def test_not_yet_says_days_at_current_pace(unlocked):
    store = _store(unlocked)
    synthetic.seed_store(store, 150, start=datetime.now(UTC), days=30)  # 5 a day
    r = rd.compute(store)
    assert r["verdict"]["level"] == rd.RED
    assert r["verdict"]["days"] and 20 <= r["verdict"]["days"] <= 50
    assert r["verdict"]["text"].startswith("Not yet: about ")


def test_claude_examples_excluded_by_default(unlocked):
    client, state, _ = unlocked
    store = state.session.store
    assert store.get_settings()["train_include_claude_examples"] is False
    synthetic.seed_store(store, 400)
    claude = store.one("SELECT COUNT(*) n FROM training_examples WHERE generator='claude'")["n"]
    assert claude > 0
    r = client.get("/api/models/readiness").json()
    assert r["counts"]["excluded_claude"] == claude
    assert r["counts"]["train"] + r["counts"]["eval"] == 400 - claude
    assert f"{claude} Claude-written" in _check(r, "claude")["text"]
    assert all(x["generator"] != "claude" for x in rd.training_rows(store))

    client.patch("/api/settings", json={"train_include_claude_examples": True})
    r = client.get("/api/models/readiness").json()
    assert r["counts"]["excluded_claude"] == 0 and r["counts"]["train"] + r["counts"]["eval"] == 400
    assert _check(r, "claude")["status"] == rd.AMBER


def test_eval_never_in_train_and_small_eval(unlocked):
    store = _store(unlocked)
    store.set_settings({"train_include_claude_examples": True})
    synthetic.seed_store(store, 400)
    r = rd.compute(store)
    assert 20 <= r["counts"]["eval"] < 50 and _check(r, "eval")["status"] == rd.AMBER
    # plant an eval example whose content is also in training
    row = store.one("SELECT * FROM training_examples WHERE split='train' LIMIT 1")
    store.x(
        "INSERT INTO training_examples (uid, created_at, messages_json, type, topic, language, status, split) "
        "VALUES ('ex_dup', ?, ?, 'opinion', 'work', 'en', 'approved', 'eval')",
        (row["created_at"], row["messages_json"]),
    )
    r = rd.compute(store)
    assert "also appear in training" in _check(r, "eval")["text"]
    assert r["verdict"]["text"] == "Not yet: fix the red checks below."


def test_topic_language_and_pii_checks(unlocked):
    store = _store(unlocked)
    sys_ = {"role": "system", "content": "You are Alex Beispiel. Speak as yourself."}
    for i in range(60):
        msgs = [
            sys_,
            {"role": "user", "content": f"Work question {i}?"},
            {"role": "assistant", "content": f"Answer {i}."},
        ]
        store.x(
            "INSERT INTO training_examples (uid, created_at, messages_json, type, topic, language, status) "
            "VALUES (?, '2026-12-01T10:00:00+00:00', ?, 'opinion', ?, ?, 'approved')",
            (f"ex_t{i}", json.dumps(msgs), "work" if i < 40 else "family", "en" if i < 55 else "fr"),
        )
    secret = [
        sys_,
        {"role": "user", "content": "Bank?"},
        {"role": "assistant", "content": "DE89 3704 0044 0532 0130 00"},
    ]
    store.x(
        "INSERT INTO training_examples (uid, created_at, messages_json, type, topic, language, status) "
        "VALUES ('ex_pii', '2026-12-01T10:00:00+00:00', ?, 'opinion', 'money', 'en', 'approved')",
        (json.dumps(secret),),
    )
    r = rd.compute(store)
    assert _check(r, "topics")["status"] == rd.AMBER and _check(r, "topics")["topic"] == "work"
    assert _check(r, "languages")["weak"] == ["fr"]
    assert "will be weak" in _check(r, "languages")["text"]
    assert _check(r, "pii")["status"] == rd.RED
