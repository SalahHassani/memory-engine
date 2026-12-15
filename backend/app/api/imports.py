from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, HTTPException, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from app.api.deps import require_session
from app.dataset.importers import MAX_UPLOAD_BYTES, SOURCES, ImportFormatError
from app.dataset.importers import run as imports

router = APIRouter(prefix="/api/import", tags=["import"])


class StartIn(BaseModel):
    owner: str
    keep_original: bool = False


@router.post("/preview")
async def preview(source: str = Form(...), files: list[UploadFile] = File(...), s=Depends(require_session)):
    if source not in SOURCES:
        raise HTTPException(422, "unknown source")
    blobs, total = [], 0
    for f in files[:5000]:
        data = await f.read(MAX_UPLOAD_BYTES + 1 - total)
        total += len(data)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(413, f"Too large: at most {MAX_UPLOAD_BYTES // (1024 * 1024)} MB per import")
        blobs.append((f.filename or "upload", data))
    try:
        isolated = bool(s.config.import_sandbox)
        return await run_in_threadpool(imports.make_preview, s, source, blobs, isolated)
    except ImportFormatError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/preview/{token}")
def preview_for_owner(token: str, owner: str, s=Depends(require_session)):
    try:
        return {"token": token, **imports.owner_preview(s, token, owner)}
    except LookupError as exc:
        raise HTTPException(404, "This preview expired. Please choose the file again.") from exc
    except ImportFormatError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/preview/{token}/start")
def start(token: str, body: StartIn, s=Depends(require_session)):
    try:
        return imports.start(s, token, body.owner, body.keep_original)
    except LookupError as exc:
        raise HTTPException(404, "This preview expired. Please choose the file again.") from exc
    except ImportFormatError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.delete("/preview/{token}")
def discard(token: str, s=Depends(require_session)):
    item = s.imports.get(token)
    if item and not item.get("import_id"):
        s.imports.pop(token, None)
    return {"ok": True}


@router.get("/jobs")
def list_jobs(s=Depends(require_session)):
    return imports.list_imports(s.store)


@router.get("/jobs/{import_id}")
def get_job(import_id: int, s=Depends(require_session)):
    r = imports.get(s.store, import_id)
    if not r:
        raise HTTPException(404)
    return r


@router.post("/jobs/{import_id}/cancel")
def cancel(import_id: int, s=Depends(require_session)):
    r = imports.get(s.store, import_id)
    if not r:
        raise HTTPException(404)
    if r["job_id"]:
        s.jobs.cancel(r["job_id"])
    return imports.get(s.store, import_id)


@router.get("/jobs/{import_id}/original")
def original(import_id: int, s=Depends(require_session)):
    r = imports.get(s.store, import_id)
    if not r or not r["original_media_id"]:
        raise HTTPException(404)
    return Response(
        s.vault.get(r["original_media_id"]),
        media_type="application/octet-stream",
        headers={"Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="import-{import_id}.bin"'},
    )
