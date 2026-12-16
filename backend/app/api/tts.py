"""Speech out with local Piper voices (Phase 3 spec section 3)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from app.api.deps import get_state, require_session
from app.speech.tts import PiperTTS, TTSUnavailable

router = APIRouter(prefix="/api/tts", tags=["tts"])


class SpeakIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    lang: str | None = Field(default=None, pattern="^[a-z]{2}$")


def _tts(state) -> PiperTTS:
    if getattr(state, "tts", None) is None:
        state.tts = PiperTTS(state.config.home)
    return state.tts


@router.get("/status")
def status(s=Depends(require_session), state=Depends(get_state)):
    return {"engine": s.store.get_settings().get("tts_engine", "piper"), "voices": _tts(state).status()}


@router.post("")
async def speak(body: SpeakIn, s=Depends(require_session), state=Depends(get_state)):
    lang = body.lang or s.store.get_settings().get("language", "en")
    try:
        wav = await run_in_threadpool(_tts(state).synthesize, body.text, lang)
    except TTSUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return Response(wav, media_type="audio/wav", headers={"Cache-Control": "no-store"})
