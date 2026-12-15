"""Twin Test (Phase 2 step 7): eval split, blind test, automatic score, Twin Score.
Synthetic data only; models are mocked."""

import json
import random

import pytest

from app.ai.client import AIResult
from app.dataset import review
from app.eval import split
from app.eval import twin_test as tt

SYS = {"role": "system", "content": "You are Alex Beispiel. Speak as yourself."}


class TwinClient:
    def __init__(self, answer="I like how quiet the ward is at night."):
        self.answer, self.calls = answer, []

    def complete(self, **kw):
        self.calls.append(kw)
        return AIResult(text="", data={"answer": self.answer})


@pytest.fixture
def alex(unlocked):
    client, state, _ = unlocked
    s = state.session
    s.store.set_settings({"user_name": "Alex Beispiel", "extract_on_save": False, "example_generator": "local"})
    return client, s


def add(s, i, status="pending", answer=None, entry_id=None):
    return s.store.add_training_example(
        [SYS, {"role": "user", "content": f"What do you think about topic {i}?"},
         {"role": "assistant", "content": answer or f"My real answer number {i}: I think it depends on the day."}],
        "opinion", entry_id, topic="work", status=status,
    )  # fmt: skip


def approved_ids(s, n):
    ids = [add(s, i) for i in range(n)]
    for tid in ids:
        review.approve(s.store, tid)
    return ids


def test_ten_percent_of_approved_examples_are_held_out_and_stay_held_out(alex):
    _, s = alex
    ids = approved_ids(s, 40)
    assert split.counts(s.store) == (40, 4)
    evals = [r["id"] for r in s.store.q("SELECT id FROM training_examples WHERE split='eval'")]
    review.reset(s.store, evals[0])
    review.edit(s.store, s.retriever.embedder, evals[1], None, "An edited answer that I really wrote myself.")
    review.reject(s.store, evals[2])
    still = {r["id"] for r in s.store.q("SELECT id FROM training_examples WHERE split='eval'")}
    assert set(evals) <= still  # eval never goes back to train
    assert len(ids) == 40


def test_ensure_share_tops_up_old_approved_examples(alex):
    _, s = alex
    for i in range(30):
        add(s, i, status="approved")  # approved before the eval set existed
    assert split.counts(s.store) == (30, 0)
    assert split.ensure_share(s.store, random.Random(1)) == 3
    assert split.counts(s.store) == (30, 3)
    assert split.ensure_share(s.store) == 0


def test_needs_enough_held_out_examples(alex):
    client, s = alex
    approved_ids(s, 10)
    r = client.post("/api/twin/runs")
    assert r.status_code == 409 and "Approve about 30" in r.json()["detail"]


def test_blind_test_flow_and_score(alex):
    client, s = alex
    entry = s.store.add_entry("text", "SECRET-SOURCE-TEXT: the ward at 3am is my favourite place.")
    for i in range(30):
        add(s, i, status="approved", entry_id=entry["id"])
    s.local_ai = TwinClient()
    r = client.post("/api/twin/runs")
    assert r.status_code == 200, r.text
    run = client.get(f"/api/twin/runs/{r.json()['id']}").json()
    assert run["status"] == "ready" and run["n_items"] == 3 and run["auto_score"] is not None
    assert run["model"] == "local:qwen2.5:7b-instruct"
    # The twin never saw my real answers or the entry they came from.
    for call in s.local_ai.calls:
        blob = call["system"] + json.dumps(call["messages"])
        assert "My real answer number" not in blob and "SECRET-SOURCE-TEXT" not in blob
        assert call["messages"][0]["content"].startswith("<user_data>")
    fooled = 0
    nxt = run["next"]
    assert "real_index" not in nxt and len(nxt["answers"]) == 2
    while nxt:
        mine_at = next(i for i, a in enumerate(nxt["answers"]) if a.startswith("My real answer"))
        choice = mine_at if fooled else 1 - mine_at  # get fooled once, then always right
        res = client.post(f"/api/twin/runs/{run['id']}/pick", json={"item_id": nxt["item_id"], "choice": choice}).json()
        assert res["fooled"] == (choice != mine_at) and res["real_index"] == mine_at
        fooled += res["fooled"]
        nxt = res["next"]
    done = client.get(f"/api/twin/runs/{run['id']}").json()
    assert done["status"] == "done" and done["answered"] == 3 and done["fooled"] == 1
    assert done["twin_score"] == tt.twin_score(done["auto_score"], 1 / 3)
    summ = client.get("/api/twin/summary").json()
    assert summ["score"] == done["twin_score"] and summ["due"] is False and len(summ["history"]) == 1
    assert client.get("/api/daily/today").json()["twin_score"]["score"] == done["twin_score"]
    # Picking again is refused; a new test can start once this one is done.
    again = client.post(f"/api/twin/runs/{run['id']}/pick", json={"item_id": nxt or 1, "choice": 0})
    assert again.status_code in (404, 409)


def test_auto_scores(alex):
    _, s = alex
    same = tt.auto_scores(s, "I like quiet night shifts.", "I like quiet night shifts.")
    assert same["meaning"] > 0.99 and same["facts"] == 1.0
    invented = tt.auto_scores(s, "I like quiet night shifts.", "I worked with Doctor Hartmann for 12 years in Berlin.")
    assert invented["facts"] < 0.5 and invented["auto"] < same["auto"]


def test_twin_score_formula():
    assert tt.twin_score(None, None) is None
    assert tt.twin_score(0.6, None) == 60
    assert tt.twin_score(0.6, 0.5) == 80  # fooled half the time = full blind marks
    assert tt.twin_score(0.6, 0.0) == 30
    assert tt.twin_score(1.0, 0.9) == 100


def test_uses_claude_chat_when_generator_is_off_and_one_open_test_at_a_time(alex, fake_ai):
    client, s = alex
    s.store.set_settings({"example_generator": "off"})
    for i in range(30):
        add(s, i, status="approved")
    s.jobs.mode = "manual"
    run = client.post("/api/twin/runs").json()
    assert client.post("/api/twin/runs").status_code == 409
    s.jobs.run_pending()
    got = client.get(f"/api/twin/runs/{run['id']}").json()
    assert got["status"] == "ready" and got["model"].startswith("claude-chat:")
    assert any("Someone asks you the question below" in c["system"] for c in fake_ai.calls)
    assert client.post(f"/api/twin/runs/{run['id']}/finish").json()["status"] == "done"


def test_model_failure_marks_run_failed(alex):
    client, s = alex
    from app.ai.client import AIError

    class Down:
        def complete(self, **kw):
            raise AIError("Ollama isn't running")

    for i in range(30):
        add(s, i, status="approved")
    s.local_ai = Down()
    run = client.post("/api/twin/runs").json()
    got = client.get(f"/api/twin/runs/{run['id']}").json()
    assert got["status"] == "failed" and "Ollama" in got["error"]
