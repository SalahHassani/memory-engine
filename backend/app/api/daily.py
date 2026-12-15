from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import require_session
from app.daily.consolidate import process_today
from app.daily.report import build_report
from app.db.store import today_local

router = APIRouter(prefix="/api/daily", tags=["daily"])


@router.post("/process")
def process(s=Depends(require_session)):
    return process_today(s)


@router.get("/reports")
def reports(s=Depends(require_session)):
    return s.store.list_reports()


@router.get("/today")
def today(s=Depends(require_session)):
    """Live snapshot (not saved) for the growth ring on the home screen."""
    return build_report(s.store, today_local(), s.store.get_settings().get("language", "en"))
