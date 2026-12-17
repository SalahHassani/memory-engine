"""`me`: capture from the terminal (Phase 4 spec 2.1). Same inbox as the hotkey window.

    me note "text"          save a thought
    me voice [file]         record until Enter (or send an audio file)
    me photo <file> [text]  save a photo with an optional caption

Talks only to the local app at 127.0.0.1. If the app isn't running, the capture is sealed
straight into the inbox folder, so nothing is lost and no passphrase is needed. Nothing is
ever read back.
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import uuid
from pathlib import Path

RECORDERS = (
    ("pw-record", ["pw-record", "--rate", "16000", "--channels", "1"]),
    ("parecord", ["parecord", "--rate=16000", "--channels=1", "--file-format=wav"]),
    ("arecord", ["arecord", "-q", "-f", "S16_LE", "-r", "16000", "-c", "1", "-t", "wav"]),
)
AUDIO_EXT = {".wav": "audio/wav", ".ogg": "audio/ogg", ".webm": "audio/webm", ".mp3": "audio/mpeg", ".m4a": "audio/mp4"}


def _url() -> str:
    port = os.environ.get("MEMORY_ENGINE_PORT", "8765")
    return f"http://127.0.0.1:{port}/api/capture"


def _post(body: bytes, ctype: str, timeout: float = 30) -> dict:
    req = urllib.request.Request(
        _url(), data=body, method="POST", headers={"Content-Type": ctype, "Origin": "http://127.0.0.1"}
    )
    # Never through a proxy: the app is on this computer.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(req, timeout=timeout) as r:
        return json.loads(r.read())


def _multipart(fields: dict[str, str], filename: str, data: bytes, mime: str) -> tuple[bytes, str]:
    b = uuid.uuid4().hex
    parts = []
    for k, v in fields.items():
        parts.append(f'--{b}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(
        f'--{b}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {mime}\r\n\r\n".encode()
        + data
        + b"\r\n"
    )
    parts.append(f"--{b}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={b}"


def send(kind: str, text: str = "", data: bytes = b"", mime: str | None = None, filename: str = "capture") -> str:
    """Send to the running app; fall back to sealing into the inbox folder directly."""
    try:
        if kind == "note":
            res = _post(json.dumps({"text": text, "source": "cli"}).encode(), "application/json")
        else:
            body, ctype = _multipart({"kind": kind, "source": "cli", "text": text}, filename, data, mime or "")
            res = _post(body, ctype)
        return "Saved." + (" It's processed after you unlock the app." if res.get("locked") else "")
    except urllib.error.HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("detail", "")
        except Exception:  # noqa: BLE001
            detail = ""
        raise SystemExit(f"Not saved: {detail or exc.reason}") from exc
    except (urllib.error.URLError, ConnectionError, TimeoutError):
        pass  # app not running: write to the inbox folder ourselves
    from app.capture import inbox
    from app.config import load_config

    try:
        inbox.write(load_config().home, inbox.Capture(kind, "cli", text=text, data=data, mime=mime))
    except inbox.InboxError as exc:
        raise SystemExit(f"Not saved: {exc}") from exc
    return "Saved to the inbox (the app isn't running). It's processed after you unlock."


def record_until_enter() -> bytes:
    cmd = next((c for name, c in RECORDERS if shutil.which(name)), None)
    if cmd is None:
        raise SystemExit("No recorder found. Install pipewire (pw-record), pulseaudio-utils or alsa-utils.")
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "voice.wav"
        proc = subprocess.Popen([*cmd, str(out)], stderr=subprocess.DEVNULL)  # noqa: S603
        try:
            input("Recording… press Enter to stop. ")
        finally:
            proc.send_signal(signal.SIGINT)
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
        data = out.read_bytes() if out.exists() else b""
    if len(data) <= 44:  # just a WAV header
        raise SystemExit("Nothing was recorded.")
    return data


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="me", description="Quick capture into Memory Engine.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    n = sub.add_parser("note", help="save a thought")
    n.add_argument("text", nargs="+")
    v = sub.add_parser("voice", help="record until Enter, or send an audio file")
    v.add_argument("file", nargs="?", type=Path)
    p = sub.add_parser("photo", help="save a photo with an optional caption")
    p.add_argument("file", type=Path)
    p.add_argument("caption", nargs="*")
    a = ap.parse_args(argv)

    if a.cmd == "note":
        msg = send("note", " ".join(a.text))
    elif a.cmd == "voice":
        if a.file:
            mime = AUDIO_EXT.get(a.file.suffix.lower())
            if not mime:
                raise SystemExit(f"Unsupported audio file: {a.file.suffix}")
            msg = send("voice", data=a.file.read_bytes(), mime=mime, filename=a.file.name)
        else:
            msg = send("voice", data=record_until_enter(), mime="audio/wav", filename="voice.wav")
    else:
        mime = mimetypes.guess_type(a.file.name)[0] or ""
        if not mime.startswith("image/"):
            raise SystemExit(f"Not an image: {a.file.name}")
        msg = send("photo", " ".join(a.caption), data=a.file.read_bytes(), mime=mime, filename="photo")
    print(msg)
    return 0


if __name__ == "__main__":
    sys.exit(main())
