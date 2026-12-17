"""Background worker queue (Phase 2 step 1)."""

import time

import pytest

from app.workers.queue import JobQueue
from tests.conftest import PASS


@pytest.fixture
def manual(app_env):
    """App whose jobs wait until run_pending() is called."""
    client, state, config = app_env
    state.job_mode = "manual"
    r = client.post("/api/auth/setup", json={"passphrase": PASS, "language": "en", "api_key": "sk-ant-test-123"})
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    return client, state


def test_save_returns_before_slow_work(manual, fake_ai):
    client, state = manual
    e = client.post("/api/entries", json={"text": "I work as a nurse."}).json()
    # Nothing slow has happened yet: no AI call, no vector, two jobs queued.
    assert fake_ai.calls == []
    jobs = client.get("/api/jobs").json()
    assert jobs["pending"] == 2 and {j["kind"] for j in jobs["jobs"]} == {"embed", "extract"}
    assert state.session.jobs.run_pending() == 2
    assert len(fake_ai.calls) == 1
    assert client.get("/api/jobs").json()["pending"] == 0
    assert state.session.store.one("SELECT status FROM entries WHERE id=?", (e["id"],))["status"] == "processed"


def test_voice_transcription_runs_as_job(manual):
    client, state = manual
    e = client.post("/api/entries/voice", files={"audio": ("n.webm", b"abc" * 50, "audio/webm")}).json()
    assert e["status"] == "pending_transcription"
    state.session.jobs.run_pending()
    entry = state.session.store.get_entry(e["id"])
    assert entry["text"] == "Today I went jogging by the river." and entry["status"] == "processed"
    kinds = [j["kind"] for j in client.get("/api/jobs").json()["jobs"]]
    assert kinds == ["extract", "transcribe"]  # newest first; extraction followed transcription


def test_progress_cancel_and_failure(manual):
    client, state = manual
    q = state.session.jobs
    seen = []

    def slow(s, payload, ctx):
        ctx.progress(0.5, "halfway")
        seen.append(q.get(ctx.job_id)["progress"])
        if payload.get("boom"):
            raise RuntimeError("bad file")
        return {"ok": True}

    q.register("import", slow)
    ok, bad, cancelled = q.enqueue("import", {}), q.enqueue("import", {"boom": 1}), q.enqueue("import", {"n": 3})
    assert client.post(f"/api/jobs/{cancelled}/cancel").json()["status"] == "cancelled"
    q.run_pending()
    assert seen == [0.5, 0.5]
    assert q.get(ok)["status"] == "done" and q.get(ok)["progress"] == 1.0 and q.get(ok)["result"] == {"ok": True}
    assert q.get(bad)["status"] == "failed" and "bad file" in q.get(bad)["error"]
    assert q.get(cancelled)["status"] == "cancelled"
    assert client.get("/api/jobs/99999").status_code == 404


def test_cancel_running_job_stops_at_next_progress(manual):
    _, state = manual
    q = state.session.jobs

    def long(s, payload, ctx):
        for i in range(10):
            if i == 3:
                q.cancel(ctx.job_id)  # the user presses cancel mid-run
            ctx.progress(i / 10)
        return "finished"

    q.register("import", long)
    jid = q.enqueue("import", {})
    q.run_pending()
    job = q.get(jid)
    assert job["status"] == "cancelled" and job["progress"] < 0.5


def test_interrupted_jobs_resume_after_unlock(manual):
    client, state = manual
    client.post("/api/entries", json={"text": "Hello"})
    store = state.session.store
    store.x("UPDATE jobs SET status='running' WHERE kind='embed'")  # as if the app crashed mid-job
    client.post("/api/auth/lock", headers={"X-CSRF-Token": client.headers["X-CSRF-Token"]})
    r = client.post("/api/auth/unlock", json={"passphrase": PASS})
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    statuses = {j["kind"]: j["status"] for j in client.get("/api/jobs").json()["jobs"]}
    # tag_entries (Phase 4 data quality) also picks up entries that were never tagged.
    assert statuses == {"embed": "queued", "extract": "queued", "tag_entries": "queued"}


def test_dedupe_and_unknown_kind(manual):
    _, state = manual
    q = state.session.jobs
    assert q.enqueue("extract", {"entry_id": 1}, dedupe=True) == q.enqueue("extract", {"entry_id": 1}, dedupe=True)
    with pytest.raises(ValueError):
        q.enqueue("nope", {})
    with pytest.raises(ValueError):
        JobQueue(state.session.store, mode="sometimes")


def test_thread_mode_processes_in_background(app_env, fake_ai):
    client, state, _ = app_env
    state.job_mode = "thread"
    r = client.post("/api/auth/setup", json={"passphrase": PASS, "language": "en", "api_key": "sk-ant-test-123"})
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    client.post("/api/entries", json={"text": "I work as a nurse."})
    deadline = time.monotonic() + 10
    while client.get("/api/jobs").json()["pending"] and time.monotonic() < deadline:
        time.sleep(0.05)
    assert client.get("/api/jobs").json()["pending"] == 0
    assert any(f["object"] == "nurse" for f in client.get("/api/facts").json())
    client.post("/api/auth/lock", headers={"X-CSRF-Token": client.headers["X-CSRF-Token"]})
    assert state.session is None
