import json

from app.memory.facts import normalize_relation, parse_extraction

GOOD = {
    "facts": [
        {
            "subject": "I",
            "relation": "works as",
            "object": "nurse",
            "topic": "work",
            "confidence": 0.9,
            "sensitivity": "normal",
            "valid_from": None,
        },
        {
            "subject": "me",
            "relation": "has_appointment",
            "object": "Anerkennung office",
            "topic": "events",
            "confidence": 1.7,
            "sensitivity": "normal",
            "valid_from": "2026-12-20",
        },
        {
            "subject": "me",
            "relation": "has",
            "object": "asthma",
            "topic": "health",
            "confidence": 0.8,
            "sensitivity": "normal",
            "valid_from": "not a date",
        },
    ],
    "episode": {"summary": "Had a long shift and booked the Anerkennung appointment.", "happened_on": "2026-12-15"},
    "mood": "tired",
}


def test_parses_clean_json():
    ex = parse_extraction(json.dumps(GOOD))
    assert len(ex.facts) == 3
    f0 = ex.facts[0]
    assert (f0.subject, f0.relation, f0.object, f0.topic) == ("me", "works_as", "nurse", "work")
    assert ex.facts[1].confidence == 1.0  # clamped
    assert ex.facts[1].valid_from == "2026-12-20"
    assert ex.facts[2].valid_from is None  # invalid date dropped
    assert ex.facts[2].sensitivity == "private"  # health defaults to private
    assert ex.episode_date == "2026-12-15" and ex.mood == "tired"


def test_parses_fenced_json_with_prose():
    raw = "Sure! Here you go:\n```json\n" + json.dumps(GOOD) + "\n```\nHope that helps."
    assert len(parse_extraction(raw).facts) == 3


def test_skips_bad_items_but_keeps_good_ones():
    raw = {
        "facts": [
            {"subject": "", "relation": "x", "object": "y"},
            "nonsense",
            {"subject": "me", "relation": "likes", "object": "tea", "topic": "weird", "confidence": "high"},
        ],
        "episode": None,
        "mood": None,
    }
    ex = parse_extraction(raw, default_date="2026-12-15")
    assert len(ex.facts) == 1
    assert ex.facts[0].topic == "other" and ex.facts[0].confidence == 0.5
    assert len(ex.errors) == 2
    assert ex.episode_summary is None


def test_deduplicates_and_handles_garbage():
    dup = {"facts": [GOOD["facts"][0], dict(GOOD["facts"][0], subject="me")], "episode": None}
    assert len(parse_extraction(dup).facts) == 1
    assert parse_extraction("not json at all").errors == ["response was not valid JSON"]
    assert parse_extraction("[1,2]").errors


def test_normalize_relation():
    assert normalize_relation("Lives In") == "lives_in"
    assert normalize_relation("  ") == "related_to"
