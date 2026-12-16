from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import require_session
from app.eval import twin_test as tt

router = APIRouter(prefix="/api/twin", tags=["twin"])


class PickIn(BaseModel):
    item_id: int
    choice: int = Field(ge=0, le=1)


@router.get("/summary")
def summary(s=Depends(require_session)):
    return {**tt.summary(s.store), "history": tt.history(s.store)}


class StartIn(BaseModel):
    source: str = Field(default="twin", pattern="^(twin|me_now)$")


@router.post("/runs")
def start(body: StartIn | None = None, s=Depends(require_session)):
    """source=twin: the twin's answer vs mine; source=me_now: a Me Now answer vs mine."""
    try:
        return tt.start_run(s, source=body.source if body else "twin")
    except tt.TwinTestError as exc:
        raise HTTPException(409, str(exc)) from exc


def _run(s, rid: int) -> dict:
    r = tt.get_run(s.store, rid)
    if not r:
        raise HTTPException(404)
    return r


@router.get("/runs/{rid}")
def get(rid: int, s=Depends(require_session)):
    return {**_run(s, rid), "next": tt.next_item(s.store, rid)}


@router.post("/runs/{rid}/pick")
def pick(rid: int, body: PickIn, s=Depends(require_session)):
    try:
        res = tt.pick(s.store, rid, body.item_id, body.choice)
    except LookupError as exc:
        raise HTTPException(404) from exc
    except tt.TwinTestError as exc:
        raise HTTPException(409, str(exc)) from exc
    return {**res, "next": tt.next_item(s.store, rid)}


@router.post("/runs/{rid}/finish")
def finish(rid: int, s=Depends(require_session)):
    _run(s, rid)
    return tt.finish(s.store, rid)


@router.post("/runs/{rid}/cancel")
def cancel(rid: int, s=Depends(require_session)):
    _run(s, rid)
    return tt.cancel(s, rid)
