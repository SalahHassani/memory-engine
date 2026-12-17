"""The only door to the internet. Every AI call goes through AIClient.complete, which:
1. checks the daily spending cap and reserves the estimated cost (atomically, so parallel
   calls can't overshoot the cap); the reservation is settled with the real cost after,
2. runs the redaction filter over everything being sent,
3. saves the exact (redacted) payload to the local "what was sent" log,
4. calls the Anthropic API,
5. records tokens and cost, and restores placeholders locally.
"""

from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from app.security.redaction import Redactor

from .cost import BATCH_FACTOR, estimate_cost_eur, request_cost_eur


class AIError(Exception):
    """Something went wrong talking to the AI; message is safe to show the user."""


class SpendingCapReached(AIError):
    pass


class NoApiKey(AIError):
    pass


class AIUnreachable(AIError):
    """No connection, or the service is down: the chat can fall back to the local model."""


@dataclass
class AIResult:
    text: str  # restored text (placeholders replaced locally)
    data: Any = None  # parsed JSON, restored
    log_id: int | None = None
    cost_eur: float = 0.0
    redaction_counts: dict = field(default_factory=dict)


def _restore_obj(obj, redactor: Redactor):
    if isinstance(obj, str):
        return redactor.restore(obj)
    if isinstance(obj, list):
        return [_restore_obj(x, redactor) for x in obj]
    if isinstance(obj, dict):
        return {k: _restore_obj(v, redactor) for k, v in obj.items()}
    return obj


def parse_json_text(text: str) -> Any:
    """Tolerant JSON parse: strips code fences and surrounding prose."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t, flags=re.S)
    try:
        return json.loads(t)
    except json.JSONDecodeError:
        start, end = t.find("{"), t.rfind("}")
        if start != -1 and end > start:
            return json.loads(t[start : end + 1])
        raise


class AIClient:
    def __init__(self, store, config, api_key_getter: Callable[[], str | None], transport=None):
        self.store = store
        self.config = config
        self.api_key_getter = api_key_getter
        self._transport = transport  # tests inject a fake with .create(**kwargs)
        self._client = None

    def _messages_api(self):
        if self._transport is not None:
            return self._transport
        key = self.api_key_getter()
        if not key:
            raise NoApiKey("No Anthropic API key yet. Add one in Settings.")
        if self._client is None or getattr(self, "_key", None) != key:
            import anthropic

            self._client = anthropic.Anthropic(api_key=key, max_retries=2, timeout=120.0)
            self._key = key
        return self._client.messages

    def complete(
        self,
        *,
        task: str,
        model: str,
        system: str,
        messages: list[dict],
        schema: dict | None = None,
        max_tokens: int = 4000,
        effort: str = "low",
        restore: bool = True,
        system_prefix: str = "",
    ) -> AIResult:
        """`system_prefix`: a stable start of the system prompt, sent as a cached block."""
        settings = self.store.get_settings()
        cap = float(settings.get("spending_cap_eur", 1.0))
        kwargs, redactor, logged, payload_chars = self._prepare(
            settings, model, system, messages, schema, max_tokens, effort, system_prefix
        )
        estimate = estimate_cost_eur(self.config, model, payload_chars, expected_output_tokens=600)
        api = self._messages_api()
        red_messages = kwargs["messages"]
        logged_system = logged
        # Check the cap and reserve the estimate in one step, under the store lock, so two
        # parallel calls can't both see "room left" (review fix 0.6). The "sending" row
        # counts towards today's spend until it is settled below.
        with self.store.lock:
            spent = self.store.spend_today_eur()
            if spent + estimate > cap:
                raise SpendingCapReached(
                    f"Today's AI spending cap (€{cap:.2f}) is reached (spent €{spent:.3f}). "
                    "You can raise it in Settings, or continue tomorrow."
                )
            log_id = self.store.log_ai_request(
                timestamp=_now(),
                task=task,
                model=model,
                redacted_payload=json.dumps({"system": logged_system, "messages": red_messages}, ensure_ascii=False),
                status="sending",
                cost_eur=estimate,
                redaction_counts=json.dumps(redactor.counts),
            )
        try:
            resp = api.create(**kwargs)
        except Exception as exc:  # map SDK errors to friendly messages
            msg = _friendly_error(exc)
            self.store.update_ai_request(log_id, status="error", response_text=msg, cost_eur=0)
            raise (AIUnreachable if _unreachable(exc) else AIError)(msg) from exc

        usage = getattr(resp, "usage", None)
        uncached = int(getattr(usage, "input_tokens", 0) or 0)
        cache_read = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        cache_write = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
        in_tok = uncached + cache_read + cache_write
        out_tok = int(getattr(usage, "output_tokens", 0) or 0)
        cost = request_cost_eur(self.config, model, uncached, out_tok, cache_read, cache_write)
        stop = getattr(resp, "stop_reason", None)
        raw = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
        status = "ok" if stop != "refusal" else "refused"
        self.store.update_ai_request(
            log_id, status=status, response_text=raw, input_tokens=in_tok, output_tokens=out_tok, cost_eur=cost
        )
        if stop == "refusal":
            raise AIError("The AI declined to answer this one.")
        data = None
        if schema:
            try:
                parsed = parse_json_text(raw)
                data = _restore_obj(parsed, redactor) if restore else parsed
            except (json.JSONDecodeError, ValueError):
                data = None
        return AIResult(
            text=redactor.restore(raw) if restore else raw,
            data=data,
            log_id=log_id,
            cost_eur=cost,
            redaction_counts=redactor.counts,
        )

    @staticmethod
    def _prepare(settings, model, system, messages, schema, max_tokens, effort, system_prefix=""):
        """Redact everything that will be sent and build the request. Shared by normal and batch calls."""
        redactor = Redactor(allowed=frozenset(settings.get("redaction_allowed", [])))
        red_prefix = redactor.redact(system_prefix) if system_prefix else ""
        red_system = redactor.redact(system)
        red_messages = [{"role": m["role"], "content": redactor.redact(m["content"])} for m in messages]
        payload_chars = len(red_prefix) + len(red_system) + sum(len(m["content"]) for m in red_messages)
        kwargs: dict[str, Any] = dict(
            model=model,
            max_tokens=max_tokens,
            system=red_system,
            messages=red_messages,
            output_config={"effort": effort},
        )
        if red_prefix:
            kwargs["system"] = [
                {"type": "text", "text": red_prefix, "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": red_system},
            ]
        if schema:
            kwargs["output_config"]["format"] = {"type": "json_schema", "schema": schema}
        logged = f"{red_prefix}\n\n{red_system}" if red_prefix else red_system
        return kwargs, redactor, logged, payload_chars

    # ---- Phase 6 step 7: Message Batches (half price, result within 24 h) ---------------
    def batch_request(
        self,
        *,
        task: str,
        model: str,
        system: str,
        messages: list[dict],
        custom_id: str,
        schema: dict | None = None,
        max_tokens: int = 4000,
        effort: str = "low",
    ) -> tuple[dict, int, dict]:
        """Redact, check the cap, log it as 'batched'. Returns (request, log_id, placeholder mapping).
        The mapping stays in the encrypted database until the result is back."""
        settings = self.store.get_settings()
        cap = float(settings.get("spending_cap_eur", 1.0))
        kwargs, redactor, logged, chars = self._prepare(settings, model, system, messages, schema, max_tokens, effort)
        estimate = estimate_cost_eur(self.config, model, chars, expected_output_tokens=600) * BATCH_FACTOR
        with self.store.lock:
            spent = self.store.spend_today_eur()
            if spent + estimate > cap:
                raise SpendingCapReached(
                    f"Today's AI spending cap (€{cap:.2f}) is reached (spent €{spent:.3f}). "
                    "You can raise it in Settings, or continue tomorrow."
                )
            log_id = self.store.log_ai_request(
                timestamp=_now(),
                task=task,
                model=model,
                redacted_payload=json.dumps({"system": logged, "messages": kwargs["messages"]}, ensure_ascii=False),
                status="batched",
                cost_eur=estimate,
                redaction_counts=json.dumps(redactor.counts),
            )
        return {"custom_id": custom_id, "params": kwargs}, log_id, dict(redactor.mapping)

    def submit_batch(self, requests: list[dict]) -> str:
        try:
            return self._messages_api().batches.create(requests=requests).id
        except Exception as exc:
            raise (AIUnreachable if _unreachable(exc) else AIError)(_friendly_error(exc)) from exc

    def batch_ended(self, remote_id: str) -> bool:
        try:
            return self._messages_api().batches.retrieve(remote_id).processing_status == "ended"
        except Exception as exc:
            raise (AIUnreachable if _unreachable(exc) else AIError)(_friendly_error(exc)) from exc

    def batch_results(self, remote_id: str):
        try:
            return list(self._messages_api().batches.results(remote_id))
        except Exception as exc:
            raise (AIUnreachable if _unreachable(exc) else AIError)(_friendly_error(exc)) from exc

    def settle_batch_item(
        self, log_id: int, result, mapping: dict, model: str, schema: dict | None = None, restore: bool = True
    ) -> AIResult | None:
        """Record one batch result (cost at the batch price, and what that saved). None if it failed."""
        if getattr(result, "type", "") != "succeeded":
            self.store.update_ai_request(log_id, status="error", response_text=f"batch: {result.type}", cost_eur=0)
            return None
        resp = result.message
        usage = getattr(resp, "usage", None)
        uncached = int(getattr(usage, "input_tokens", 0) or 0)
        cache_read = int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        cache_write = int(getattr(usage, "cache_creation_input_tokens", 0) or 0)
        out_tok = int(getattr(usage, "output_tokens", 0) or 0)
        full = request_cost_eur(self.config, model, uncached, out_tok, cache_read, cache_write)
        cost = round(full * BATCH_FACTOR, 6)
        raw = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", "") == "text")
        refused = getattr(resp, "stop_reason", None) == "refusal"
        self.store.update_ai_request(
            log_id,
            status="refused" if refused else "ok",
            response_text=raw,
            input_tokens=uncached + cache_read + cache_write,
            output_tokens=out_tok,
            cost_eur=cost,
            saved_eur=round(full - cost, 6),
        )
        if refused:
            return None
        redactor = Redactor(mapping=dict(mapping))
        data = None
        if schema:
            try:
                parsed = parse_json_text(raw)
                data = _restore_obj(parsed, redactor) if restore else parsed
            except (json.JSONDecodeError, ValueError):
                data = None
        return AIResult(text=redactor.restore(raw) if restore else raw, data=data, log_id=log_id, cost_eur=cost)


def _now() -> str:
    from app.db.store import now_iso

    return now_iso()


def _unreachable(exc: Exception) -> bool:
    try:
        import anthropic
    except ImportError:  # pragma: no cover
        return False
    if isinstance(exc, anthropic.APIConnectionError):  # includes timeouts
        return True
    return isinstance(exc, anthropic.APIStatusError) and exc.status_code >= 500


def _friendly_error(exc: Exception) -> str:
    try:
        import anthropic
    except ImportError:  # pragma: no cover
        return str(exc)
    if isinstance(exc, anthropic.AuthenticationError):
        return "The Anthropic API key was rejected. Check it in Settings."
    if isinstance(exc, anthropic.RateLimitError):
        return "The AI service is busy (rate limit). Try again in a minute."
    if isinstance(exc, anthropic.APIConnectionError):
        return "Couldn't reach the AI service. Are you offline?"
    if isinstance(exc, anthropic.APIStatusError):
        return f"The AI service returned an error ({exc.status_code})."
    return f"AI call failed: {exc.__class__.__name__}"
