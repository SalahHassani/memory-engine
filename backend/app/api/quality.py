"""Data quality (Phase 4 spec 4): entry tags as chips, sensitive suggestions, duplicates."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import require_session
from app.quality import duplicates, health, tags

router = APIRouter(prefix="/api", tags=["quality"])


class TagIn(BaseModel):
    kind: Literal["topic", "person", "mood", "place", "language", "time"]
    value: str = Field(min_length=1, max_length=60)


class MergeIn(BaseModel):
    keep_id: int
    remove_id: int


class PairIn(BaseModel):
    a: int
    b: int


@router.get("/entries/{eid}/tags")
def entry_tags(eid: int, s=Depends(require_session)):
    if not s.store.get_entry(eid):
        raise HTTPException(404)
    return {"tags": tags.tags_for(s.store, eid)}


@router.post("/entries/{eid}/tags")
def add_tag(eid: int, body: TagIn, s=Depends(require_session)):
    if not s.store.get_entry(eid):
        raise HTTPException(404)
    if body.kind == "person" and any(p.name.lower() == body.value.strip().lower() for p in _people(s)):
        raise HTTPException(422, "Use the role (like 'sister'), not the name.")
    return {"tags": tags.add_tag(s.store, eid, body.kind, body.value)}


def _people(s):
    from app.memory.people import all_people

    return all_people(s.store)


@router.post("/tags/{tid}/{action}")
def tag_action(tid: int, action: Literal["confirm", "dismiss"], s=Depends(require_session)):
    t = tags.set_status(s.store, tid, "confirmed" if action == "confirm" else "dismissed")
    if t is None:
        raise HTTPException(404)
    return {"tag": t, "tags": tags.tags_for(s.store, t["entry_id"])}


@router.get("/quality/sensitive")
def sensitive(s=Depends(require_session)):
    return {"items": tags.open_sensitivity(s.store)}


@router.get("/quality/duplicates")
def get_duplicates(s=Depends(require_session)):
    return {"pairs": duplicates.find(s.store)}


@router.post("/quality/duplicates/merge")
def merge(body: MergeIn, s=Depends(require_session)):
    try:
        out = duplicates.merge(s.store, body.keep_id, body.remove_id)
    except LookupError as exc:
        raise HTTPException(404) from exc
    s.jobs.enqueue("embed", {"entry_id": body.keep_id})
    return out


@router.post("/quality/duplicates/dismiss")
def dismiss(body: PairIn, s=Depends(require_session)):
    duplicates.dismiss(s.store, body.a, body.b)
    return {"ok": True}


@router.post("/quality/merges/{mid}/undo")
def undo_merge(mid: int, s=Depends(require_session)):
    try:
        out = duplicates.undo(s.store, mid)
    except LookupError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    for eid in (out["restored"], out["kept"]):
        s.jobs.enqueue("embed", {"entry_id": eid})
    return out


@router.get("/quality/stats")
def quality_stats(s=Depends(require_session)):
    st = s.store
    by_origin = {
        r["origin_quality"]: r["c"]
        for r in st.q(
            "SELECT origin_quality, COUNT(*) c FROM training_examples WHERE status='approved' GROUP BY origin_quality"
        )
    }
    approved = sum(by_origin.values())
    short = st.one(
        "SELECT COUNT(*) c FROM entries WHERE length(trim(text)) > 0 AND "
        "(length(trim(text)) - length(replace(trim(text), ' ', '')) + 1) < ?",
        (tags.SHORT_WORDS,),
    )["c"]
    return {
        "approved": approved,
        "by_origin": {k: by_origin.get(k, 0) for k in ("own_words", "light_edit", "generated")},
        "own_words_ratio": round(by_origin.get("own_words", 0) / approved, 3) if approved else None,
        "own_words_target": 0.6,
        "gold": st.one("SELECT COUNT(*) c FROM training_examples WHERE gold=1 AND status != 'rejected'")["c"],
        "short_entries": short,
        "sensitive_open": len(tags.open_sensitivity(st, 1000)),
    }


@router.get("/data-health")
def data_health(s=Depends(require_session)):
    return health.health(s.store, s.store.get_settings().get("language", "en"))
