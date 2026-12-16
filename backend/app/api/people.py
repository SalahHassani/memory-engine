"""People map and contradictions (Phase 4 spec 3.5)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import require_session
from app.memory import contradictions, people

router = APIRouter(prefix="/api", tags=["people"])


class PersonIn(BaseModel):
    display_name: str = Field(min_length=1, max_length=80)
    role: str = Field(default="", max_length=40)
    notes: str = Field(default="", max_length=2000)


class PersonPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=80)
    role: str | None = Field(default=None, max_length=40)
    notes: str | None = Field(default=None, max_length=2000)


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    sensitivity: Literal["normal", "private", "secret"] = "normal"


class ResolveIn(BaseModel):
    outcome: Literal["changed", "old_true", "both", "dismissed"]
    answer: str | None = Field(default=None, max_length=2000)


def _lang(s) -> str:
    return s.store.get_settings().get("language", "en")


@router.get("/people")
def list_people(s=Depends(require_session)):
    return {"people": people.list_people(s.store)}


@router.post("/people")
def add_person(body: PersonIn, s=Depends(require_session)):
    return people.add(s.store, body.display_name, body.role, body.notes)


@router.patch("/people/{pid}")
def patch_person(pid: int, body: PersonPatch, s=Depends(require_session)):
    p = people.update(s.store, pid, **body.model_dump(exclude_none=True))
    if p is None:
        raise HTTPException(404)
    return p


@router.delete("/people/{pid}")
def hide_person(pid: int, s=Depends(require_session)):
    """Removes the person from the map. The name stays known locally so it is still kept
    out of examples; POST /people/{pid}/restore undoes this."""
    if not people.hide(s.store, pid):
        raise HTTPException(404)
    return {"ok": True}


@router.post("/people/{pid}/restore")
def restore_person(pid: int, s=Depends(require_session)):
    if not people.hide(s.store, pid, hidden=False):
        raise HTTPException(404)
    return {"ok": True}


@router.get("/people/next-question")
def next_question(s=Depends(require_session)):
    return {"next": people.next_person(s.store, _lang(s))}


@router.post("/people/{pid}/answer")
def answer_person(pid: int, body: AnswerIn, s=Depends(require_session)):
    if not body.text.strip():
        raise HTTPException(422, "empty answer")
    try:
        return people.answer(s, pid, body.text, body.sensitivity)
    except LookupError as exc:
        raise HTTPException(404) from exc


@router.get("/contradictions")
def open_contradictions(s=Depends(require_session)):
    return {"items": contradictions.open_items(s.store, _lang(s))}


@router.post("/contradictions/{cid}")
def resolve_contradiction(cid: int, body: ResolveIn, s=Depends(require_session)):
    try:
        out = contradictions.resolve(s.store, cid, body.outcome, body.answer, _lang(s))
    except LookupError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    for fid in (out.get("old_fact_id"), out.get("new_fact_id")):
        if fid and (f := s.store.get_fact(fid)):
            s.retriever.index_fact(f)
    return out
