from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.ai.chat import chat_turn, record_feedback
from app.ai.client import AIError, NoApiKey, SpendingCapReached
from app.ai.prompts import CHAT_MODES
from app.api.deps import require_session

router = APIRouter(prefix="/api", tags=["chat"])


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=20_000)
    conversation_id: int | None = None
    mode: str = Field(default="companion", pattern=f"^({'|'.join(CHAT_MODES)})$")
    future_years: int | None = Field(default=None, ge=1, le=30)


@router.post("/chat")
def chat(body: ChatIn, s=Depends(require_session)):
    try:
        return chat_turn(
            s.store,
            s.retriever,
            s.ai,
            s.config,
            body.message.strip(),
            body.conversation_id,
            body.mode,
            s.local_ai,
            body.future_years,
        )
    except NoApiKey as exc:
        raise HTTPException(428, str(exc)) from exc
    except SpendingCapReached as exc:
        raise HTTPException(402, str(exc)) from exc
    except AIError as exc:
        raise HTTPException(503, str(exc)) from exc


class FeedbackIn(BaseModel):
    verdict: str = Field(pattern="^(me|not_me)$")
    fixed: str | None = Field(default=None, max_length=20_000)


@router.post("/messages/{mid}/feedback")
def feedback(mid: int, body: FeedbackIn, s=Depends(require_session)):
    """Me Now: "Yes, that's me" / "Not like me" (+ the user's own fixed version)."""
    try:
        return record_feedback(s.store, mid, body.verdict, body.fixed)
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc


@router.get("/conversations/{cid}")
def conversation(cid: int, s=Depends(require_session)):
    return s.store.conversation_messages(cid, limit=200)


@router.get("/conversations")
def conversations(s=Depends(require_session)):
    return s.store.q("SELECT * FROM conversations ORDER BY id DESC LIMIT 50")


@router.post("/chat/voice")
async def chat_voice(
    audio: UploadFile = File(...),
    conversation_id: int | None = None,
    mode: str = "companion",
    future_years: int | None = None,
    s=Depends(require_session),
):
    """Push-to-talk: transcribe locally, then chat. The audio is not stored."""
    from app.speech.transcribe import TranscriptionUnavailable

    data = await audio.read(20 * 1024 * 1024 + 1)
    if not data or len(data) > 20 * 1024 * 1024:
        raise HTTPException(400, "Recording empty or too long")
    lang = s.store.get_settings().get("language")
    try:
        # Whisper is CPU-heavy: run it off the event loop so other requests keep flowing.
        text, _dur, _lang = await run_in_threadpool(s.transcriber.transcribe, data, None)
    except TranscriptionUnavailable as exc:
        raise HTTPException(501, str(exc)) from exc
    if not text.strip():
        raise HTTPException(
            422, "I couldn't hear anything. Try again?" if lang != "de" else "Ich habe nichts verstanden."
        )
    if mode not in CHAT_MODES or (future_years is not None and not 1 <= future_years <= 30):
        raise HTTPException(422, "unknown mode or years")
    res = await run_in_threadpool(
        chat, ChatIn(message=text, conversation_id=conversation_id, mode=mode, future_years=future_years), s
    )
    return {"transcript": text, **res}
