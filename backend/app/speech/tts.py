"""Local text-to-speech with Piper (CPU). The text never leaves the computer; the WAV
is returned to the browser from our own origin (CSP: media from 'self'/blob: only)."""

from __future__ import annotations

import io
import threading
import wave
from pathlib import Path

from app.resources import IdleModel
from app.speech.models import models_dir

VOICES = {"en": "en_US-lessac-medium", "de": "de_DE-thorsten-medium"}
MAX_CHARS = 2000


class TTSUnavailable(RuntimeError):
    pass


class PiperTTS(IdleModel):
    def __init__(self, home: Path | None = None):
        self.dir = models_dir(home) / "piper"
        self._voices: dict = {}
        self._lock = threading.Lock()

    @staticmethod
    def installed() -> bool:
        try:
            import piper  # noqa: F401

            return True
        except ImportError:
            return False

    def voice_for(self, lang: str) -> str:
        return VOICES.get(lang, VOICES["en"])

    def available(self, lang: str) -> bool:
        v = self.voice_for(lang)
        return self.installed() and (self.dir / f"{v}.onnx").exists() and (self.dir / f"{v}.onnx.json").exists()

    def status(self) -> dict:
        return {lang: {"voice": v, "available": self.available(lang)} for lang, v in VOICES.items()}

    def loaded(self) -> bool:
        return bool(self._voices)

    def _drop(self) -> None:
        self._voices = {}

    def _load(self, name: str):
        self._touch()
        with self._lock:
            if name not in self._voices:
                from piper import PiperVoice

                self._voices[name] = PiperVoice.load(self.dir / f"{name}.onnx")
            return self._voices[name]

    def synthesize(self, text: str, lang: str) -> bytes:
        if not self.available(lang):
            raise TTSUnavailable("Piper voice not installed. Run `make setup` (downloads the voices).")
        voice = self._load(self.voice_for(lang))
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            voice.synthesize_wav(text[:MAX_CHARS], wf)
        return buf.getvalue()
