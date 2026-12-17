"""Phase 6 step 5: timeline and weekly "what changed" card. Synthetic profile Alex Beispiel only."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from app.ai.client import AIError, AIResult
from app.db.store import now_iso, today_local
from app.goals.service import create_goal, update_goal
from app.insights import weekly


def ago(days: int) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="seconds")


def in_days(days: int) -> str:
    return (datetime.now().astimezone().date() + timedelta(days=days)).isoformat()


def entry(store, text, at=None, mood=None, sensitivity="normal"):
    return store.x(
        "INSERT INTO entries (created_at, kind, text, mood, sensitivity) VALUES (?, 'text', ?, ?, ?)",
        (at or now_iso(), text, mood, sensitivity),
    )


def fact(store, obj, at=None, sensitivity="normal"):
    at = at or now_iso()
    store.x(
        "INSERT INTO facts (subject, relation, object, status, sensitivity, created_at, updated_at) "
        "VALUES ('Alex', 'likes', ?, 'confirmed', ?, ?, ?)",
        (obj, sensitivity, at, at),
    )


def seed_file(store, name="Mietvertrag Alex Beispiel.pdf", sensitivity="normal"):
    folder = store.one("SELECT id FROM watched_folders") or {
        "id": store.x("INSERT INTO watched_folders (path, added_at) VALUES ('/home/alex/Dokumente', ?)", (now_iso(),))
    }
    return store.x(
        "INSERT INTO files (folder_id, path, name, ext, size, mtime, doc_type, sensitivity, status, indexed_at) "
        "VALUES (?, ?, ?, 'pdf', 1000, 0, 'contract', ?, 'indexed', ?)",
        (folder["id"], f"/home/alex/Dokumente/{name}", name, sensitivity, now_iso()),
    )


def test_timeline_puts_everything_on_one_line_and_hides_secret_text(unlocked):
    client, state, _ = unlocked
    st = state.session.store
    entry(st, "Walked along the Isar with Mia", mood="happy")
    entry(st, "My bank PIN is 0000", sensitivity="secret")
    fid = seed_file(st)
    st.x(
        "INSERT INTO doc_dates (file_id, kind, date, meaning, created_at) VALUES (?, 'notice', ?, 'Notice period ends', ?)",
        (fid, in_days(5), now_iso()),
    )
    st.x(
        "INSERT INTO calendar_events (uid, start, summary, imported_at) VALUES ('u1', ?, 'Dentist', ?)",
        (in_days(2), now_iso()),
    )
    st.x(
        "INSERT INTO guard_events (alert_id, detected_at, severity, check_name, title, fingerprint) "
        "VALUES ('a1', ?, 'warning', 'ssh', 'New SSH key', 'fp1')",
        (now_iso(),),
    )
    items = client.get("/api/insights/timeline").json()["items"]
    assert {i["kind"] for i in items} == {"entry", "file", "date", "guard"}
    days = [i["day"] for i in items]
    assert days == sorted(days, reverse=True)  # newest (and future dates) first
    secret = next(i for i in items if i["kind"] == "entry" and i["secret"])
    assert secret["title"] == "" and "PIN" not in str(items)
    assert any(i["title"] == "Notice period ends" and i["suggested"] for i in items)

    only = client.get("/api/insights/timeline", params={"kinds": "guard"}).json()["items"]
    assert [i["kind"] for i in only] == ["guard"]
    old = client.get("/api/insights/timeline", params={"from": "2020-01-01", "to": "2020-01-31"}).json()
    assert old["items"] == []
    assert client.get("/api/insights/timeline", params={"from": "2026-02-01", "to": "2026-01-01"}).status_code == 422
    assert client.get("/api/insights/timeline", params={"from": "x", "to": "y"}).status_code == 422


def test_weekly_card_compares_with_last_week(unlocked):
    client, state, _ = unlocked
    st = state.session.store
    for _ in range(3):
        entry(st, "Good day at the clinic", mood="happy")
    entry(st, "Long shift", at=ago(7), mood="tired")
    fact(st, "climbing")
    g = create_goal(st, {"title": "Reach German B2"})
    update_goal(st, g["id"], {"status": "done"})
    seed_file(st)
    st.x(
        "INSERT INTO calendar_events (uid, start, summary, imported_at) VALUES ('u2', ?, 'Telc exam', ?)",
        (in_days(3), now_iso()),
    )
    card = client.get("/api/insights/weekly").json()
    assert card["counts"] == {"entries": 3, "new_facts": 1, "goals_done": 1, "files_added": 1}
    assert card["last_week"]["entries"] == 1
    assert card["moods"][0] == {"mood": "happy", "count": 3}
    assert card["mood_trend"] == "up"
    assert card["goals_done"] == ["Reach German B2"]
    assert card["upcoming"][0]["title"] == "Telc exam"
    assert card["summary"] is None


class FakeRouter:
    def __init__(self, backend="local", ready=True, fail=False):
        self.backend, self.ready, self.fail, self.calls = backend, ready, fail, []

    def backend_for(self, task):
        return self.backend

    def local_ready(self):
        return self.ready

    def complete(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise AIError("down")
        return AIResult(text="  You wrote three times and finished a goal.  ")


def test_summary_uses_router_and_never_sends_secret_items(unlocked):
    _, state, _ = unlocked
    st = state.session.store
    fact(st, "climbing")
    fact(st, "a secret diagnosis", sensitivity="secret")
    fid = seed_file(st, "Befund.pdf", sensitivity="secret")
    st.x(
        "INSERT INTO doc_dates (file_id, kind, date, meaning, created_at) VALUES (?, 'deadline', ?, 'Secret follow-up', ?)",
        (fid, in_days(1), now_iso()),
    )
    report = weekly.what_changed(st, today_local())
    r = FakeRouter()
    out = weekly.write_summary(st, r, report, "en")
    assert out == {"text": "You wrote three times and finished a goal.", "backend": "local"}
    sent = str(r.calls[0])
    assert r.calls[0]["task"] == "weekly_summary" and "<user_data>" in sent
    assert "climbing" in sent and "secret diagnosis" not in sent and "Secret follow-up" not in sent
    assert weekly.cached_summary(st, report["week_start"])["text"] == out["text"]


def test_summary_falls_back_quietly(unlocked):
    _, state, _ = unlocked
    st = state.session.store
    report = weekly.what_changed(st, today_local())
    r = FakeRouter(ready=False)
    assert weekly.write_summary(st, r, report, "en") == {"text": None, "reason": "local_unavailable"}
    assert r.calls == []  # local not ready: no silent switch to Claude
    assert weekly.write_summary(st, FakeRouter(fail=True), report, "de")["reason"] == "failed"
    assert weekly.write_summary(st, None, report, "en")["reason"] == "no_model"
    claude = FakeRouter(backend="claude")
    assert weekly.write_summary(st, claude, report, "de")["backend"] == "claude"
    assert "German" in claude.calls[0]["system"]
