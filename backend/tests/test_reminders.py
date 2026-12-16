"""Phase 3 step 6: local reminders. No private text, max 2 a day, quiet days, shared state."""

from datetime import datetime

import pytest

from app import reminders

ON = {**reminders.DEFAULTS, "enabled": True}
WED = datetime(2026, 12, 16, 8, 30)  # a Wednesday
SUN = datetime(2026, 12, 20, 18, 10)


def test_due_window_quiet_days_and_sunday_weekly():
    assert reminders.due(ON, {}, WED) == "morning"
    assert reminders.due(ON, {}, WED.replace(hour=7, minute=59)) is None
    assert reminders.due(ON, {}, WED.replace(hour=10, minute=31)) is None  # more than 2 h late
    assert reminders.due({**ON, "enabled": False}, {}, WED) is None
    assert reminders.due({**ON, "quiet_days": [2]}, {}, WED) is None
    assert reminders.due(ON, {}, SUN) == "weekly"
    assert reminders.due(ON, {}, SUN.replace(hour=20, minute=5)) is None  # no evening on Sundays


def test_never_more_than_two_a_day_and_never_twice(tmp_path):
    reminders.save({**ON, "morning": "08:00", "evening": "08:15"}, tmp_path)
    first = reminders.take_due(tmp_path, WED)
    assert first == {"slot": "morning", "text": "Time for your morning check-in"}
    assert reminders.take_due(tmp_path, WED.replace(minute=31))["slot"] == "evening"
    assert reminders.take_due(tmp_path, WED.replace(minute=40)) is None
    assert reminders.due(ON, {"2026-12-16": ["morning", "evening"]}, WED) is None


def test_notification_text_never_contains_private_content(tmp_path):
    texts = [t for lang in reminders.TEXT.values() for t in lang.values()]
    assert all(t.startswith(("Time for your", "Zeit für deine")) for t in texts)
    # The schedule file only holds times, quiet days, the switch and the language.
    saved = reminders.save({**ON, "secret_note": "PIN 4711"}, tmp_path)
    assert set(saved) == set(reminders.DEFAULTS)
    assert "4711" not in (tmp_path / "reminders.json").read_text()


def test_validation():
    with pytest.raises(ValueError):
        reminders.validate({**ON, "morning": "8am"})
    assert reminders.validate({**ON, "quiet_days": [6, 5, 9, 5]})["quiet_days"] == [5, 6]


def test_api_follows_language_and_needs_unlock(unlocked):
    client, state, _ = unlocked
    r = client.put("/api/reminders", json={"enabled": True, "quiet_days": [5, 6]})
    assert r.status_code == 200 and r.json()["language"] == "en"
    client.patch("/api/settings", json={"language": "de"})
    assert client.get("/api/reminders").json()["language"] == "de"
    assert client.put("/api/reminders", json={"morning": "25:00"}).status_code == 400
    assert "reminder" in client.get("/api/reminders/due").json()
    client.post("/api/auth/lock")
    assert client.get("/api/reminders/due").status_code == 401


def test_cli_without_notify_send_is_quiet(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORY_ENGINE_HOME", str(tmp_path))
    monkeypatch.setattr(reminders.shutil, "which", lambda _: None)
    assert reminders.main(["x", "notify"]) == 0
    assert reminders.main(["x"]) == 2
