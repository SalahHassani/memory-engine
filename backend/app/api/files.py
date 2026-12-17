"""Files API: watched folders (Phase 5)."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api.deps import require_session
from app.files import service
from app.files.extract import ocr_available
from app.files.folders import FolderError

router = APIRouter(prefix="/api/files", tags=["files"])


class FolderIn(BaseModel):
    path: str = Field(min_length=1, max_length=4096)


class FolderPatch(BaseModel):
    index_content: bool | None = None
    include_guard: bool | None = None


@router.get("/folders")
async def folders(s=Depends(require_session)):
    rows = service.list_folders(s.store)
    for r in rows:
        r["preview"] = await run_in_threadpool(service.preview, Path(r["path"]))
    return {"folders": rows, "suggestions": service.suggestions(s.store), "ocr_available": ocr_available()}


@router.post("/folders")
def add(body: FolderIn, s=Depends(require_session)):
    try:
        row = service.add_folder(s.store, body.path)
    except FolderError as exc:
        raise HTTPException(400, str(exc)) from None
    s.jobs.enqueue("index_files", dedupe=True)
    service.sync_guard(s.store, s.config.home)
    return row


@router.patch("/folders/{fid}")
def update(fid: int, body: FolderPatch, s=Depends(require_session)):
    try:
        row = service.update_folder(s.store, fid, body.index_content, body.include_guard)
    except FolderError as exc:
        raise HTTPException(404, str(exc)) from None
    service.sync_guard(s.store, s.config.home)
    return row


@router.delete("/folders/{fid}")
def remove(fid: int, s=Depends(require_session)):
    try:
        service.remove_folder(s.store, fid)
    except FolderError as exc:
        raise HTTPException(404, str(exc)) from None
    service.sync_guard(s.store, s.config.home)
    return {"removed": fid}


@router.post("/reindex")
def reindex(s=Depends(require_session)):
    return {"job_id": s.jobs.enqueue("index_files", dedupe=True)}


@router.get("/search")
def search(q: str, s=Depends(require_session)):
    from app.files.index import search_files

    return {"results": search_files(s.store, s.retriever.embedder, q, k=20)}


@router.get("/stats")
def stats(s=Depends(require_session)):
    rows = s.store.q("SELECT status, COUNT(*) c FROM files GROUP BY status")
    return {"by_status": {r["status"]: r["c"] for r in rows}, "total": sum(r["c"] for r in rows)}


class OpenIn(BaseModel):
    reveal: bool = False


@router.post("/{fid}/open")
def open_file(fid: int, body: OpenIn, s=Depends(require_session)):
    """Open an indexed file (or its folder) with the desktop's default app."""
    import shutil
    import subprocess

    row = s.store.one("SELECT path FROM files WHERE id=?", (fid,))
    if not row:
        raise HTTPException(404, "Unknown file.")
    path = Path(row["path"])
    from app.guard.checks import risky_reason

    # A program or script would run instead of open (xdg-open, .desktop files): show its folder.
    risky = not body.reveal and path.is_file() and risky_reason(path) is not None
    target = path.parent if body.reveal or risky else path
    if not target.exists():
        raise HTTPException(404, "The file is no longer there.")
    opener = shutil.which("xdg-open") or shutil.which("open")
    if not opener:
        raise HTTPException(501, "No program to open files was found.")
    subprocess.Popen([opener, str(target)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # noqa: S603
    s.store.audit("files.open", f"file:{fid}")
    return {"opened": str(target), "revealed": target != path}


class DateIn(BaseModel):
    status: str = Field(pattern="^(confirmed|dismissed|suggested)$")


@router.get("/coming-up")
def coming_up(s=Depends(require_session)):
    from app.files.understand import coming_up as upcoming

    return upcoming(s.store)


@router.patch("/dates/{did}")
def set_date(did: int, body: DateIn, s=Depends(require_session)):
    if not s.store.one("SELECT id FROM doc_dates WHERE id=?", (did,)):
        raise HTTPException(404, "Unknown date.")
    s.store.x("UPDATE doc_dates SET status=? WHERE id=?", (body.status, did))
    s.store.audit(f"files.date.{body.status}", f"doc_date:{did}")
    return {"id": did, "status": body.status}


# ---- Phase 6 step 6: organizer (suggest, apply what I pick, undo last) ---------------
class OrganizeIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=2000)


@router.get("/organize")
def organize_suggestions(s=Depends(require_session)):
    from app.files import organize

    return {"suggestions": organize.suggestions(s.store), "last_run": organize.last_run(s.store)}


@router.post("/organize/apply")
def organize_apply(body: OrganizeIn, s=Depends(require_session)):
    from app.files import organize

    try:
        return organize.apply(s.store, body.ids)
    except organize.OrganizeError as e:
        raise HTTPException(409, str(e)) from e


@router.post("/organize/undo")
def organize_undo(s=Depends(require_session)):
    from app.files import organize

    try:
        return organize.undo_last(s.store)
    except organize.OrganizeError as e:
        raise HTTPException(409, str(e)) from e
