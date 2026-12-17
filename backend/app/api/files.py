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
        return service.add_folder(s.store, body.path)
    except FolderError as exc:
        raise HTTPException(400, str(exc)) from None


@router.patch("/folders/{fid}")
def update(fid: int, body: FolderPatch, s=Depends(require_session)):
    try:
        return service.update_folder(s.store, fid, body.index_content, body.include_guard)
    except FolderError as exc:
        raise HTTPException(404, str(exc)) from None


@router.delete("/folders/{fid}")
def remove(fid: int, s=Depends(require_session)):
    try:
        service.remove_folder(s.store, fid)
    except FolderError as exc:
        raise HTTPException(404, str(exc)) from None
    return {"removed": fid}
