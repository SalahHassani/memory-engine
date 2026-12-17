"""Local text embeddings. The real model (multilingual-e5-small, CPU) needs the
`ml` extra; without it a simple hashing embedder keeps search working (lexical
rather than semantic) and the UI shows a notice."""

from __future__ import annotations

import hashlib
import logging
import os
import re
import threading

import numpy as np

from app.resources import IdleModel

log = logging.getLogger(__name__)


class HashEmbedder:
    """Deterministic bag-of-words/char-trigram hashing. Used in tests and as a fallback."""

    def __init__(self, dim: int = 384):
        self.dim = dim
        self.name = f"hash-{dim}"
        self.semantic = False

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(self.dim, dtype=np.float32)
        words = re.findall(r"\w+", text.lower())
        feats = words + [w[i : i + 3] for w in words for i in range(max(1, len(w) - 2))]
        for f in feats:
            h = int.from_bytes(hashlib.blake2b(f.encode(), digest_size=8).digest(), "little")
            v[h % self.dim] += 1.0 if (h >> 63) & 1 else -1.0
        n = np.linalg.norm(v)
        return v / n if n else v

    def embed(self, texts: list[str], kind: str = "passage") -> np.ndarray:
        return np.stack([self._vec(t) for t in texts]) if texts else np.zeros((0, self.dim), np.float32)


class E5Embedder(IdleModel):
    def __init__(self, model_name: str, dim: int = 384):
        self.model_name = model_name
        self.name = model_name
        self.dim = dim
        self.semantic = True
        self._model = None
        self._lock = threading.Lock()

    def loaded(self) -> bool:
        return self._model is not None

    def _drop(self) -> None:
        self._model = None

    def _load(self):
        self._touch()
        with self._lock:
            if self._model is None:
                from sentence_transformers import SentenceTransformer

                self._model = SentenceTransformer(self.model_name, device="cpu")
        return self._model

    def embed(self, texts: list[str], kind: str = "passage") -> np.ndarray:
        if not texts:
            return np.zeros((0, self.dim), np.float32)
        prefix = "query: " if kind == "query" else "passage: "
        vecs = self._load().encode([prefix + t for t in texts], normalize_embeddings=True)
        return np.asarray(vecs, dtype=np.float32)


def make_embedder(model_name: str, dim: int):
    if os.environ.get("MEMORY_ENGINE_EMBEDDER") == "hash":  # browser tests: no model download
        return HashEmbedder(dim)
    try:
        import sentence_transformers  # noqa: F401
    except ImportError:
        log.warning("sentence-transformers not installed; using lexical hash embeddings")
        return HashEmbedder(dim)
    return E5Embedder(model_name, dim)
