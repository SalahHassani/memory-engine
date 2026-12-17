"""Local model client (Ollama). Talks only to an Ollama server on this computer, so
nothing leaves the machine and there is no terms issue for training data.

Has the same `complete()` shape as the Anthropic `AIClient`, and writes to the same
"what was sent" log (cost 0, model shown as `ollama:<name>`), so every generation
request is visible in Settings, local or not.
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlparse

import httpx

from app.ai.client import AIError, AIResult, _restore_obj, parse_json_text
from app.security.redaction import Redactor

DEFAULT_URL = "http://127.0.0.1:11434"
RECOMMENDED_MODELS = ("qwen2.5:7b-instruct", "llama3.1:8b-instruct")
INSTALL_GUIDE = (
    "Install Ollama (https://ollama.com/download): curl -fsSL https://ollama.com/install.sh | sh "
    "then: ollama pull qwen2.5:7b-instruct"
)


class OllamaUnavailable(AIError):
    pass


def assert_local_url(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError(f"Ollama must run on this computer (got {host!r}); nothing may leave the machine.")
    return url.rstrip("/")


def _keep_alive(settings: dict) -> str | int:
    """Ollama unloads its model after the same idle time as our own models (0 = keep loaded)."""
    minutes = int(settings.get("model_idle_minutes", 5) or 0)
    return f"{minutes}m" if minutes > 0 else -1


class OllamaClient:
    def __init__(self, store, base_url: str = DEFAULT_URL, transport: httpx.BaseTransport | None = None):
        self.store = store
        self.base_url = assert_local_url(base_url)
        self._transport = transport  # tests inject httpx.MockTransport

    def _http(self, timeout: float) -> httpx.Client:
        return httpx.Client(base_url=self.base_url, timeout=timeout, transport=self._transport, trust_env=False)

    # ---- status ----------------------------------------------------------------
    def status(self, wanted_model: str | None = None) -> dict:
        """Is Ollama running, which models are pulled, is the chosen one there?"""
        out: dict[str, Any] = {
            "running": False,
            "version": None,
            "models": [],
            "model_ready": False,
            "url": self.base_url,
            "install_guide": INSTALL_GUIDE,
            "recommended": list(RECOMMENDED_MODELS),
        }
        try:
            with self._http(2.0) as h:
                out["version"] = h.get("/api/version").json().get("version")
                out["models"] = sorted(m.get("name", "") for m in h.get("/api/tags").json().get("models", []))
                out["running"] = True
        except (httpx.HTTPError, ValueError):
            return out
        if wanted_model:
            names = set(out["models"])
            out["model_ready"] = wanted_model in names or f"{wanted_model}:latest" in names
        return out

    def available(self, model: str) -> bool:
        return bool(self.status(model)["model_ready"])

    # ---- completion --------------------------------------------------------------
    def complete(
        self,
        *,
        task: str,
        model: str,
        system: str,
        messages: list[dict],
        schema: dict | None = None,
        system_prefix: str = "",
        max_tokens: int = 2000,
        temperature: float = 0.7,
        restore: bool = True,
        timeout: float = 600.0,
        images: list[bytes] | None = None,
        **_ignored: Any,
    ) -> AIResult:
        """Same contract as AIClient.complete. The redaction filter still runs, so the
        model never sees masked values; with restore=False they stay masked in the output
        (the example generator uses that, so secrets can't end up in training data)."""
        settings = self.store.get_settings()
        redactor = Redactor(allowed=frozenset(settings.get("redaction_allowed", [])))
        red_system = redactor.redact(f"{system_prefix}\n\n{system}" if system_prefix else system)
        red_messages: list[dict[str, Any]] = [
            {"role": m["role"], "content": redactor.redact(m["content"])} for m in messages
        ]
        logged_messages = [dict(m) for m in red_messages]
        if images:  # vision: pictures go only to this local Ollama, never anywhere else
            import base64

            red_messages[-1]["images"] = [base64.b64encode(b).decode() for b in images]
            logged_messages[-1]["images"] = [f"[photo, {len(b):,} bytes, sent to local Ollama only]" for b in images]
        body: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "system", "content": red_system}, *red_messages],
            "stream": False,
            "keep_alive": _keep_alive(settings),
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        if schema:
            body["format"] = schema
        from app.db.store import now_iso

        log_id = self.store.log_ai_request(
            timestamp=now_iso(),
            task=task,
            model=f"ollama:{model}",
            redacted_payload=json.dumps({"system": red_system, "messages": logged_messages}, ensure_ascii=False),
            status="sending",
            redaction_counts=json.dumps(redactor.counts),
        )
        try:
            with self._http(timeout) as h:
                r = h.post("/api/chat", json=body)
                r.raise_for_status()
                resp = r.json()
        except httpx.ConnectError as exc:
            self.store.update_ai_request(log_id, status="error", response_text="Ollama is not running")
            raise OllamaUnavailable("The local model (Ollama) isn't running. " + INSTALL_GUIDE) from exc
        except (httpx.HTTPError, ValueError) as exc:
            msg = f"Local model error: {exc.__class__.__name__}"
            if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code == 404:
                msg = f"The local model '{model}' isn't pulled yet. Run: ollama pull {model}"
            self.store.update_ai_request(log_id, status="error", response_text=msg)
            raise AIError(msg) from exc

        raw = (resp.get("message") or {}).get("content", "") or ""
        in_tok, out_tok = int(resp.get("prompt_eval_count") or 0), int(resp.get("eval_count") or 0)
        self.store.update_ai_request(
            log_id, status="ok", response_text=raw, input_tokens=in_tok, output_tokens=out_tok, cost_eur=0.0
        )
        data = None
        if schema:
            try:
                data = parse_json_text(raw)
            except (json.JSONDecodeError, ValueError):
                data = None
        if restore:
            return AIResult(
                text=redactor.restore(raw),
                data=_restore_obj(data, redactor),
                log_id=log_id,
                cost_eur=0.0,
                redaction_counts=redactor.counts,
            )
        return AIResult(text=raw, data=data, log_id=log_id, cost_eur=0.0, redaction_counts=redactor.counts)
