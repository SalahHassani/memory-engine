"""Quick capture (Phase 4 spec 2.1, 2.4, 8).

`POST /api/capture` works WITHOUT a session (the app may be locked): it only seals the
capture into the inbox and answers with an id. It can't read anything back, is limited in
size and rate, and, like every route, only accepts local Host/Origin headers. Reading
(status, marking as seen) needs the unlocked session.
"""

from __future__ import annotations

import threading
import time
from collections import deque

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from app.api.deps import get_state, require_session
from app.capture import inbox

router = APIRouter(prefix="/api/capture", tags=["capture"])

RATE_LIMITS = ((60, 30), (3600, 300))  # (window seconds, max captures)
PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp", "image/heic", "image/heif"}
VOICE_TYPES = {"audio/webm", "audio/ogg", "audio/wav", "audio/x-wav", "audio/mpeg", "audio/mp4", "audio/m4a"}


class RateLimiter:
    def __init__(self, limits=RATE_LIMITS, clock=time.monotonic):
        self.limits = limits
        self.clock = clock
        self.hits: deque[float] = deque()
        self.lock = threading.Lock()

    def allow(self) -> bool:
        with self.lock:
            now = self.clock()
            longest = max(w for w, _ in self.limits)
            while self.hits and now - self.hits[0] > longest:
                self.hits.popleft()
            for window, most in self.limits:
                if sum(1 for t in self.hits if now - t <= window) >= most:
                    return False
            self.hits.append(now)
            return True


def _limiter(request: Request) -> RateLimiter:
    app = request.app
    if not hasattr(app.state, "capture_limiter"):
        app.state.capture_limiter = RateLimiter()
    return app.state.capture_limiter


class NoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=inbox.MAX_TEXT)
    source: str = "app"


@router.post("")
async def capture(request: Request, state=Depends(get_state)):
    if not state.initialized:
        raise HTTPException(409, "Set up the app first.")
    # Size check before reading the body into memory.
    length = int(request.headers.get("content-length") or 0)
    if length > inbox.MAX_FILE + 64 * 1024:
        raise HTTPException(413, "Capture too large")
    if not _limiter(request).allow():
        raise HTTPException(429, "Too many captures in a short time. Wait a minute and try again.")
    ctype = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
    if ctype == "application/json":
        try:
            note = NoteIn.model_validate(await request.json())
        except Exception as exc:  # noqa: BLE001
            raise HTTPException(422, "Send {text, source}") from exc
        c = inbox.Capture("note", note.source, text=note.text)
    elif ctype == "multipart/form-data":
        form = await request.form(max_files=1, max_fields=4)
        f = form.get("file")
        kind, source = str(form.get("kind") or ""), str(form.get("source") or "app")
        caption = str(form.get("text") or "")
        if f is None or isinstance(f, str):
            raise HTTPException(422, "Missing file")
        mime = (f.content_type or "").split(";")[0].lower()
        allowed = VOICE_TYPES if kind == "voice" else PHOTO_TYPES if kind == "photo" else set()
        if mime not in allowed:
            raise HTTPException(415, f"Unsupported file type {mime!r} for {kind!r}")
        data = await f.read(inbox.MAX_FILE + 1)
        c = inbox.Capture(kind, source, text=caption, data=data, mime=mime)
    else:
        raise HTTPException(415, "Send JSON (note) or multipart (voice, photo)")
    try:
        item_id = inbox.write(state.config.home, c)
    except inbox.InboxError as exc:
        raise HTTPException(exc.status, str(exc)) from exc
    s = state.session
    if s:
        s.jobs.enqueue("inbox", dedupe=True)
    # Nothing about the content comes back: the caller can only learn that it was stored.
    return {"ok": True, "id": item_id, "locked": s is None}


@router.get("/status")
def capture_status(s=Depends(require_session)):
    return inbox.status(s)


@router.get("/phone")
def phone_status(s=Depends(require_session)):
    from app.capture import phone

    return phone.status(s.config.home)


@router.post("/seen")
def capture_seen(s=Depends(require_session)):
    s.store.x("UPDATE inbox SET seen=1 WHERE status='processed' AND seen=0")
    return inbox.status(s)
