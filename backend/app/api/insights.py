"""Phase 6 step 5: timeline and weekly "what changed" card."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query

from app.api.deps import require_session
from app.db.store import today_local
from app.insights import timeline as tl
from app.insights import weekly

router = APIRouter(prefix="/api/insights", tags=["insights"])
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _lang(s) -> str:
    return s.store.get_settings().get("language", "en")


@router.get("/timeline")
def timeline(
    start: str | None = Query(None, alias="from"),
    end: str | None = Query(None, alias="to"),
    kinds: str = "",
    limit: int = Query(300, ge=1, le=1000),
    s=Depends(require_session),
):
    d_start, d_end = tl.default_range(today_local())
    start, end = start or d_start, end or d_end
    if not (DAY.match(start) and DAY.match(end)) or start > end:
        raise HTTPException(422, "from/to must be YYYY-MM-DD and from <= to")
    wanted = {k for k in kinds.split(",") if k} or None
    return {"from": start, "to": end, "items": tl.timeline(s.store, start, end, wanted, limit)}


@router.get("/weekly")
def weekly_card(s=Depends(require_session)):
    report = weekly.what_changed(s.store, today_local())
    return {**report, "summary": weekly.cached_summary(s.store, report["week_start"])}


@router.post("/weekly/summary")
def weekly_summary(s=Depends(require_session)):
    report = weekly.what_changed(s.store, today_local())
    return weekly.write_summary(s.store, s.router, report, _lang(s))
