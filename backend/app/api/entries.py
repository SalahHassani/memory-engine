from __future__ import annotations

import logging
import re
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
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


SOURCES = {
    "journal": ("text", "checkin", "reflection", "link", "daily_question"),
    "voice": ("voice", "talk_walk"),
    "photo": ("photo",),
    "life_story": ("life_story",),
    "opinion": ("opinion",),
    "practice": ("practice",),
}


@router.get("/entries")
def list_entries(
    day_from: str | None = None,
    day_to: str | None = None,
    source: str | None = None,
    tag: str | None = None,
    mood: str | None = None,
    before_id: int | None = None,
    limit: int = 200,
    s=Depends(require_session),
):
    """The Journal timeline (Phase 4 spec 6): filters for source, tag (topic:work,
    person:sister, ...) and mood; `before_id` pages back in time."""
    from app.quality.tags import tags_for_many

    tg = tuple(tag.split(":", 1)) if tag and ":" in tag else None
    rows = s.store.list_entries(day_from, day_to, max(1, min(limit, 500)), kinds=SOURCES.get(source or "", ()),
                                tag=tg, mood=mood, before_id=before_id)  # fmt: skip
    tags = tags_for_many(s.store, [e["id"] for e in rows])
    return [{**e, "tags": tags.get(e["id"], [])} for e in rows]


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


MAX_WALK = 200 * 1024 * 1024  # ~30 minutes of compressed audio, with room to spare


@router.post("/entries/talk-walk")
async def add_talk_walk(audio: UploadFile = File(...), s=Depends(require_session)):
    """A long free-talk recording (up to 30 minutes). Transcribed locally, then split
    into one entry per topic."""
    mime = (audio.content_type or "").split(";")[0]
    if mime not in AUDIO_TYPES:
        raise HTTPException(415, f"Unsupported audio type {mime!r}")
    data = await audio.read(MAX_WALK + 1)
    if len(data) > MAX_WALK:
        raise HTTPException(413, "Recording too large (about 30 minutes is the limit)")
    if not data:
        raise HTTPException(400, "Empty recording")
    media_id, sha, path = s.vault.put(data)
    s.store.add_media(media_id, "voice", path.name, sha, mime)
    e = s.store.add_entry("talk_walk", "", media_id=media_id, status="pending_transcription")
    s.jobs.enqueue("transcribe", {"entry_id": e["id"]}, dedupe=True)
    return s.store.get_entry(e["id"])


MAX_PHOTO = 40 * 1024 * 1024


@router.post("/entries/photo")
async def add_photo(photo: UploadFile = File(...), caption: str = Form(""), s=Depends(require_session)):
    from app.capture.photo import PhotoError
    from app.capture.photo import add_photo as add

    if len(caption) > 5000:
        raise HTTPException(422, "Caption too long")
    data = await photo.read(MAX_PHOTO + 1)
    if len(data) > MAX_PHOTO:
        raise HTTPException(413, "Photo too large (max 40 MB)")
    if not data:
        raise HTTPException(400, "Empty photo")
    try:
        return add(s, data, caption)
    except PhotoError as exc:
        raise HTTPException(415, str(exc)) from exc


class AnswerIn(BaseModel):
    text: str = Field(min_length=1, max_length=20_000)


@router.post("/entries/{eid}/answer")
def answer_photo(eid: int, body: AnswerIn, s=Depends(require_session)):
    from app.capture.photo import PhotoError, answer

    try:
        return answer(s, eid, body.text)
    except PhotoError as exc:
        raise HTTPException(404 if "Not a photo" in str(exc) else 400, str(exc)) from exc


class LinkIn(BaseModel):
    url: str = Field(default="", max_length=2000)
    quote: str = Field(default="", max_length=20_000)
    thought: str = Field(min_length=1, max_length=20_000)


@router.post("/entries/link")
def add_link(body: LinkIn, s=Depends(require_session)):
    """A link or quote plus what I think about it. The link is never opened or fetched:
    only the text pasted here is saved."""
    url, quote, thought = body.url.strip(), body.quote.strip(), body.thought.strip()
    if not url and not quote:
        raise HTTPException(422, "Paste a link or a quote.")
    if url and not url.lower().startswith(("http://", "https://")):
        raise HTTPException(422, "A link starts with http:// or https://")
    if not thought:
        raise HTTPException(422, "Write what you think about it.")
    context = "\n".join(p for p in (f'"{quote}"' if quote else "", url) if p)
    meta = {k: v for k, v in (("url", url), ("quote", quote)) if v}
    e = s.store.add_entry("link", thought, meta=meta, context=context)
    s.jobs.enqueue("embed", {"entry_id": e["id"]})
    s.jobs.enqueue("extract", {"entry_id": e["id"]}, dedupe=True)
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
        return extract_entry(s.store, s.router or s.ai, s.retriever, s.config, e)
    except AIError as exc:
        raise HTTPException(402 if "cap" in str(exc) else 503, str(exc)) from exc


@router.get("/search")
def search(q: str, kinds: str = "entry,fact,episode", s=Depends(require_session), state=Depends(get_state)):
    ks = tuple(k for k in kinds.split(",") if k in ("entry", "fact", "episode"))
    hits = s.retriever.search(q, kinds=ks or ("entry",), k=20, include_secret=True)
    return {"semantic": getattr(state.embedder, "semantic", False), "results": [m.as_dict() for m in hits]}


@router.get("/search/all")
def search_all(q: str, s=Depends(require_session), state=Depends(get_state)):
    """Global search (Ctrl+K, Phase 4 spec 6): entries, memories, goals, decisions and
    examples, by meaning (vectors) and by word."""
    from app.memory.global_search import search_everything

    return search_everything(s, q) | {"semantic": getattr(state.embedder, "semantic", False)}


@router.get("/entries-calendar")
def entries_calendar(month: str, s=Depends(require_session)):
    """Entries per day of one month (YYYY-MM) for the Journal calendar view."""
    if not re.fullmatch(r"\d{4}-\d{2}", month):
        raise HTTPException(422, "Use the form YYYY-MM.")
    rows = s.store.q(
        "SELECT date(created_at,'localtime') AS d, COUNT(*) c FROM entries WHERE import_id IS NULL "
        "AND strftime('%Y-%m', created_at, 'localtime') = ? GROUP BY d",
        (month,),
    )
    return {"month": month, "days": {r["d"]: r["c"] for r in rows}}


@router.get("/entries-on-this-day")
def on_this_day(s=Depends(require_session)):
    """What I wrote on this day in earlier years (one year ago first)."""
    rows = s.store.q(
        "SELECT * FROM entries WHERE import_id IS NULL AND strftime('%m-%d', created_at, 'localtime') = "
        "strftime('%m-%d', 'now', 'localtime') AND date(created_at,'localtime') < date('now','localtime') "
        "AND length(trim(text)) > 0 ORDER BY created_at DESC LIMIT 5"
    )
    return {"entries": [s.store._entry(r) for r in rows]}
