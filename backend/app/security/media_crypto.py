"""Encrypted media vault: each file is AES-256-GCM encrypted with a fresh nonce
and stored under a random ID, so no real names ever touch the disk."""

from __future__ import annotations

import hashlib
import os
import secrets
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC = b"MEV1"
NONCE_LEN = 12


def encrypt_bytes(key: bytes | bytearray, plaintext: bytes, aad: bytes = b"") -> bytes:
    nonce = os.urandom(NONCE_LEN)
    return MAGIC + nonce + AESGCM(bytes(key)).encrypt(nonce, plaintext, aad)


def decrypt_bytes(key: bytes | bytearray, blob: bytes, aad: bytes = b"") -> bytes:
    if blob[:4] != MAGIC:
        raise ValueError("Not a Memory Engine encrypted blob")
    nonce = blob[4 : 4 + NONCE_LEN]
    return AESGCM(bytes(key)).decrypt(nonce, blob[4 + NONCE_LEN :], aad)


class Vault:
    def __init__(self, root: Path, key: bytes | bytearray):
        self.root = root
        self._key = key
        root.mkdir(parents=True, exist_ok=True, mode=0o700)

    def _path(self, media_id: str) -> Path:
        if not media_id.isalnum():
            raise ValueError("invalid media id")
        return self.root / f"{media_id}.bin"

    def put(self, data: bytes) -> tuple[str, str, Path]:
        media_id = secrets.token_hex(16)
        path = self._path(media_id)
        path.write_bytes(encrypt_bytes(self._key, data, aad=media_id.encode()))
        path.chmod(0o600)
        return media_id, hashlib.sha256(data).hexdigest(), path

    def get(self, media_id: str) -> bytes:
        return decrypt_bytes(self._key, self._path(media_id).read_bytes(), aad=media_id.encode())

    def delete(self, media_id: str) -> None:
        from app.security.wipe import secure_delete

        secure_delete(self._path(media_id))
