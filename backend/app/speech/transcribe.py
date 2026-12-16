"""Local speech-to-text with faster-whisper (CPU, int8). Audio is decrypted into
memory only and handed to the decoder as a stream, so no plaintext copy is
written to disk."""

from __future__ import annotations

import io
import logging
import threading

from app.resources import IdleModel

log = logging.getLogger(__name__)


class TranscriptionUnavailable(RuntimeError):
    pass


class WhisperTranscriber(IdleModel):
    def __init__(self, model_size: str = "small"):
        self.model_size = model_size
        self._model = None
        self._lock = threading.Lock()

    @staticmethod
    def available() -> bool:
        try:
            import faster_whisper  # noqa: F401

            return True
        except ImportError:
            return False

    def loaded(self) -> bool:
        return self._model is not None

    def _drop(self) -> None:
        self._model = None

    def _load(self):
        self._touch()
        with self._lock:
            if self._model is None:
                try:
                    from faster_whisper import WhisperModel
                except ImportError as exc:
                    raise TranscriptionUnavailable(
                        "Local transcription isn't installed. Run `make setup` (installs the ml extra)."
                    ) from exc
                self._model = WhisperModel(self.model_size, device="cpu", compute_type="int8")
        return self._model

    def decode(self, audio: bytes):
        """16 kHz mono float32 samples (for voice activity detection), in memory only."""
        self._load()
        from faster_whisper import decode_audio

        return decode_audio(io.BytesIO(audio), sampling_rate=16000)

    def partial(self, audio: bytes, language: str | None = None) -> str:
        """Fast, rougher pass for live captions while the user is still talking."""
        model = self._load()
        segments, _ = model.transcribe(io.BytesIO(audio), language=language, beam_size=1, vad_filter=False)
        return " ".join(s.text.strip() for s in segments).strip()

    def transcribe(self, audio: bytes, language: str | None = None) -> tuple[str, float, str]:
        """Returns (text, duration_seconds, detected_language)."""
        model = self._load()
        segments, info = model.transcribe(io.BytesIO(audio), language=language, vad_filter=True, beam_size=5)
        text = " ".join(s.text.strip() for s in segments).strip()
        return text, float(info.duration or 0.0), info.language
