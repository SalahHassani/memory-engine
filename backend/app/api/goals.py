"""Goals screen API (Phase 3 spec section 4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import require_session
from app.goals import service as goals

router = APIRouter(prefix="/api/goals", tags=["goals"])


class GoalIn(BaseModel):
    title: str | None = Field(default=None, max_length=200)
    why: str | None = Field(default=None, max_length=2000)
    area: str | None = None
    target_date: str | None = None
    status: str | None = None
    next_step: str | None = Field(default=None, max_length=2000)


class LinkIn(BaseModel):
    status: str = Field(pattern="^(confirmed|unlinked)$")


def _bad(exc: goals.GoalError):
    return HTTPException(400, str(exc))


@router.get("")
def list_goals(status: str | None = None, s=Depends(require_session)):
    return {"goals": goals.list_goals(s.store, status), "areas": list(goals.AREAS), "statuses": list(goals.STATUSES)}


@router.post("")
def create(body: GoalIn, s=Depends(require_session)):
    try:
        return goals.create_goal(s.store, body.model_dump(exclude_none=True))
    except goals.GoalError as exc:
        raise _bad(exc) from exc


@router.patch("/{gid}")
def update(gid: int, body: GoalIn, s=Depends(require_session)):
    try:
        g = goals.update_goal(s.store, gid, body.model_dump(exclude_unset=True))
    except goals.GoalError as exc:
        raise _bad(exc) from exc
    if not g:
        raise HTTPException(404, "No such goal")
    return g


@router.delete("/{gid}")
def delete(gid: int, s=Depends(require_session)):
    if not goals.delete_goal(s.store, gid):
        raise HTTPException(404, "No such goal")
    return {"deleted": gid}


@router.get("/suggestions")
def suggestions(s=Depends(require_session)):
    return goals.suggestions(s.store)


@router.post("/suggestions/{fact_id}/accept")
def accept(fact_id: int, body: GoalIn | None = None, s=Depends(require_session)):
    try:
        return goals.accept_suggestion(s.store, fact_id, body.model_dump(exclude_none=True) if body else None)
    except goals.GoalError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.post("/suggestions/{fact_id}/dismiss")
def dismiss(fact_id: int, s=Depends(require_session)):
    goals.dismiss_suggestion(s.store, fact_id)
    return {"dismissed": fact_id}


@router.put("/{gid}/links/{entry_id}")
def set_link(gid: int, entry_id: int, body: LinkIn, s=Depends(require_session)):
    if not goals.set_link(s.store, gid, entry_id, body.status):
        raise HTTPException(404, "No such goal or entry")
    return goals.get_goal(s.store, gid)
