"""Static configuration. User-changeable settings live encrypted in the database
(see app/db/settings.py); this file only holds defaults and paths."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

LOCALHOST = "127.0.0.1"


class UnsafeBindError(RuntimeError):
    """Raised when something tries to bind the server to a non-loopback address."""


def assert_localhost(host: str) -> str:
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise UnsafeBindError(f"Refusing to bind to {host!r}: Memory Engine only listens on 127.0.0.1.")
    return host


@dataclass(frozen=True)
class Config:
    home: Path
    host: str = LOCALHOST
    port: int = 8765
    chat_model: str = "claude-sonnet-5-5"
    extraction_model: str = "claude-haiku-5-5"
    embedding_model: str = "intfloat/multilingual-e5-small"
    embedding_dim: int = 384
    whisper_model: str = "small"
    # USD per million tokens (input, output). Used for the local spending cap.
    prices_usd_per_mtok: dict = field(
        default_factory=lambda: {
            "claude-sonnet-5-5": (2.00, 10.00),
            "claude-haiku-5-5": (0.10, 0.50),
        }
    )
    usd_to_eur: float = 0.92
    keyring_service: str = "memory-engine"
    context_token_budget: int = 2000
    # Entries at least this similar (cosine, local embeddings) to an active goal are
    # suggested as linked to it. e5 scores unrelated text around 0.75-0.8.
    goal_link_similarity: float = 0.86
    # Local model server (Phase 2). Must be on this computer.
    ollama_url: str = "http://127.0.0.1:11434"
    import_sandbox: bool = True  # parse uploads in a separate, resource-limited process

    @property
    def db_path(self) -> Path:
        return self.home / "memory.db"

    @property
    def keyfile_path(self) -> Path:
        return self.home / "keyfile.json"

    @property
    def vault_dir(self) -> Path:
        return self.home / "vault"

    @property
    def export_dir(self) -> Path:
        return self.home / "exports"


def load_config() -> Config:
    home = Path(os.environ.get("MEMORY_ENGINE_HOME", Path.home() / ".memory-engine"))
    host = assert_localhost(os.environ.get("MEMORY_ENGINE_HOST", LOCALHOST))
    port = int(os.environ.get("MEMORY_ENGINE_PORT", "8765"))
    ollama_url = os.environ.get("MEMORY_ENGINE_OLLAMA_URL", "http://127.0.0.1:11434")
    return Config(home=home, host=host, port=port, ollama_url=ollama_url)
