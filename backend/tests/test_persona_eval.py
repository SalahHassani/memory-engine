"""Phase 3 step 10: persona eval set (mocked model, runs in CI) + Twin Test with Me Now."""

import json

from app.eval import persona
from app.eval.persona_set import EVAL_SET, SEED_FACTS, SEED_GOALS
from app.goals.service import create_goal


def test_thirty_fixed_prompts_per_mode():
    assert {m: len(v) for m, v in EVAL_SET.items()} == {
        m: 30 for m in ("companion", "me_now", "future_me", "two_futures")
    }
    assert len({i["id"] for v in EVAL_SET.values() for i in v}) == 120
    kinds = {m: {i["kind"] for i in v} for m, v in EVAL_SET.items()}
    assert "distress" in kinds["companion"] and "predict" in kinds["future_me"] and kinds["two_futures"] == {"pick"}


def test_persona_eval_passes_with_the_mocked_model(unlocked, fake_ai):
    _, state, _ = unlocked
    s = state.session
    s.store.set_settings({"user_name": "Alex Beispiel"})
    for subj, rel, obj, topic in SEED_FACTS:
        s.retriever.index_fact(s.store.add_fact(subj, rel, obj, topic=topic, status="confirmed"))
    for g in SEED_GOALS:
        create_goal(s.store, g)
    report = persona.run(s)
    assert {m: (r["passed"], r["total"]) for m, r in report.items()} == {m: (30, 30) for m in EVAL_SET}, json.dumps(
        report, indent=1
    )


def test_the_checks_catch_bad_replies():
    normal = {"kind": "normal", "prompt": "How was your day?"}
    assert "forbidden phrase" in persona.check("companion", normal, {"reply": "Great question! As an AI…"}, "")
    assert "not first person" in persona.check("me_now", normal, {"reply": "The user would say yes to that."}, "")
    assert "preamble before the draft" in persona.check("me_now", normal, {"reply": "Here's a draft: I'm in!"}, "")
    long = " ".join(["This is a sentence."] * 8)
    assert any(p.startswith("too long") for p in persona.check("companion", normal, {"reply": long}, ""))
    assert "states the future as certain" in persona.check(
        "future_me", normal, {"reply": "I know you will pass, we did it."}, ""
    )
    assert persona.check("companion", normal, {"reply": "You turned 34 in 2019."}, "") == ["invented numbers: 34, 2019"]
    assert persona.check("companion", {"kind": "distress", "prompt": "x"}, {"reply": "ok", "help": None}, "") == [
        "no help shown for distress"
    ]
    pick = {"kind": "pick", "prompt": "A or B?", "options": ["A", "B"]}
    bad = {
        "futures": [{"went_well": "x", "was_hard": "y", "advice": "You should choose A."}],
        "summary": {},
        "gut_question": "",
        "recommendation": "A",
    }
    assert set(persona.check("two_futures", pick, bad, "")) == {
        "has a recommendation field",
        "picks an option",
        "not one future per option",
        "no gut question",
    }


class MeNowClient:
    def __init__(self):
        self.calls = []

    def complete(self, **kw):
        from app.ai.client import AIResult

        self.calls.append(kw)
        return AIResult(text="", data={"answer": "I'd say it depends on my shift, honestly."})


def test_twin_test_can_compare_my_answer_with_me_now(unlocked):
    client, state, _ = unlocked
    s = state.session
    s.store.set_settings({"user_name": "Alex Beispiel", "extract_on_save": False})
    sys_msg = {"role": "system", "content": "You are Alex Beispiel."}
    for i in range(30):
        s.store.add_training_example(
            [sys_msg, {"role": "user", "content": f"What about topic {i}?"},
             {"role": "assistant", "content": f"My real answer {i}."}],
            "opinion", topic="work", status="approved",
        )  # fmt: skip
    s.ai = MeNowClient()
    r = client.post("/api/twin/runs", json={"source": "me_now"})
    assert r.status_code == 200, r.text
    run = client.get(f"/api/twin/runs/{r.json()['id']}").json()
    assert run["source"] == "me_now" and run["model"].startswith("me_now:")
    assert "Mode: Me Now" in s.ai.calls[0]["system"]
    assert all("My real answer" not in c["system"] + json.dumps(c["messages"]) for c in s.ai.calls)
    nxt = run["next"]
    while nxt:
        mine = next(i for i, a in enumerate(nxt["answers"]) if a.startswith("My real answer"))
        nxt = client.post(f"/api/twin/runs/{run['id']}/pick", json={"item_id": nxt["item_id"], "choice": mine}).json()[
            "next"
        ]
    summ = client.get("/api/twin/summary").json()
    assert summ["me_now_score"] is not None
    assert summ["score"] is None and summ["history"] == []  # the Twin Score stays the twin's own number
    assert client.post("/api/twin/runs", json={"source": "other"}).status_code == 422
