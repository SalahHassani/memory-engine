"""Local model files (Piper voices, VAD), downloaded at setup into
~/.memory-engine/models/ and checked against pinned hashes. Never committed.

Large files are pinned by SHA-256. Small JSON configs are not LFS files on Hugging Face,
so they are pinned by their git blob SHA-1 (sha1 of "blob <size>\\0" + bytes).

    python -m app.speech.models download     # what `make setup` runs
    python -m app.speech.models status
"""

from __future__ import annotations

import hashlib
import os
import sys
import urllib.request
from dataclasses import dataclass
from pathlib import Path

HF = "https://huggingface.co/rhasspy/piper-voices/resolve/v1.0.0"


@dataclass(frozen=True)
class ModelFile:
    name: str  # file name under models/<group>/
    group: str
    url: str
    sha256: str | None = None
    git_sha1: str | None = None
    size: int | None = None


FILES: tuple[ModelFile, ...] = (
    ModelFile(
        "en_US-lessac-medium.onnx",
        "piper",
        f"{HF}/en/en_US/lessac/medium/en_US-lessac-medium.onnx",
        sha256="5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f",
        size=63201294,
    ),
    ModelFile(
        "en_US-lessac-medium.onnx.json",
        "piper",
        f"{HF}/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json",
        git_sha1="c67cea2c9a7a6501d89f7b2cdff411bc49e54a28",
        size=4885,
    ),
    ModelFile(
        "de_DE-thorsten-medium.onnx",
        "piper",
        f"{HF}/de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx",
        sha256="7e64762d8e5118bb578f2eea6207e1a35a8e0c30595010b666f983fc87bb7819",
        size=63201294,
    ),
    ModelFile(
        "de_DE-thorsten-medium.onnx.json",
        "piper",
        f"{HF}/de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx.json",
        git_sha1="71e11587184e86ebf875c9e449cee0f8df691496",
        size=4819,
    ),
    ModelFile(
        "silero_vad.onnx",
        "vad",
        "https://raw.githubusercontent.com/snakers4/silero-vad/v5.1.2/src/silero_vad/data/silero_vad.onnx",
        sha256="2623a2953f6ff3d2c1e61740c6cdb7168133479b267dfef114a4a3cc5bdd788f",
        size=2327524,
    ),
)


def models_dir(home: Path | None = None) -> Path:
    home = home or Path(os.environ.get("MEMORY_ENGINE_HOME", Path.home() / ".memory-engine"))
    return home / "models"


def path_for(f: ModelFile, home: Path | None = None) -> Path:
    return models_dir(home) / f.group / f.name


def verify(f: ModelFile, data_path: Path) -> bool:
    if f.sha256:
        h = hashlib.sha256()
        with data_path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest() == f.sha256
    if f.git_sha1:
        data = data_path.read_bytes()
        return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest() == f.git_sha1  # noqa: S324 (git's id)
    return False


def ready(f: ModelFile, home: Path | None = None) -> bool:
    p = path_for(f, home)
    return p.exists() and (f.size is None or p.stat().st_size == f.size)


def download(f: ModelFile, home: Path | None = None) -> Path:
    dest = path_for(f, home)
    if dest.exists() and verify(f, dest):
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    with urllib.request.urlopen(f.url, timeout=60) as r, tmp.open("wb") as out:  # noqa: S310 (fixed https URLs)
        while chunk := r.read(1 << 20):
            out.write(chunk)
    if not verify(f, tmp):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"{f.name}: checksum mismatch, file discarded")
    os.replace(tmp, dest)
    return dest


def main(argv: list[str]) -> int:
    cmd = argv[1] if len(argv) > 1 else "status"
    failed = 0
    for f in FILES:
        if cmd == "download":
            try:
                download(f)
                print(f"ok   {f.group}/{f.name}")
            except Exception as exc:  # keep going: the app works without voices (text only)
                failed += 1
                print(f"FAIL {f.group}/{f.name}: {exc}", file=sys.stderr)
        else:
            print(f"{'ok ' if ready(f) else '-- '} {f.group}/{f.name}")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
