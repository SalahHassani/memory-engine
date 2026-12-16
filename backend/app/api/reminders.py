"""Local reminders API (Phase 3 spec section 5)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app import reminders
from app.api.deps import get_state, require_session

router = APIRouter(prefix="/api/reminders", tags=["reminders"])


class RemindersIn(BaseModel):
    enabled: bool = False
    morning: str | None = Field(default="08:00", max_length=5)
    evening: str | None = Field(default="20:00", max_length=5)
    weekly: str | None = Field(default="18:00", max_length=5)
    quiet_days: list[int] = Field(default_factory=list, max_length=7)


@router.get("")
def get(s=Depends(require_session), state=Depends(get_state)):
    return reminders.load(state.config.home)


@router.put("")
def put(body: RemindersIn, s=Depends(require_session), state=Depends(get_state)):
    try:
        cfg = {**body.model_dump(), "language": s.store.get_settings().get("language", "en")}
        return reminders.save(cfg, state.config.home)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc


@router.get("/due")
def due(s=Depends(require_session), state=Depends(get_state)):
    """Polled by the open app about once a minute; returns a generic text or nothing."""
    return {"reminder": reminders.take_due(state.config.home)}
