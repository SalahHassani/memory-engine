"""Two Futures + decision journal API (Phase 3 spec sections 2 and 4)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.ai.client import AIError, NoApiKey, SpendingCapReached
from app.api.deps import require_session
from app.decisions import service as dec

router = APIRouter(prefix="/api/decisions", tags=["decisions"])


class FuturesIn(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    options: list[str] = Field(min_length=2, max_length=3)


class DecisionIn(FuturesIn):
    chosen: str = Field(default="", max_length=300)
    reason: str = Field(default="", max_length=2000)
    feeling: str = Field(default="", max_length=2000)
    expectation: str = Field(default="", max_length=2000)
    confidence: int | None = Field(default=None, ge=0, le=100)
    futures: list[dict] | None = None


class FollowupIn(BaseModel):
    outcome: str = Field(min_length=1, max_length=4000)
    matched_expectation: float = Field(ge=0, le=1)


@router.post("/two-futures")
def two_futures(body: FuturesIn, s=Depends(require_session)):
    try:
        return dec.two_futures(s.store, s.retriever, s.ai, s.config, body.question, body.options)
    except dec.DecisionError as exc:
        raise HTTPException(400, str(exc)) from exc
    except NoApiKey as exc:
        raise HTTPException(428, str(exc)) from exc
    except SpendingCapReached as exc:
        raise HTTPException(402, str(exc)) from exc
    except AIError as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("")
def list_all(s=Depends(require_session)):
    return {"decisions": dec.list_decisions(s.store), "patterns": dec.patterns(s.store)}


@router.post("")
def save(body: DecisionIn, s=Depends(require_session)):
    try:
        return dec.save_decision(s.store, body.model_dump())
    except dec.DecisionError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.delete("/{did}")
def delete(did: int, s=Depends(require_session)):
    if not dec.delete_decision(s.store, did):
        raise HTTPException(404, "not found")
    return {"ok": True}


@router.get("/followups/due")
def due(s=Depends(require_session)):
    return {"followups": dec.due_followups(s.store)}


@router.post("/followups/{fid}")
def answer(fid: int, body: FollowupIn, s=Depends(require_session)):
    try:
        return dec.answer_followup(s.store, fid, body.outcome, body.matched_expectation)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except dec.DecisionError as exc:
        raise HTTPException(400, str(exc)) from exc
