import pytest

from app.security.kdf import KdfParams, derive_master_key, load_params, save_params, subkey, wipe
from app.security.media_crypto import Vault, decrypt_bytes, encrypt_bytes
from app.security.sqlcipher import WrongKeyError, open_encrypted

FAST = dict(time_cost=1, memory_cost_kib=8 * 1024, parallelism=1)


def test_kdf_deterministic_and_salted(tmp_path):
    p = KdfParams.new(**FAST)
    assert derive_master_key("pass phrase", p) == derive_master_key("pass phrase", p)
    assert derive_master_key("pass phrase", p) != derive_master_key("other", p)
    assert derive_master_key("pass phrase", p) != derive_master_key("pass phrase", KdfParams.new(**FAST))
    save_params(tmp_path / "k.json", p)
    assert load_params(tmp_path / "k.json") == p


def test_subkeys_differ_and_wipe():
    m = derive_master_key("x", KdfParams.new(**FAST))
    a, b = subkey(m, "db"), subkey(m, "media")
    assert a != b and len(a) == 32
    wipe(a)
    assert a == bytearray(32)


def test_aes_gcm_round_trip_and_tamper():
    key = bytes(range(32))
    blob = encrypt_bytes(key, b"voice note", aad=b"id")
    assert b"voice note" not in blob
    assert decrypt_bytes(key, blob, aad=b"id") == b"voice note"
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with pytest.raises(Exception):
        decrypt_bytes(key, tampered, aad=b"id")
    with pytest.raises(Exception):
        decrypt_bytes(bytes(32), blob, aad=b"id")


def test_vault_round_trip_random_names(tmp_path):
    v = Vault(tmp_path / "vault", bytes(range(32)))
    mid, sha, path = v.put(b"secret audio bytes")
    assert path.name == f"{mid}.bin" and b"secret" not in path.read_bytes()
    assert v.get(mid) == b"secret audio bytes"
    v.delete(mid)
    assert not path.exists()


def test_sqlcipher_round_trip_and_wrong_key(tmp_path):
    db = tmp_path / "m.db"
    key = bytes(range(32))
    conn = open_encrypted(db, key)
    conn.execute("CREATE TABLE t (x TEXT)")
    conn.execute("INSERT INTO t VALUES ('my diary entry')")
    conn.close()
    assert b"my diary entry" not in db.read_bytes()
    assert b"SQLite format 3" not in db.read_bytes()
    conn = open_encrypted(db, key)
    assert conn.execute("SELECT x FROM t").fetchone()[0] == "my diary entry"
    conn.close()
    with pytest.raises(WrongKeyError):
        open_encrypted(db, bytes(32))
