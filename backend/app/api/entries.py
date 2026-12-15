from __future__ import annotations

import logging
from typing import Literal

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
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


@router.get("/entries")
def list_entries(day_from: str | None = None, day_to: str | None = None, s=Depends(require_session)):
    return s.store.list_entries(day_from, day_to)


@router.post("/entries")
def add_entry(body: EntryIn, s=Depends(require_session)):
    e = s.store.add_entry(body.kind, body.text.strip(), sensitivity=body.sensitivity)
    # Embedding and fact extraction run in the background worker; the save returns at once.
    s.jobs.enqueue("embed", {"entry_id": e["id"]})
    s.jobs.enqueue("extract", {"entry_id": e["id"]}, dedupe=True)
    return s.store.get_entry(e["id"])


@router.post("/entries/voice")
async def add_voice(audio: UploadFile = File(...), s=Depends(require_session)):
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
    s.jobs.enqueue("transcribe", {"entry_id": e["id"]}, dedupe=True)
    return s.store.get_entry(e["id"])


@router.patch("/entries/{eid}")
def patch_entry(eid: int, body: EntryPatch, s=Depends(require_session)):
    if not s.store.get_entry(eid):
        raise HTTPException(404)
    fields = body.model_dump(exclude_none=True)
    e = s.store.update_entry(eid, **fields)
    if "text" in fields:
        s.jobs.enqueue("embed", {"entry_id": eid})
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
