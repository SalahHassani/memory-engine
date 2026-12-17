"""UX audit group A backend pieces (Phase 4 spec 6): Journal filters, calendar, on this day,
merging duplicate facts with undo, the reminder tip. Synthetic data only."""

from datetime import date, datetime, timedelta

import pytest

from app import reminders
from app.api.reminders import weakest_area_activity
from app.quality import tags


@pytest.fixture
def alex(unlocked):
    client, state, _ = unlocked
    s = state.session
    s.store.set_settings({"user_name": "Alex Beispiel", "extract_on_save": False})
    return client, s


def test_journal_filters_and_paging(alex):
    client, s = alex
    a = s.store.add_entry("text", "Night shift at the hospital again, my sister called during the break.")
    s.store.add_entry("voice", "Walked by the river and thought about the move.")
    b = s.store.add_entry("text", "Quiet morning.")
    s.store.update_entry(b["id"], mood="calm")
    tags.tag_entry(s.store, a)
    ids = lambda **p: [e["id"] for e in client.get("/api/entries", params=p).json()]  # noqa: E731
    assert len(ids(source="voice")) == 1
    assert ids(tag="person:sister") == [a["id"]]
    assert ids(mood="calm") == [b["id"]]
    first = client.get("/api/entries", params={"limit": 1}).json()[0]
    assert len(ids(before_id=first["id"])) == 2


def test_calendar_and_on_this_day(alex):
    client, s = alex
    last_year = (date.today().replace(year=date.today().year - 1)).isoformat() + "T12:00:00"
    s.store.add_entry("text", "A year ago today: first day at the new ward.", created_at=last_year)
    s.store.add_entry("text", "Today again.")
    month = date.today().strftime("%Y-%m")
    days = client.get("/api/entries-calendar", params={"month": month}).json()["days"]
    assert sum(days.values()) == 1
    assert client.get("/api/entries-calendar", params={"month": "May"}).status_code == 422
    otd = client.get("/api/entries-on-this-day").json()["entries"]
    assert [e["text"] for e in otd] == ["A year ago today: first day at the new ward."]


def test_merge_duplicate_facts_with_undo(alex):
    client, s = alex
    a = s.store.add_fact("me", "lives_in", "Leipzig", status="confirmed")
    b = s.store.add_fact("me", "lives_in", "Leipzig, Germany", status="suggested")
    s.store.add_fact("me", "likes", "Leipzig", status="suggested")  # other relation: not a duplicate
    pairs = client.get("/api/facts-duplicates").json()["pairs"]
    assert len(pairs) == 1 and pairs[0]["keep"]["id"] == a["id"] and pairs[0]["remove"]["id"] == b["id"]
    r = client.post("/api/facts-merge", json={"keep_id": a["id"], "remove_id": b["id"]}).json()
    assert (
        s.store.get_fact(b["id"])["status"] == "outdated" and client.get("/api/facts-duplicates").json()["pairs"] == []
    )
    client.post("/api/facts-merge/undo", json={"keep_id": a["id"], "remove_id": b["id"],
                                              "keep_status": r["keep_status"], "remove_status": r["remove_status"]})  # fmt: skip
    assert s.store.get_fact(b["id"])["status"] == "suggested"


def test_reminder_suggests_weakest_area_activity_without_private_text(alex, monkeypatch):
    client, s = alex
    assert weakest_area_activity(s.store) in ("practice", "interview", "cards", "life_story")
    client.put("/api/reminders", json={"enabled": True, "morning": "08:00"})
    monkeypatch.setattr(reminders, "datetime", type("D", (datetime,), {"now": classmethod(
        lambda cls, tz=None: datetime.combine(date.today(), datetime.min.time()) + timedelta(hours=8, minutes=5))}))  # fmt: skip
    r = client.get("/api/reminders/due").json()["reminder"]
    assert r["text"].startswith("Time for your morning check-in. Today's tip:")
    assert "Alex" not in r["text"]
