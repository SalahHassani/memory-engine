"""Phase 3 step 7: local Piper TTS (mocked) and model download checks. No network."""

import hashlib
import io
import socket
import sys
import types
import wave

import pytest

from app.speech import models
from app.speech.tts import PiperTTS


class FakeVoice:
    loaded: list = []

    @classmethod
    def load(cls, path):
        cls.loaded.append(str(path))
        return cls()

    def synthesize_wav(self, text, wf):
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(22050)
        wf.writeframes(b"\0\0" * 100)


@pytest.fixture
def fake_piper(monkeypatch, tmp_path):
    monkeypatch.setitem(sys.modules, "piper", types.SimpleNamespace(PiperVoice=FakeVoice))
    d = tmp_path / "models" / "piper"
    d.mkdir(parents=True)
    for v in ("en_US-lessac-medium", "de_DE-thorsten-medium"):
        (d / f"{v}.onnx").write_bytes(b"x")
        (d / f"{v}.onnx.json").write_text("{}")

    def no_network(*a, **k):
        raise AssertionError("TTS must not touch the network")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    return tmp_path


def test_piper_synthesizes_locally_without_network(fake_piper):
    tts = PiperTTS(fake_piper)
    assert tts.status()["de"] == {"voice": "de_DE-thorsten-medium", "available": True}
    wav = tts.synthesize("Hallo Alex", "de")
    with wave.open(io.BytesIO(wav)) as w:
        assert w.getframerate() == 22050
    assert FakeVoice.loaded[-1].endswith("de_DE-thorsten-medium.onnx")
    assert str(fake_piper) in FakeVoice.loaded[-1]  # from the local models folder


def test_tts_api_returns_wav_from_self(unlocked, fake_piper):
    client, state, _ = unlocked
    state.tts = PiperTTS(fake_piper)
    r = client.post("/api/tts", json={"text": "Hi Alex", "lang": "en"})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert client.get("/api/tts/status").json()["voices"]["en"]["available"] is True


def test_tts_unavailable_is_503(unlocked, tmp_path):
    client, state, _ = unlocked
    state.tts = PiperTTS(tmp_path)  # no voices downloaded
    assert client.post("/api/tts", json={"text": "Hi"}).status_code == 503


def test_model_checksums_and_discard_on_mismatch(tmp_path, monkeypatch):
    data = b"voice-bytes"
    big = models.ModelFile("v.onnx", "piper", "https://example.invalid/v", sha256=hashlib.sha256(data).hexdigest())
    small = models.ModelFile(
        "v.json", "piper", "https://example.invalid/j", git_sha1=hashlib.sha1(b"blob 2\0{}").hexdigest()
    )
    (tmp_path / "a").write_bytes(data)
    (tmp_path / "b").write_bytes(b"{}")
    assert models.verify(big, tmp_path / "a") and models.verify(small, tmp_path / "b")
    assert not models.verify(big, tmp_path / "b")

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(models.urllib.request, "urlopen", lambda url, timeout: Resp(b"tampered"))
    with pytest.raises(RuntimeError, match="checksum"):
        models.download(big, tmp_path)
    assert not models.path_for(big, tmp_path).exists()
    monkeypatch.setattr(models.urllib.request, "urlopen", lambda url, timeout: Resp(data))
    assert models.download(big, tmp_path).read_bytes() == data


def test_registry_is_pinned_and_https():
    for f in models.FILES:
        assert f.url.startswith("https://") and (f.sha256 or f.git_sha1)
        assert "/v1.0.0/" in f.url or "/v5.1.2/" in f.url  # a fixed revision, not "main"
