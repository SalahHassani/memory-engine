"""Open the SQLCipher-encrypted database with a raw 256-bit key."""

from __future__ import annotations

from pathlib import Path

import sqlcipher3


class WrongKeyError(Exception):
    pass


def open_encrypted(path: Path, key: bytes | bytearray, load_vec: bool = True):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    conn = sqlcipher3.connect(str(path), check_same_thread=False, isolation_level=None)
    conn.row_factory = sqlcipher3.Row
    conn.execute(f"PRAGMA key = \"x'{bytes(key).hex()}'\"")
    try:
        conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlcipher3.DatabaseError as exc:
        conn.close()
        raise WrongKeyError("Could not decrypt the database (wrong passphrase?)") from exc
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA secure_delete = ON")
    if load_vec:
        try:
            import sqlite_vec

            conn.enable_load_extension(True)
            sqlite_vec.load(conn)
            conn.enable_load_extension(False)
        except Exception:  # pragma: no cover - falls back to numpy search
            pass
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return conn


def has_vec(conn) -> bool:
    try:
        conn.execute("SELECT vec_version()").fetchone()
        return True
    except Exception:
        return False
