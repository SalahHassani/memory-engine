"""Talk walk splitting and calendar import (Phase 4 spec 2.3, 14)."""

from datetime import UTC, datetime
from pathlib import Path

from app.capture import ics, talkwalk
from app.memory.embeddings import HashEmbedder

FIX = Path(__file__).parent / "fixtures"


def _embed(xs):
    return HashEmbedder(384).embed(xs)


def test_splitter_finds_the_three_topics_in_a_fixture():
    text = (FIX / "talk_walk_en.txt").read_text(encoding="utf-8").replace("\n", " ")
    parts = talkwalk.split(text, _embed)
    assert len(parts) == 3, parts
    assert "bike" in parts[0] and "Mia" not in parts[0]
    assert "Mia" in parts[1] and "client" not in parts[1]
    assert parts[2].startswith("Another thing, the work project")
    assert [talkwalk.guess_topic(p) for p in parts] == ["health", "family", "work"]
    assert " ".join(parts).split() == text.split()  # nothing lost, nothing added


def test_german_cue_phrases_and_short_talks():
    de = (
        "Heute war ein guter Tag im Büro, das Projekt läuft endlich und der Kunde ist zufrieden mit dem Entwurf. " * 4
        + "Übrigens hat Mia angerufen, meine Schwester zieht um und braucht Hilfe mit den Kisten am Samstag. " * 4
    )
    parts = talkwalk.split(de, _embed)
    assert len(parts) == 2 and parts[1].startswith("Übrigens")
    assert talkwalk.split("Just a short thought.", _embed) == ["Just a short thought."]
    assert talkwalk.split("", _embed) == []


def test_talk_walk_upload_becomes_one_entry_per_topic(unlocked, monkeypatch):
    client, state, _ = unlocked
    text = (FIX / "talk_walk_en.txt").read_text(encoding="utf-8")
    monkeypatch.setattr(state.session.transcriber, "text", text, raising=False)
    r = client.post("/api/entries/talk-walk", files={"audio": ("walk.webm", b"\x1aE\xdf\xa3" * 500, "audio/webm")})
    assert r.status_code == 200, r.text
    walk = [e for e in client.get("/api/entries").json() if e["kind"] == "talk_walk"]
    assert len(walk) == 3
    first = next(e for e in walk if e["id"] == r.json()["id"])
    assert first["media_id"] and first["meta"]["part"] == 1 and first["meta"]["of"] == 3
    assert {e["meta"]["walk"] for e in walk} == {first["id"]}
    assert sorted(e["meta"]["topic"] for e in walk) == ["family", "health", "work"]


def test_long_voice_memo_becomes_a_talk_walk(unlocked, monkeypatch):
    client, state, _ = unlocked
    text = (FIX / "talk_walk_en.txt").read_text(encoding="utf-8")
    monkeypatch.setattr(state.session.transcriber, "text", text, raising=False)
    monkeypatch.setattr(
        type(state.session.transcriber), "transcribe", lambda self, a, language=None: (text, 600.0, "en")
    )
    client.post("/api/entries/voice", files={"audio": ("n.webm", b"\x1aE\xdf\xa3" * 50, "audio/webm")})
    kinds = [e["kind"] for e in client.get("/api/entries").json()]
    assert kinds.count("talk_walk") == 3 and "voice" not in kinds


def test_ics_parse_keeps_no_attendees_and_handles_dates():
    evs = ics.parse((FIX / "alex_calendar.ics").read_bytes())
    by = {e["summary"]: e for e in evs}
    assert "Dentist" not in by  # cancelled
    climb = by["Climbing with Jonas"]
    assert climb["start"] == "2026-03-12T17:30:00+00:00"  # Berlin (CET) -> UTC
    assert climb["description"] == "Bring chalk, shoes.\nTop rope only."
    assert "jonas@example.org" not in repr(evs) and "Jonas Muster" not in repr(evs)
    assert by["Mia's birthday"]["all_day"] and by["Mia's birthday"]["recurring"]
    assert by["Mia's birthday"]["start"] == "2026-03-21"
    assert any(s.startswith("Design review: bakery app onboarding with a very long title that wraps") for s in by)


def test_import_only_past_events_once_and_list_by_month(unlocked):
    client, state, _ = unlocked
    data = (FIX / "alex_calendar.ics").read_bytes()
    res = ics.import_events(state.session.store, data, now=datetime(2026, 12, 16, tzinfo=UTC))
    assert res == {"added": 3, "future_skipped": 1, "duplicates": 0, "found": 4}
    r = client.post("/api/calendar/import", files={"file": ("cal.ics", data, "text/calendar")})
    assert r.json()["duplicates"] == 3
    march = client.get("/api/calendar", params={"day_from": "2026-03-01", "day_to": "2026-03-31"}).json()
    assert [e["summary"] for e in march] == ["Climbing with Jonas", "Mia's birthday"]
    assert client.post("/api/calendar/import", files={"file": ("x.ics", b"hello", "text/calendar")}).status_code == 415
    assert client.delete("/api/calendar").json()["deleted"] == 3


def test_evening_reflection_asks_about_todays_event(unlocked):
    _, state, _ = unlocked
    from app.daily.rhythm import evening_questions

    store = state.session.store
    store.x(
        "INSERT INTO calendar_events (uid, start, all_day, summary, imported_at) VALUES ('u', '2026-12-16', 1, 'Job interview', 'x')"
    )
    qs = evening_questions(store, "2026-12-16", "en")
    assert "Today you had “Job interview” in your calendar. How was it?" in qs
    assert any("Gestern" in q for q in evening_questions(store, "2026-12-17", "de"))
