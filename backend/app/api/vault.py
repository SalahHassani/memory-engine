from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Response, UploadFile

from app.api.deps import require_session

router = APIRouter(prefix="/api/vault", tags=["vault"])
MAX_UPLOAD = 500 * 1024 * 1024
KINDS = {"video": "video", "image": "image", "audio": "voice"}


@router.get("")
def list_media(s=Depends(require_session)):
    return s.store.list_media()


@router.post("")
async def upload(file: UploadFile = File(...), s=Depends(require_session)):
    mime = (file.content_type or "").split(";")[0]
    kind = KINDS.get(mime.split("/")[0])
    if not kind:
        raise HTTPException(415, "Only video, image or audio files")
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "File too large for Phase 1 (max 500 MB)")
    media_id, sha, path = s.vault.put(data)
    s.store.add_media(media_id, kind, path.name, sha, mime)
    return s.store.get_media(media_id)


@router.get("/{media_id}")
def get_media(media_id: str, s=Depends(require_session)):
    m = s.store.get_media(media_id)
    if not m:
        raise HTTPException(404)
    return Response(s.vault.get(media_id), media_type=m["mime"] or "application/octet-stream",
                    headers={"Cache-Control": "no-store"})


@router.delete("/{media_id}")
def delete_media(media_id: str, s=Depends(require_session)):
    if not s.store.get_media(media_id):
        raise HTTPException(404)
    s.vault.delete(media_id)
    s.store.delete_media(media_id)
    return {"deleted": media_id}
