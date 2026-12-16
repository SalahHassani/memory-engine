from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import require_session
from app.interview import questions
from app.interview.coverage import coverage

router = APIRouter(prefix="/api/interview", tags=["interview"])


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=20000)
    kind: Literal["reflection", "checkin"] = "reflection"
    sensitivity: Literal["normal", "private", "secret"] = "normal"


@router.get("/coverage")
def get_coverage(s=Depends(require_session)):
    return coverage(s.store, s.store.get_settings().get("language", "en"))


@router.post("/start")
def start(s=Depends(require_session)):
    """A session of up to 5 questions, weakest areas first (reuses unanswered ones)."""
    return {"questions": questions.next_questions(s)}


@router.get("/checkin-question")
def checkin_question(s=Depends(require_session)):
    """One question from the weakest area for the morning/evening check-in."""
    return {"question": questions.checkin_question(s)}


@router.post("/questions/{question_id}/answer")
def answer(question_id: int, body: AnswerIn, s=Depends(require_session)):
    if not body.text.strip():
        raise HTTPException(422, "empty answer")
    try:
        return questions.answer(s, question_id, body.text, kind=body.kind, sensitivity=body.sensitivity)
    except LookupError as exc:
        raise HTTPException(404) from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc


@router.post("/questions/{question_id}/skip")
def skip(question_id: int, s=Depends(require_session)):
    if not questions.skip(s.store, question_id):
        raise HTTPException(404)
    return {"ok": True}
