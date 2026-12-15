"""Encrypted backup (.mebackup) and restore.

Format: b"MEBK1" | 4-byte header length | JSON header (kdf params) | AES-256-GCM(tar.gz)
The archive holds the (already encrypted) database, the key-derivation params and
the encrypted vault. The outer layer is encrypted with a fresh key derived from
your passphrase, so the file is useless without it.
"""

from __future__ import annotations

import io
import json
import shutil
import struct
import tarfile
import time
from dataclasses import asdict
from pathlib import Path

from app.security.kdf import KdfParams, derive_master_key, subkey, wipe
from app.security.media_crypto import decrypt_bytes, encrypt_bytes

MAGIC = b"MEBK1"


def create_backup(config, passphrase: str, conn, kdf_overrides: dict | None = None) -> bytes:
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        tar.add(config.db_path, arcname="memory.db")
        tar.add(config.keyfile_path, arcname="keyfile.json")
        if config.vault_dir.exists():
            tar.add(config.vault_dir, arcname="vault")
    params = KdfParams.new(**(kdf_overrides or {}))
    master = derive_master_key(passphrase, params)
    key = subkey(master, "backup")
    wipe(master)
    try:
        header = json.dumps({"kdf": asdict(params), "created": int(time.time()), "format": 1}).encode()
        return MAGIC + struct.pack(">I", len(header)) + header + encrypt_bytes(key, buf.getvalue(), aad=header)
    finally:
        wipe(key)


def _safe_members(tar: tarfile.TarFile):
    for m in tar.getmembers():
        p = Path(m.name)
        if p.is_absolute() or ".." in p.parts or not (m.isfile() or m.isdir()):
            raise ValueError(f"unsafe path in backup: {m.name}")
        if p.parts[0] not in ("memory.db", "keyfile.json", "vault"):
            raise ValueError(f"unexpected file in backup: {m.name}")
        yield m


def restore_backup(config, passphrase: str, blob: bytes) -> Path | None:
    """Decrypts and restores. Existing data is moved aside (not deleted) so the
    import can be undone. Returns the folder holding the previous data."""
    if blob[:5] != MAGIC:
        raise ValueError("Not a Memory Engine backup file")
    (hlen,) = struct.unpack(">I", blob[5:9])
    header = blob[9 : 9 + hlen]
    meta = json.loads(header)
    master = derive_master_key(passphrase, KdfParams(**meta["kdf"]))
    key = subkey(master, "backup")
    wipe(master)
    try:
        data = decrypt_bytes(key, blob[9 + hlen :], aad=header)
    except Exception as exc:
        raise ValueError("Wrong passphrase or damaged backup") from exc
    finally:
        wipe(key)
    staging = config.home.parent / f".{config.home.name}-import-{int(time.time())}"
    staging.mkdir(parents=True, mode=0o700)
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
        tar.extractall(staging, members=list(_safe_members(tar)), filter="data")
    if not (staging / "memory.db").exists() or not (staging / "keyfile.json").exists():
        shutil.rmtree(staging, ignore_errors=True)
        raise ValueError("Backup is incomplete")
    previous = None
    if config.home.exists():
        previous = config.home.parent / f"{config.home.name}-before-import-{int(time.time())}"
        config.home.rename(previous)
    staging.rename(config.home)
    if previous and (previous / "exports").exists():
        shutil.move(str(previous / "exports"), str(config.home / "exports"))
    return previous
