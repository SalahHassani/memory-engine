"""Phase 3 step 8: live captions + Silero VAD end-of-speech. Whisper and VAD are mocked; local only."""

import socket
from pathlib import Path

import pytest

from app.speech.vad import SileroVAD, speech_ended


class FakeVAD:
    def __init__(self, probs):
        self._probs = probs

    def available(self):
        return True

    def probs(self, samples):
        assert samples == b"webm-bytes"  # in-memory audio, decoded locally
        return self._probs


def test_speech_ended_needs_speech_then_silence():
    quiet, talk = [0.1] * 30, [0.9] * 20
    assert speech_ended(talk + quiet)
    assert not speech_ended(quiet)  # nothing said yet
    assert not speech_ended(talk + [0.1] * 5)  # only a short pause
    assert not speech_ended(talk)


@pytest.mark.parametrize(("probs", "ended"), [([0.9] * 20 + [0.1] * 30, True), ([0.9] * 20, False)])
def test_partial_returns_live_text_and_end_of_speech_without_network(unlocked, monkeypatch, probs, ended):
    client, state, _ = unlocked
    state.vad = FakeVAD(probs)

    def no_network(*a, **k):
        raise AssertionError("speech must stay on this computer")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    r = client.post("/api/stt/partial", files={"audio": ("live.webm", b"webm-bytes", "audio/webm")})
    assert r.status_code == 200, r.text
    assert r.json() == {"text": "Today I went jogging", "speech": True, "ended": ended, "vad": True}


def test_status_and_limits(unlocked, tmp_path):
    client, state, _ = unlocked
    state.vad = SileroVAD(tmp_path)  # model not downloaded
    assert client.get("/api/stt/status").json() == {"transcription": True, "vad": False}
    r = client.post("/api/stt/partial", files={"audio": ("live.webm", b"abc", "audio/webm")})
    assert r.json()["vad"] is False and r.json()["ended"] is False
    assert client.post("/api/stt/partial", files={"audio": ("e.webm", b"", "audio/webm")}).status_code == 400


REAL = Path("/tmp/sv/silero_vad.onnx")


@pytest.mark.skipif(not REAL.exists(), reason="real Silero model not downloaded (CI)")
def test_real_silero_on_silence(tmp_path):
    import numpy as np

    (tmp_path / "models" / "vad").mkdir(parents=True)
    (tmp_path / "models" / "vad" / "silero_vad.onnx").write_bytes(REAL.read_bytes())
    probs = SileroVAD(tmp_path).probs(np.zeros(16000, np.float32))
    assert len(probs) == 31 and max(probs) < 0.5
