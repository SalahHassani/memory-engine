"""Calendar import (.ics) and the event timeline (Phase 4 spec 2.3). Import only, no sync."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile

from app.api.deps import require_session
from app.capture import ics

router = APIRouter(prefix="/api/calendar", tags=["calendar"])


@router.post("/import")
async def import_ics(file: UploadFile = File(...), s=Depends(require_session)):
    data = await file.read(ics.MAX_BYTES + 1)
    try:
        return ics.import_events(s.store, data)
    except ics.IcsError as exc:
        raise HTTPException(415 if "isn't a calendar" in str(exc) else 413, str(exc)) from exc


@router.get("")
def list_events(day_from: str, day_to: str, s=Depends(require_session)):
    return ics.events_between(s.store, day_from, day_to)


@router.get("/stats")
def stats(s=Depends(require_session)):
    r = s.store.one("SELECT COUNT(*) AS n, MIN(start) AS first, MAX(start) AS last FROM calendar_events")
    return {"events": r["n"], "first": r["first"], "last": r["last"]}


@router.delete("")
def delete_all(s=Depends(require_session)):
    n = s.store.one("SELECT COUNT(*) AS n FROM calendar_events")["n"]
    s.store.x("DELETE FROM calendar_events")
    s.store.audit("calendar.delete_all")
    return {"deleted": n}
