"""Encrypted training bundles (.metrain), Phase 4 spec section 5.

A bundle holds everything one training run needs: train.jsonl, eval.jsonl, manifest.json,
train_config.yaml (and, for rented GPUs, the training code), each with a SHA-256 checksum.
It is encrypted on my computer with a fresh random 256-bit key (AES-256-GCM). The key is
never stored next to the bundle: locally it goes to the training process over a pipe; on a
rented GPU it is sent over SSH into RAM (/dev/shm) only.

Format: b"METRAIN1" | 4-byte header length | JSON header | AES-GCM(nonce 12 B, tar, aad=header)

Self-contained (needs only `cryptography`), so the backend and the training env share it.
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import secrets
import struct
import tarfile
import time

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"METRAIN1"
FORMAT = 1
KEY_BYTES = 32


class BundleError(Exception):
    pass


def new_key() -> bytes:
    return secrets.token_bytes(KEY_BYTES)


def _tar(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for name in sorted(files):
            data = files[name]
            info = tarfile.TarInfo(name)
            info.size, info.mode, info.mtime = len(data), 0o600, 0
            tar.addfile(info, io.BytesIO(data))
    return buf.getvalue()


def make(files: dict[str, bytes], key: bytes, meta: dict | None = None) -> bytes:
    if len(key) != KEY_BYTES:
        raise BundleError("Bundle key must be 32 bytes")
    for name in files:
        if name.startswith("/") or ".." in name.split("/") or "checksums.json" == name:
            raise BundleError(f"Bad file name in bundle: {name!r}")
    checksums = {n: hashlib.sha256(d).hexdigest() for n, d in files.items()}
    payload = _tar({**files, "checksums.json": json.dumps(checksums, sort_keys=True).encode()})
    header = json.dumps(
        {"format": FORMAT, "created": int(time.time()), "files": sorted(files), "meta": meta or {}},
        sort_keys=True,
    ).encode()
    nonce = os.urandom(12)
    return MAGIC + struct.pack(">I", len(header)) + header + nonce + AESGCM(key).encrypt(nonce, payload, header)


def header(blob: bytes) -> dict:
    """The plain header (file names, meta): no content, readable without the key."""
    if blob[: len(MAGIC)] != MAGIC:
        raise BundleError("Not a Memory Engine training bundle")
    (hlen,) = struct.unpack(">I", blob[len(MAGIC) : len(MAGIC) + 4])
    return json.loads(blob[len(MAGIC) + 4 : len(MAGIC) + 4 + hlen])


def open_(blob: bytes, key: bytes) -> dict[str, bytes]:
    """Decrypt and verify every checksum. Wrong key or any change -> BundleError."""
    header(blob)
    (hlen,) = struct.unpack(">I", blob[len(MAGIC) : len(MAGIC) + 4])
    start = len(MAGIC) + 4
    hdr = blob[start : start + hlen]
    nonce, ct = blob[start + hlen : start + hlen + 12], blob[start + hlen + 12 :]
    try:
        payload = AESGCM(key).decrypt(nonce, ct, hdr)
    except (InvalidTag, ValueError) as exc:
        raise BundleError("Wrong key or damaged bundle") from exc
    files: dict[str, bytes] = {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r") as tar:
        for m in tar.getmembers():
            if not m.isfile() or m.name.startswith("/") or ".." in m.name.split("/"):
                raise BundleError(f"Unsafe entry in bundle: {m.name!r}")
            f = tar.extractfile(m)
            files[m.name] = f.read() if f else b""
    sums = json.loads(files.pop("checksums.json", b"{}"))
    if set(sums) != set(files):
        raise BundleError("Bundle file list does not match its checksums")
    for name, data in files.items():
        if hashlib.sha256(data).hexdigest() != sums[name]:
            raise BundleError(f"Checksum mismatch: {name}")
    return files


def write_private(path, data: bytes) -> None:
    """Write a file only I can read (0600) in a private dir (0700)."""
    from pathlib import Path

    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
