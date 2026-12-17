"""App state: locked/unlocked. While unlocked we hold the derived keys, the open
database and a session token; locking closes everything and wipes the keys."""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Any

from app.ai.client import AIClient
from app.ai.ollama_client import OllamaClient
from app.ai.routing import Router
from app.db.migrations import migrate
from app.db.store import Store
from app.memory.retrieval import Retriever
from app.memory.vectors import VectorIndex
from app.security import keyslots, secrets_store
from app.security.kdf import wipe
from app.security.media_crypto import Vault
from app.security.sqlcipher import WrongKeyError, open_encrypted
from app.workers.jobs import register_all
from app.workers.queue import JobQueue


class NotInitialized(Exception):
    pass


class AlreadyInitialized(Exception):
    pass


@dataclass
class Unlocked:
    config: object
    store: Store
    vault: Vault
    retriever: Retriever
    ai: AIClient
    transcriber: object
    db_key: bytearray
    media_key: bytearray
    jobs: JobQueue
    local_ai: OllamaClient
    token: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    csrf: str = field(default_factory=lambda: secrets.token_urlsafe(32))
    last_active: float = field(default_factory=time.monotonic)
    # Parsed uploads waiting for "Import" (memory only: gone when the app locks).
    imports: dict = field(default_factory=dict)
    # Which model does which job (Phase 5): same contract as AIClient.complete.
    router: Any = None


class AppState:
    def __init__(
        self,
        config,
        embedder_factory,
        transcriber_factory,
        ai_transport=None,
        kdf_overrides=None,
        job_mode="thread",
        ollama_transport=None,
    ):
        self.config = config
        self._embedder_factory = embedder_factory
        self._embedder = None
        self._transcriber_factory = transcriber_factory
        self._transcriber = None
        self.ai_transport = ai_transport
        self.kdf_overrides = kdf_overrides or {}
        self.session: Unlocked | None = None
        self.lock_obj = threading.RLock()
        self.failed_attempts = 0
        self.ollama_transport = ollama_transport  # tests inject a mock transport
        self.job_mode = job_mode  # "thread" in the app; tests use "inline" or "manual"

    # ---- shared, key-independent resources ---------------------------------
    @property
    def embedder(self):
        if self._embedder is None:
            self._embedder = self._embedder_factory()
        return self._embedder

    @property
    def transcriber(self):
        if self._transcriber is None:
            self._transcriber = self._transcriber_factory()
        return self._transcriber

    # ---- status -----------------------------------------------------------
    @property
    def initialized(self) -> bool:
        return self.config.keyfile_path.exists() and self.config.db_path.exists()

    def api_key(self) -> str | None:
        return secrets_store.get_api_key(self.config.keyring_service)

    # ---- lifecycle --------------------------------------------------------
    def setup(self, passphrase: str) -> Unlocked:
        with self.lock_obj:
            if self.initialized:
                raise AlreadyInitialized()
            self.config.home.mkdir(parents=True, exist_ok=True, mode=0o700)
            db_key, media_key = keyslots.new_keys()
            slot = keyslots.wrap(db_key, media_key, passphrase, "passphrase", self.kdf_overrides)
            keyslots.save(self.config.keyfile_path, {"passphrase": slot})
            return self._open(db_key, media_key)

    def _keys_for(self, passphrase: str) -> tuple[bytearray, bytearray, bool]:
        """(db_key, media_key, legacy). Raises WrongKeyError for a wrong passphrase."""
        kf = keyslots.load(self.config.keyfile_path)
        if kf is None or not self.config.db_path.exists():
            raise NotInitialized()
        if kf["version"] == 1:
            db_key, media_key = keyslots.legacy_keys(passphrase, kf["params"])
            return db_key, media_key, True
        keys = keyslots.unwrap(kf["slots"]["passphrase"], passphrase, "passphrase")
        if keys is None:
            raise WrongKeyError("wrong passphrase")
        return keys[0], keys[1], False

    def unlock(self, passphrase: str) -> Unlocked:
        with self.lock_obj:
            if keyslots.load(self.config.keyfile_path) is None or not self.config.db_path.exists():
                raise NotInitialized()
            # Slow down repeated guessing (Argon2 is already slow).
            if self.failed_attempts:
                time.sleep(min(30, 2 ** min(self.failed_attempts, 5) * 0.25))
            # Check the passphrase BEFORE touching a running session: a wrong guess
            # from any local program must not lock the app (review fix 0.2).
            try:
                db_key, media_key, legacy = self._keys_for(passphrase)
                if legacy and self.session and not hmac.compare_digest(bytes(db_key), bytes(self.session.db_key)):
                    wipe(db_key)
                    wipe(media_key)
                    raise WrongKeyError("wrong passphrase")
            except WrongKeyError:
                self.failed_attempts += 1
                raise
            if self.session:
                self.lock()  # correct passphrase: replace the session
            try:
                s = self._open(db_key, media_key)
            except WrongKeyError:
                self.failed_attempts += 1
                raise
            self.failed_attempts = 0
            if legacy:  # Phase 1 key file: wrap the same keys so the passphrase can change later
                slot = keyslots.wrap(db_key, media_key, passphrase, "passphrase", self.kdf_overrides)
                keyslots.save(self.config.keyfile_path, {"passphrase": slot})
                s.store.audit("keyfile.upgrade")
            return s

    def verify_passphrase(self, passphrase: str) -> bool:
        if not self.session or not passphrase:
            return False
        try:
            db_key, media_key, _ = self._keys_for(passphrase)
        except (WrongKeyError, NotInitialized):
            return False
        try:
            return hmac.compare_digest(bytes(db_key), bytes(self.session.db_key))
        finally:
            wipe(db_key)
            wipe(media_key)

    # ---- passphrase and recovery code (spec section 8, items 1 and 2) -------
    def _slots(self) -> dict:
        kf = keyslots.load(self.config.keyfile_path)
        return dict(kf["slots"]) if kf and kf["version"] == keyslots.VERSION else {}

    def has_recovery(self) -> bool:
        return "recovery" in self._slots()

    def change_passphrase(self, old: str, new: str) -> None:
        """Re-wraps the keys; the database and vault are not touched, so no data can be lost."""
        with self.lock_obj:
            s = self.session
            if not s or not self.verify_passphrase(old):
                raise WrongKeyError("wrong passphrase")
            slots = self._slots()
            slots["passphrase"] = keyslots.wrap(s.db_key, s.media_key, new, "passphrase", self.kdf_overrides)
            keyslots.save(self.config.keyfile_path, slots)
            s.store.audit("passphrase.change")

    def create_recovery_code(self, passphrase: str) -> str:
        """A new recovery code; any older code stops working."""
        with self.lock_obj:
            s = self.session
            if not s or not self.verify_passphrase(passphrase):
                raise WrongKeyError("wrong passphrase")
            code = keyslots.generate_recovery_code()
            slots = self._slots()
            slots["recovery"] = keyslots.wrap(
                s.db_key, s.media_key, keyslots.normalize_code(code), "recovery", self.kdf_overrides
            )
            keyslots.save(self.config.keyfile_path, slots)
            s.store.audit("recovery.create")
            return code

    def remove_recovery_code(self, passphrase: str) -> None:
        with self.lock_obj:
            s = self.session
            if not s or not self.verify_passphrase(passphrase):
                raise WrongKeyError("wrong passphrase")
            slots = self._slots()
            slots.pop("recovery", None)
            keyslots.save(self.config.keyfile_path, slots)
            s.store.audit("recovery.remove")

    def recover(self, code: str, new_passphrase: str) -> Unlocked:
        """Forgot the passphrase: the recovery code unlocks and sets a new passphrase."""
        with self.lock_obj:
            slots = self._slots()
            if "recovery" not in slots or not self.config.db_path.exists():
                raise NotInitialized()
            if self.failed_attempts:
                time.sleep(min(30, 2 ** min(self.failed_attempts, 5) * 0.25))
            keys = keyslots.unwrap(slots["recovery"], keyslots.normalize_code(code), "recovery")
            if keys is None:
                # Checked before touching a running session (review fix 0.2).
                self.failed_attempts += 1
                raise WrongKeyError("wrong recovery code")
            if self.session:
                self.lock()
            s = self._open(*keys)
            self.failed_attempts = 0
            slots["passphrase"] = keyslots.wrap(s.db_key, s.media_key, new_passphrase, "passphrase", self.kdf_overrides)
            keyslots.save(self.config.keyfile_path, slots)
            s.store.audit("recovery.used")
            return s

    def _open(self, db_key: bytearray, media_key: bytearray) -> Unlocked:
        try:
            conn = open_encrypted(self.config.db_path, db_key)
        except WrongKeyError:
            wipe(db_key)
            wipe(media_key)
            raise
        migrate(conn)
        store = Store(conn)
        index = VectorIndex(store, self.config.embedding_dim)
        retriever = Retriever(store, index, self.embedder)
        ai = AIClient(store, self.config, self.api_key, transport=self.ai_transport)
        vault = Vault(self.config.vault_dir, media_key)
        jobs = JobQueue(store, self.job_mode)
        register_all(jobs)
        local_ai = OllamaClient(store, self.config.ollama_url, transport=self.ollama_transport)
        self.session = Unlocked(
            self.config, store, vault, retriever, ai, self.transcriber, db_key, media_key, jobs, local_ai
        )
        self.session.router = Router(store, self.config, ai, local_ai)
        jobs.bind(self.session)
        store.audit("app.unlock")
        # Quick captures (Phase 4): keep inbox.pub right, then open what arrived while locked.
        from app.capture import inbox as capture_inbox

        capture_inbox.write_public_key(self.config.home, media_key)
        jobs.start()
        if capture_inbox.has_work(self.session):
            jobs.enqueue("inbox", dedupe=True)
        st = self.session.store
        if not st.get_settings().get("onboarding_done") and st.one("SELECT 1 AS x FROM entries LIMIT 1"):
            st.set_settings({"onboarding_done": True})  # data from before Phase 4: no first-run tour
        if self.session.store.one("SELECT 1 AS x FROM entries WHERE tagged_at IS NULL LIMIT 1"):
            jobs.enqueue("tag_entries", dedupe=True)
        return self.session

    def lock(self) -> None:
        with self.lock_obj:
            s, self.session = self.session, None
            if not s:
                return
            try:
                s.jobs.stop()
                s.store.audit("app.lock")
                s.store.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                s.store.conn.close()
            finally:
                wipe(s.db_key)
                wipe(s.media_key)

    def check_token(self, token: str | None) -> Unlocked | None:
        s = self.session
        if s and token and hmac.compare_digest(token, s.token):
            return s
        return None

    def unload_idle_models(self) -> list[str]:
        """Give RAM back: drop local models unused for `model_idle_minutes` (Phase 5)."""
        from app.resources import unload_idle

        s = self.session
        minutes = 5.0
        if s:
            try:
                minutes = float(s.store.get_settings().get("model_idle_minutes", 5) or 0)
            except Exception:
                pass
        models = [self._embedder, self._transcriber, getattr(self, "tts", None), getattr(self, "vad", None)]
        return unload_idle([m for m in models if m is not None], minutes)

    def autolock_if_idle(self) -> bool:
        s = self.session
        if not s:
            return False
        try:
            minutes = float(s.store.get_settings().get("autolock_minutes", 15))
        except Exception:
            minutes = 15
        if minutes > 0 and time.monotonic() - s.last_active > minutes * 60:
            self.lock()
            return True
        return False
