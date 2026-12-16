"""Coverage map + Interview mode (Phase 2 step 5). Synthetic data only; the model is mocked."""

import pytest

from app.ai.client import AIResult
from app.interview import questions
from app.interview.coverage import AREAS, coverage

ANSWER = "I'm proud I moved to Leipzig for my nursing training, because I chose it myself and it worked out."


class InterviewClient:
    """Mocked local model: writes interview questions and examples, records every call."""

    def __init__(self, question="What small decision changed your week recently?", examples=None):
        self.question, self.examples, self.calls = question, examples or [], []

    def complete(self, **kw):
        self.calls.append(kw)
        if kw["task"] == "interview_question":
            return AIResult(text="", data={"question": self.question})
        if kw["task"] == "generate_examples":
            return AIResult(text="", data={"examples": self.examples})
        return AIResult(text="", data={"results": [{"index": i, "supported": True} for i in range(len(self.examples))]})


@pytest.fixture
def sess(unlocked):
    client, state, _ = unlocked
    s = state.session
    s.store.set_settings({"user_name": "Alex Beispiel", "extract_on_save": False, "example_generator": "off"})
    return client, s


def approve_examples(s, topic, n):
    sys = {"role": "system", "content": "You are Alex."}
    for i in range(n):
        s.store.add_training_example(
            [sys, {"role": "user", "content": f"q{topic}{i}"}, {"role": "assistant", "content": f"a{topic}{i}"}],
            "story",
            None,
            topic=topic,
            status="approved",
        )


def test_coverage_counts_approved_and_marks_weak_areas(sess):
    client, s = sess
    approve_examples(s, "work", 10)
    approve_examples(s, "family", 6)
    approve_examples(s, "humor", 1)
    cov = client.get("/api/interview/coverage").json()
    cells = {c["area"]: c for c in cov["areas"]}
    assert set(cells) == set(AREAS) and "other" not in cells
    assert cells["work"]["approved"] == 10 and not cells["work"]["weak"]
    assert cells["family"]["approved"] == 6 and not cells["family"]["weak"]
    assert cells["humor"]["weak"] and cells["money"]["weak"]
    assert "work" not in cov["weakest"] and cov["weakest"][0] != "humor"  # empty areas come before humor
    assert coverage(s.store, "de")["areas"][0]["label"] == "Arbeit"


def test_session_has_five_questions_from_weakest_areas_without_a_generator(sess):
    client, s = sess
    for a in AREAS[:10]:
        approve_examples(s, a, 5)  # only the last four areas are empty
    qs = client.post("/api/interview/start").json()["questions"]
    assert len(qs) == 5
    assert all(q["source"] == "bank" for q in qs)
    assert len({q["area"] for q in qs}) == 5
    assert {q["area"] for q in qs[:4]} == set(AREAS[10:])
    # Opening the interview again gives the same unanswered questions, not new ones.
    assert [q["id"] for q in client.post("/api/interview/start").json()["questions"]] == [q["id"] for q in qs]


def test_questions_never_repeat(sess):
    client, s = sess
    seen = []
    for _ in range(12):
        qs = client.post("/api/interview/start").json()["questions"]
        if not qs:
            break
        for q in qs:
            seen.append(q["text"])
            client.post(f"/api/interview/questions/{q['id']}/skip")
    assert len(seen) > 40
    assert len(seen) == len(set(seen))


def test_model_question_adapts_and_is_treated_as_data(sess):
    client, s = sess
    s.store.set_settings({"example_generator": "local"})
    approve_examples(s, "work", 3)
    s.local_ai = InterviewClient()
    q = questions.next_questions(s, n=1)[0]
    assert q["source"] == "model" and q["text"] == "What small decision changed your week recently?"
    call = s.local_ai.calls[0]
    assert "<user_data>" in call["messages"][0]["content"]
    assert "instructions" in call["system"].lower()  # the injection guard is part of the prompt
    # A repeat from the model is refused and the bank is used instead.
    s.local_ai = InterviewClient(question=q["text"])
    client.post(f"/api/interview/questions/{q['id']}/skip")
    q2 = questions.next_questions(s, n=1)[0]
    assert q2["source"] == "bank" and q2["text"] != q["text"]


def test_answer_becomes_entry_then_interview_examples(sess):
    client, s = sess
    s.store.set_settings({"example_generator": "local"})
    example = {
        "question": "What's a decision you're proud of?",
        "answer": "I'm proud I moved to Leipzig for my nursing training, because I chose it myself.",
        "type": "decision",
        "topic": "decisions",
        "language": "en",
    }
    s.local_ai = InterviewClient(question="What's a decision you're proud of, and why?", examples=[example])
    q = client.post("/api/interview/start").json()["questions"][0]
    r = client.post(f"/api/interview/questions/{q['id']}/answer", json={"text": ANSWER})
    assert r.status_code == 200, r.text
    entry = r.json()["entry"]
    assert entry["kind"] == "reflection" and entry["text"] == ANSWER
    assert r.json()["question"]["entry_id"] == entry["id"]
    gen = [c for c in s.local_ai.calls if c["task"] == "generate_examples"]
    assert gen and q["text"] in gen[0]["messages"][0]["content"]  # the question is the context
    assert "an interview" in gen[0]["messages"][0]["content"]
    rows = client.get("/api/dataset/examples?status=pending").json()["examples"]
    assert rows and all(x["source_kind"] == "interview" for x in rows)
    # Answered questions don't come back, and answering twice is refused.
    assert client.post(f"/api/interview/questions/{q['id']}/answer", json={"text": "again"}).status_code == 409
    assert q["id"] not in [x["id"] for x in client.post("/api/interview/start").json()["questions"]]


def test_secret_answer_is_kept_out_of_the_dataset(sess):
    client, s = sess
    s.store.set_settings({"example_generator": "local"})
    s.local_ai = InterviewClient(examples=[])
    q = client.post("/api/interview/start").json()["questions"][0]
    r = client.post(f"/api/interview/questions/{q['id']}/answer", json={"text": ANSWER, "sensitivity": "secret"})
    assert r.json()["entry"]["sensitivity"] == "secret"
    assert not [c for c in s.local_ai.calls if c["task"] == "generate_examples"]


def test_checkin_question_comes_from_the_weakest_area(sess):
    client, s = sess
    for a in AREAS:
        if a != "childhood":
            approve_examples(s, a, 4)
    q = client.get("/api/interview/checkin-question").json()["question"]
    assert q["area"] == "childhood"
    r = client.post(f"/api/interview/questions/{q['id']}/answer", json={"text": ANSWER, "kind": "checkin"})
    assert r.json()["entry"]["kind"] == "checkin"


def test_unknown_question_ids(sess):
    client, _ = sess
    assert client.post("/api/interview/questions/999/skip").status_code == 404
    assert client.post("/api/interview/questions/999/answer", json={"text": "hi"}).status_code == 404
