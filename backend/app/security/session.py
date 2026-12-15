"""App state: locked/unlocked. While unlocked we hold the derived keys, the open
database and a session token; locking closes everything and wipes the keys."""

from __future__ import annotations

import hmac
import secrets
import threading
import time
from dataclasses import dataclass, field

from app.ai.client import AIClient
from app.ai.ollama_client import OllamaClient
from app.db.migrations import migrate
from app.db.store import Store
from app.memory.retrieval import Retriever
from app.memory.vectors import VectorIndex
from app.security import secrets_store
from app.security.kdf import KdfParams, derive_master_key, load_params, save_params, subkey, wipe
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
            params = KdfParams.new(**self.kdf_overrides)
            save_params(self.config.keyfile_path, params)
            return self._open(passphrase, params)

    def unlock(self, passphrase: str) -> Unlocked:
        with self.lock_obj:
            params = load_params(self.config.keyfile_path)
            if params is None or not self.config.db_path.exists():
                raise NotInitialized()
            if self.session:
                # Re-unlocking requires the right passphrase too.
                self.lock()
            # Slow down repeated guessing (Argon2 is already slow).
            if self.failed_attempts:
                time.sleep(min(30, 2 ** min(self.failed_attempts, 5) * 0.25))
            try:
                s = self._open(passphrase, params)
            except WrongKeyError:
                self.failed_attempts += 1
                raise
            self.failed_attempts = 0
            return s

    def verify_passphrase(self, passphrase: str) -> bool:
        params = load_params(self.config.keyfile_path)
        if not params or not self.session:
            return False
        master = derive_master_key(passphrase, params)
        try:
            return hmac.compare_digest(bytes(subkey(master, "db")), bytes(self.session.db_key))
        finally:
            wipe(master)

    def _open(self, passphrase: str, params: KdfParams) -> Unlocked:
        master = derive_master_key(passphrase, params)
        db_key, media_key = subkey(master, "db"), subkey(master, "media")
        wipe(master)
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
        jobs.bind(self.session)
        store.audit("app.unlock")
        jobs.start()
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
