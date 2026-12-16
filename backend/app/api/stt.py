"""Live captions and end-of-speech detection (Phase 3 spec section 3). Local only:
faster-whisper for text, Silero VAD for "has the user stopped talking". Nothing is stored."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.api.deps import get_state, require_session
from app.speech.transcribe import TranscriptionUnavailable
from app.speech.vad import SileroVAD, speech_ended

router = APIRouter(prefix="/api/stt", tags=["stt"])
MAX_BYTES = 5 * 1024 * 1024  # ~ a few minutes of opus; live captions are for short turns


def _vad(state) -> SileroVAD:
    if getattr(state, "vad", None) is None:
        state.vad = SileroVAD(state.config.home)
    return state.vad


@router.get("/status")
def status(s=Depends(require_session), state=Depends(get_state)):
    t = s.transcriber
    return {"transcription": bool(t.available()), "vad": _vad(state).available()}


@router.post("/partial")
async def partial(audio: UploadFile = File(...), s=Depends(require_session), state=Depends(get_state)):
    """The recording so far (sent about once a second) -> rough text + whether speech ended."""
    data = await audio.read(MAX_BYTES + 1)
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(400, "Recording empty or too long")
    lang = s.store.get_settings().get("language")
    vad = _vad(state)

    def work():
        text = s.transcriber.partial(data, lang)
        speech = ended = False
        if vad.available():
            probs = vad.probs(s.transcriber.decode(data))
            speech = any(p >= 0.5 for p in probs)
            ended = speech_ended(probs)
        return {"text": text, "speech": speech, "ended": ended, "vad": vad.available()}

    try:
        return await run_in_threadpool(work)
    except TranscriptionUnavailable as exc:
        raise HTTPException(501, str(exc)) from exc
