"""Guard alerts API (Phase 5 step 5)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import require_session
from app.db.store import now_iso
from app.guard.config import CONFIG, STATE, load_config, save_config

router = APIRouter(prefix="/api/guard", tags=["guard"])
UNIT = Path.home() / ".config" / "systemd" / "user" / "memory-engine-guard.service"


class ActionIn(BaseModel):
    action: str = Field(pattern="^(seen|this_was_me|dismissed)$")


@router.get("/events")
def events(status: str | None = None, limit: int = 50, s=Depends(require_session)):
    from app.capture.inbox import drain, pending_files

    if pending_files(s.config.home):
        drain(s)  # pick up alerts the guard sealed while the app was locked
    where, params = ("WHERE status=?", (status,)) if status else ("", ())
    rows = s.store.q(
        f"SELECT * FROM guard_events {where} ORDER BY detected_at DESC LIMIT ?", (*params, max(1, min(limit, 500)))
    )
    return {"events": rows}


@router.post("/events/{eid}")
def act(eid: int, body: ActionIn, s=Depends(require_session)):
    row = s.store.one("SELECT * FROM guard_events WHERE id=?", (eid,))
    if not row:
        raise HTTPException(404, "Unknown alert.")
    s.store.x("UPDATE guard_events SET status=?, updated_at=? WHERE id=?", (body.action, now_iso(), eid))
    if body.action == "this_was_me" and row["fingerprint"]:
        save_config(s.config.home, ignore=[*load_config(s.config.home)["ignore"], row["fingerprint"]])
    s.store.audit(f"guard.{body.action}", f"guard_event:{eid}")
    return {"id": eid, "status": body.action}


@router.get("/status")
def status(s=Depends(require_session)):
    home = s.config.home
    state = home / STATE
    return {
        "installed": UNIT.exists(),
        "last_run": state.stat().st_mtime if state.exists() else None,
        "watched_folders": len(load_config(home)["folders"]) if (home / CONFIG).exists() else 0,
        "new_alerts": s.store.one("SELECT COUNT(*) c FROM guard_events WHERE status='new'")["c"],
    }
