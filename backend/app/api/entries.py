from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.ai.client import AIError
from app.api.deps import get_state, require_session
from app.memory.facts import extract_entry

router = APIRouter(prefix="/api", tags=["entries"])
log = logging.getLogger(__name__)
MAX_AUDIO = 50 * 1024 * 1024
AUDIO_TYPES = {
    "audio/webm",
    "audio/ogg",
    "audio/wav",
    "audio/x-wav",
    "audio/mpeg",
    "audio/mp4",
    "audio/aac",
    "video/webm",
}


class EntryIn(BaseModel):
    text: str = Field(min_length=1, max_length=50_000)
    kind: Literal["text", "checkin", "reflection"] = "text"
    sensitivity: Literal["normal", "private", "secret"] = "normal"


class EntryPatch(BaseModel):
    text: str | None = Field(default=None, max_length=50_000)
    sensitivity: Literal["normal", "private", "secret"] | None = None


def _learn_in_background(s, entry_id: int) -> None:
    """Extract facts right after saving, if possible. Failures leave the entry
    for 'Process today'."""
    try:
        e = s.store.get_entry(entry_id)
        if e and e["status"] == "new" and s.store.get_settings().get("extract_on_save", True):
            extract_entry(s.store, s.ai, s.retriever, s.config, e)
    except AIError as exc:
        log.info("extraction deferred for entry %s: %s", entry_id, exc)
    except Exception:  # session may have locked meanwhile
        log.exception("background extraction failed")


def _transcribe_in_background(s, entry_id: int) -> None:
    from app.daily.consolidate import transcribe_pending

    try:
        res = transcribe_pending(s.store, s.vault, s.transcriber, s.retriever)
        if res["transcribed"]:
            _learn_in_background(s, entry_id)
        elif res["failed"]:
            s.store.update_entry(entry_id, actor="system", status="failed")
    except Exception:
        log.exception("background transcription failed")


@router.get("/entries")
def list_entries(day_from: str | None = None, day_to: str | None = None, s=Depends(require_session)):
    return s.store.list_entries(day_from, day_to)


@router.post("/entries")
def add_entry(body: EntryIn, bg: BackgroundTasks, s=Depends(require_session)):
    e = s.store.add_entry(body.kind, body.text.strip(), sensitivity=body.sensitivity)
    s.retriever.index_entry(e)
    bg.add_task(_learn_in_background, s, e["id"])
    return e


@router.post("/entries/voice")
async def add_voice(bg: BackgroundTasks, audio: UploadFile = File(...), s=Depends(require_session)):
    mime = (audio.content_type or "").split(";")[0]
    if mime not in AUDIO_TYPES:
        raise HTTPException(415, f"Unsupported audio type {mime!r}")
    data = await audio.read(MAX_AUDIO + 1)
    if len(data) > MAX_AUDIO:
        raise HTTPException(413, "Recording too large")
    if not data:
        raise HTTPException(400, "Empty recording")
    media_id, sha, path = s.vault.put(data)
    s.store.add_media(media_id, "voice", path.name, sha, mime)
    e = s.store.add_entry("voice", "", media_id=media_id, status="pending_transcription")
    bg.add_task(_transcribe_in_background, s, e["id"])
    return e


@router.patch("/entries/{eid}")
def patch_entry(eid: int, body: EntryPatch, s=Depends(require_session)):
    if not s.store.get_entry(eid):
        raise HTTPException(404)
    fields = body.model_dump(exclude_none=True)
    e = s.store.update_entry(eid, **fields)
    if "text" in fields:
        s.retriever.index_entry(e)
    return e


@router.delete("/entries/{eid}")
def delete_entry(eid: int, s=Depends(require_session)):
    e = s.store.get_entry(eid)
    if not e:
        raise HTTPException(404)
    s.store.delete_entry(eid)
    if e["media_id"]:
        s.vault.delete(e["media_id"])
        s.store.delete_media(e["media_id"])
    s.retriever.index.prune_orphans()
    return {"deleted": eid}


@router.post("/entries/{eid}/learn")
def learn_now(eid: int, s=Depends(require_session)):
    e = s.store.get_entry(eid)
    if not e:
        raise HTTPException(404)
    try:
        return extract_entry(s.store, s.ai, s.retriever, s.config, e)
    except AIError as exc:
        raise HTTPException(402 if "cap" in str(exc) else 503, str(exc)) from exc


@router.get("/search")
def search(q: str, kinds: str = "entry,fact,episode", s=Depends(require_session), state=Depends(get_state)):
    ks = tuple(k for k in kinds.split(",") if k in ("entry", "fact", "episode"))
    hits = s.retriever.search(q, kinds=ks or ("entry",), k=20, include_secret=True)
    return {"semantic": getattr(state.embedder, "semantic", False), "results": [m.as_dict() for m in hits]}
