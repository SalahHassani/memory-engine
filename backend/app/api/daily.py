from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from app.api.deps import require_session
from app.daily import rhythm
from app.daily.consolidate import process_today
from app.daily.report import build_report
from app.db.store import today_local

router = APIRouter(prefix="/api/daily", tags=["daily"])


def _lang(s) -> str:
    return s.store.get_settings().get("language", "en")


@router.post("/process")
def process(s=Depends(require_session)):
    return process_today(s)


@router.get("/reports")
def reports(s=Depends(require_session)):
    return s.store.list_reports()


@router.get("/today")
def today(s=Depends(require_session)):
    """Live snapshot (not saved) for the growth ring on the home screen."""
    return build_report(s.store, today_local(), _lang(s))


# ---- Phase 3 step 5: daily and weekly rhythm -----------------------------------
class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


class Answer(BaseModel):
    question: str = Field(default="", max_length=500)
    answer: str = Field(default="", max_length=4000)


class ReflectionIn(BaseModel):
    answers: list[Answer] = Field(min_length=1, max_length=3)


class WeeklyIn(BaseModel):
    answer: str = Field(default="", max_length=4000)


@router.get("/morning")
def morning(s=Depends(require_session)):
    return rhythm.morning(s.store, today_local(), _lang(s))


@router.post("/checkin")
def checkin(body: TextIn, s=Depends(require_session)):
    e = rhythm.save_entry(s, "checkin", body.text)
    return s.store.get_entry(e["id"])


@router.get("/evening")
def evening(s=Depends(require_session)):
    return rhythm.evening(s.store, today_local(), _lang(s))


@router.post("/reflection")
def reflection(body: ReflectionIn, s=Depends(require_session)):
    return rhythm.save_reflection(s, [a.model_dump() for a in body.answers], _lang(s))


@router.get("/weekly")
def weekly_preview(s=Depends(require_session)):
    return rhythm.build_weekly(s.store, today_local(), _lang(s))


@router.post("/weekly")
def weekly_save(body: WeeklyIn, s=Depends(require_session)):
    return rhythm.save_weekly(s, today_local(), _lang(s), body.answer)


@router.get("/weekly/reports")
def weekly_reports(s=Depends(require_session)):
    return rhythm.list_weekly(s.store)


@router.get("/today-panel")
def today_panel(s=Depends(require_session)):
    from app.daily.today import today

    return today(s)
