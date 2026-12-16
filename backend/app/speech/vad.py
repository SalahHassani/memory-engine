"""Voice activity detection with Silero VAD (local ONNX model, CPU). Decides when the
user has stopped talking in hands-free mode. Audio stays in memory on this computer."""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from app.resources import IdleModel
from app.speech.models import models_dir

FRAME = 512  # samples at 16 kHz = 32 ms
START = 0.5  # probability that counts as speech
QUIET = 0.35  # below this counts as silence
END_SILENCE_MS = 800


class VADUnavailable(RuntimeError):
    pass


def speech_ended(probs: list[float], silence_ms: int = END_SILENCE_MS) -> bool:
    """True once there was speech and the last `silence_ms` were quiet."""
    n = max(1, silence_ms // 32)
    if len(probs) < n or not any(p >= START for p in probs[:-n] or probs):
        return False
    return all(p < QUIET for p in probs[-n:])


class SileroVAD(IdleModel):
    def __init__(self, home: Path | None = None):
        self.path = models_dir(home) / "vad" / "silero_vad.onnx"
        self._session: Any = None
        self._lock = threading.Lock()

    def loaded(self) -> bool:
        return self._session is not None

    def _drop(self) -> None:
        self._session = None

    def available(self) -> bool:
        try:
            import onnxruntime  # noqa: F401
        except ImportError:
            return False
        return self.path.exists()

    def probs(self, samples) -> list[float]:
        """Speech probability per 32 ms frame of 16 kHz float32 mono samples."""
        if not self.available():
            raise VADUnavailable("Silero VAD isn't installed. Run `make models`.")
        import numpy as np
        import onnxruntime as ort

        self._touch()
        with self._lock:
            if self._session is None:
                self._session = ort.InferenceSession(str(self.path), providers=["CPUExecutionProvider"])
            sess = self._session
            state = np.zeros((2, 1, 128), np.float32)
            sr = np.array(16000, np.int64)
            out = []
            x = np.asarray(samples, np.float32)
            for i in range(0, len(x) - FRAME + 1, FRAME):
                prob, state = sess.run(None, {"input": x[None, i : i + FRAME], "state": state, "sr": sr})
                out.append(float(prob[0][0]))
            return out
