"""Guard alerts API (Phase 5 step 5)."""

from __future__ import annotations

import json
import os
import secrets
import shutil
import stat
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
    q: dict[int, list] = {}
    if rows:
        marks = ",".join("?" * len(rows))
        for r in s.store.q(
            f"SELECT id, event_id, original_path, restored_at FROM guard_quarantine WHERE event_id IN ({marks})",
            tuple(r["id"] for r in rows),
        ):
            q.setdefault(r["event_id"], []).append(r)
    for r in rows:
        r["items"] = json.loads(r.get("items") or "[]")
        r["quarantine"] = q.get(r["id"], [])
    return {"events": rows}


@router.post("/events/{eid}")
def act(eid: int, body: ActionIn, s=Depends(require_session)):
    row = s.store.one("SELECT * FROM guard_events WHERE id=?", (eid,))
    if not row:
        raise HTTPException(404, "Unknown alert.")
    s.store.x("UPDATE guard_events SET status=?, updated_at=? WHERE id=?", (body.action, now_iso(), eid))
    if body.action == "this_was_me" and row["fingerprint"]:
        members = [i["fingerprint"] for i in json.loads(row.get("items") or "[]") if i.get("fingerprint")]
        save_config(s.config.home, ignore=[*load_config(s.config.home)["ignore"], row["fingerprint"], *members])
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


# ---- quarantine (Phase 6 step 8): a locked folder for risky downloads, always restorable ----------
def _downloads() -> Path:
    return (Path.home() / "Downloads").resolve()


def _qdir(home: Path) -> Path:
    d = home / "quarantine"
    d.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(d, 0o700)
    return d


def _safe_download(raw: str | None) -> Path | None:
    """Only a regular file (not a link) directly inside ~/Downloads may be moved."""
    if not raw:
        return None
    p = Path(raw)
    try:
        if p.is_symlink() or not p.is_file() or p.resolve().parent != _downloads():
            return None
    except OSError:
        return None
    return p


@router.post("/events/{eid}/quarantine")
def quarantine(eid: int, s=Depends(require_session)):
    row = s.store.one("SELECT * FROM guard_events WHERE id=?", (eid,))
    if not row:
        raise HTTPException(404, "Unknown alert.")
    if row["check_name"] != "download":
        raise HTTPException(400, "Only downloaded files can be put in quarantine.")
    paths = [i.get("path") for i in json.loads(row.get("items") or "[]")] or [row["path"]]
    qdir, moved, skipped = _qdir(s.config.home), 0, 0
    for raw in dict.fromkeys(paths):
        p = _safe_download(raw)
        if not p:
            skipped += 1
            continue
        name = secrets.token_hex(16)  # no file name or extension: nothing can open it by accident
        mode = stat.S_IMODE(p.stat().st_mode)
        shutil.move(str(p), qdir / name)
        os.chmod(qdir / name, 0)
        s.store.x(
            "INSERT INTO guard_quarantine (event_id, original_path, stored_name, mode, created_at) VALUES (?,?,?,?,?)",
            (eid, str(p), name, mode, now_iso()),
        )
        moved += 1
    if moved:
        s.store.x("UPDATE guard_events SET status='seen', updated_at=? WHERE id=? AND status='new'", (now_iso(), eid))
        s.store.audit("guard.quarantine", f"guard_event:{eid}", {"files": moved})
    return {"moved": moved, "skipped": skipped}


@router.post("/quarantine/{qid}/restore")
def restore(qid: int, s=Depends(require_session)):
    row = s.store.one("SELECT * FROM guard_quarantine WHERE id=?", (qid,))
    if not row or row["restored_at"]:
        raise HTTPException(404, "Nothing to restore.")
    src = _qdir(s.config.home) / row["stored_name"]
    if not src.exists():
        raise HTTPException(410, "The file is no longer in quarantine.")
    target = Path(row["original_path"])
    if not target.parent.is_dir():
        raise HTTPException(409, "The original folder no longer exists.")
    n = 1
    while target.exists():  # never overwrite a file that took its place
        target = target.with_name(f"{Path(row['original_path']).stem} ({n}){Path(row['original_path']).suffix}")
        n += 1
    os.chmod(src, 0o600)
    shutil.move(str(src), target)
    os.chmod(target, row["mode"] & 0o777)
    s.store.x("UPDATE guard_quarantine SET restored_at=? WHERE id=?", (now_iso(), qid))
    s.store.audit("guard.restore", f"guard_quarantine:{qid}")
    return {"restored": str(target)}
