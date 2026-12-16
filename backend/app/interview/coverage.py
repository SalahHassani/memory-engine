"""Coverage map (Phase 2 spec section 5): how many approved examples each life area has.
Weak areas "glow" on the map and are where Interview mode asks next."""

from __future__ import annotations

from app.dataset.schema import TOPICS

# The map's cells, in display order. "other" is not a life area, so it isn't on the map.
AREAS: tuple[str, ...] = tuple(t for t in TOPICS if t != "other")
LABELS = {
    "en": {
        "work": "Work", "family": "Family", "relationships": "Relationships", "friends": "Friends",
        "health": "Health", "money": "Money", "learning": "Learning", "values": "Values", "humor": "Humor",
        "culture": "Culture", "opinions": "Opinions (news, tech)", "decisions": "Decisions",
        "childhood": "Childhood stories", "daily_life": "Daily life",
    },
    "de": {
        "work": "Arbeit", "family": "Familie", "relationships": "Beziehungen", "friends": "Freunde",
        "health": "Gesundheit", "money": "Geld", "learning": "Lernen", "values": "Werte", "humor": "Humor",
        "culture": "Kultur", "opinions": "Meinungen (News, Technik)", "decisions": "Entscheidungen",
        "childhood": "Kindheitsgeschichten", "daily_life": "Alltag",
    },
}  # fmt: skip
MILESTONE = 1000
TARGET_PER_AREA = MILESTONE // len(AREAS)  # ~71: a balanced first dataset


def coverage(store, language: str = "en") -> dict:
    counts = {
        r["topic"]: r["c"]
        for r in store.q("SELECT topic, COUNT(*) c FROM training_examples WHERE status='approved' GROUP BY topic")
    }
    pending = {
        r["topic"]: r["c"]
        for r in store.q("SELECT topic, COUNT(*) c FROM training_examples WHERE status='pending' GROUP BY topic")
    }
    values = [counts.get(a, 0) for a in AREAS]
    avg = sum(values) / len(values)
    labels = LABELS.get(language, LABELS["en"])
    cells = []
    for a, n in zip(AREAS, values, strict=True):
        # Weak: clearly behind the others (or nearly empty while the dataset is young).
        weak = n < max(3, 0.5 * avg)
        cells.append({"area": a, "label": labels[a], "approved": n, "pending": pending.get(a, 0),
                      "level": round(min(1.0, n / TARGET_PER_AREA), 3), "weak": weak})  # fmt: skip
    return {"target_per_area": TARGET_PER_AREA, "areas": cells, "weakest": weakest_areas(cells)}


def weakest_areas(cells: list[dict], n: int = 5) -> list[str]:
    return [
        c["area"] for c in sorted(cells, key=lambda c: (c["approved"] + 0.5 * c["pending"], AREAS.index(c["area"])))
    ][:n]
