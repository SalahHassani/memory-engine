"""Which model does which job (Phase 5 step 0).

One table decides it, editable in Settings:
    claude  always the Anthropic API (paid, best quality)
    local   always the local Ollama model (free, private, needs Ollama)
    auto    local when the Ollama model is ready, otherwise Claude

`Router.complete` has the same contract as AIClient.complete, so callers just pass the
router instead of the client. In `auto` a local failure falls back to Claude once."""

from __future__ import annotations

import time
from typing import Any

from app.ai.client import AIError, AIResult

CHOICES = ("claude", "local", "auto")
# task -> default choice. Chat needs the best reasoning; the rest is routine work.
DEFAULT_ROUTING: dict[str, str] = {
    "chat": "claude",
    "extract_facts": "auto",
    "documents": "local",
    "weekly_summary": "local",
}
TASK_ALIASES = {"extract_facts": "extract_facts", "file_understanding": "documents", "file_answer": "documents"}
STATUS_TTL = 60.0  # seconds between Ollama availability checks


def routing_table(settings: dict) -> dict[str, str]:
    table = dict(DEFAULT_ROUTING)
    for k, v in (settings.get("model_routing") or {}).items():
        if k in table and v in CHOICES:
            table[k] = v
    return table


class Router:
    def __init__(self, store, config, ai, local_ai):
        self.store, self.config, self.ai, self.local_ai = store, config, ai, local_ai
        self._ready: tuple[float, str, bool] | None = None

    def local_model(self) -> str:
        return self.store.get_settings().get("ollama_model") or "qwen2.5:7b-instruct"

    def local_ready(self) -> bool:
        model, now = self.local_model(), time.monotonic()
        if self._ready and self._ready[1] == model and now - self._ready[0] < STATUS_TTL:
            return self._ready[2]
        ok = bool(self.local_ai is not None and self.local_ai.available(model))
        self._ready = (now, model, ok)
        return ok

    def choice(self, task: str) -> str:
        return routing_table(self.store.get_settings()).get(TASK_ALIASES.get(task, task), "claude")

    def backend_for(self, task: str) -> str:
        c = self.choice(task)
        if c == "auto":
            return "local" if self.local_ready() else "claude"
        return c

    def complete(self, *, task: str, model: str | None = None, **kwargs: Any) -> AIResult:
        """`model` is the Claude model the caller would use; the local model comes from settings."""
        choice = self.choice(task)
        if self.backend_for(task) == "local":
            try:
                return self.local_ai.complete(task=task, model=self.local_model(), **kwargs)
            except AIError:
                if choice != "auto":
                    raise
                self._ready = None
        return self.ai.complete(task=task, model=model or self.config.extraction_model, **kwargs)
