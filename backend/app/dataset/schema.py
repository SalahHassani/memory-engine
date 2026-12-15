"""Shared vocabulary for training examples (Phase 2 spec section 2)."""

from __future__ import annotations

TYPES = ("opinion", "decision", "habit", "value", "style", "story", "correction", "knowledge")
# Life areas. Also the cells of the coverage map (step 5).
TOPICS = (
    "work",
    "family",
    "relationships",
    "friends",
    "health",
    "money",
    "learning",
    "values",
    "humor",
    "culture",
    "opinions",
    "decisions",
    "childhood",
    "daily_life",
    "other",
)
LANGUAGES = ("de", "en", "ur", "tr", "ar", "fr", "es", "it", "pl", "ru", "other")
# Memory-screen topics -> life areas, for examples built from facts.
FACT_TOPIC_TO_AREA = {
    "people": "relationships",
    "work": "work",
    "goals": "decisions",
    "habits": "daily_life",
    "preferences": "opinions",
    "places": "daily_life",
    "events": "daily_life",
    "health": "health",
    "other": "other",
}
QUALITY_THRESHOLD = 0.5  # below: auto-rejected (kept in the visible "rejected" list)
DUPLICATE_SIMILARITY = 0.92


def system_message(user_name: str | None) -> dict:
    name = (user_name or "").strip() or "me"
    return {"role": "system", "content": f"You are {name}. Speak as yourself."}
