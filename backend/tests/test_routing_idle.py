"""Phase 5 step 0: model routing table and idle unloading of local models."""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from app.ai.client import AIError, AIResult
from app.ai.routing import DEFAULT_ROUTING, Router, routing_table
from app.resources import IdleModel, unload_idle


class FakeStore:
    def __init__(self, **settings):
        self.settings = {"ollama_model": "qwen-test", **settings}

    def get_settings(self):
        return self.settings


class FakeClient:
    def __init__(self, name, fail=False):
        self.name, self.fail, self.calls = name, fail, []

    def complete(self, **kw):
        self.calls.append(kw)
        if self.fail:
            raise AIError("down")
        return AIResult(text=self.name)


class FakeLocal(FakeClient):
    def __init__(self, ready=True, fail=False):
        super().__init__("local", fail)
        self.ready = ready

    def available(self, model):
        return self.ready


def make(routing=None, ready=True, local_fail=False):
    store = FakeStore(model_routing=routing or {})
    cfg = SimpleNamespace(extraction_model="claude-haiku-test")
    claude, local = FakeClient("claude"), FakeLocal(ready, local_fail)
    return Router(store, cfg, claude, local), claude, local


def test_defaults_and_bad_values_ignored():
    assert routing_table({}) == DEFAULT_ROUTING
    t = routing_table({"model_routing": {"chat": "local", "extract_facts": "nonsense", "unknown": "claude"}})
    assert t["chat"] == "local" and t["extract_facts"] == DEFAULT_ROUTING["extract_facts"] and "unknown" not in t


def test_auto_uses_local_when_ready_else_claude():
    r, claude, local = make(ready=True)
    assert r.complete(task="extract_facts", model="m", system="s", messages=[]).text == "local"
    assert local.calls[0]["model"] == "qwen-test"
    r, claude, local = make(ready=False)
    assert r.complete(task="extract_facts", model="m", system="s", messages=[]).text == "claude"
    assert claude.calls[0]["model"] == "m"


def test_auto_falls_back_to_claude_once_when_local_fails():
    r, claude, local = make(ready=True, local_fail=True)
    assert r.complete(task="extract_facts", model="m", system="s", messages=[]).text == "claude"


def test_forced_local_never_falls_back_to_claude():
    r, claude, local = make(routing={"documents": "local"}, ready=True, local_fail=True)
    with pytest.raises(AIError):
        r.complete(task="documents", model="m", system="s", messages=[])
    assert claude.calls == []


def test_forced_claude_and_chat_default():
    r, claude, local = make(routing={"extract_facts": "claude"})
    r.complete(task="extract_facts", model="m", system="s", messages=[])
    r.complete(task="chat", model="m", system="s", messages=[])
    assert len(claude.calls) == 2 and local.calls == []


class Dummy(IdleModel):
    def __init__(self):
        self._lock = threading.Lock()
        self.model = None

    def use(self):
        self._touch()
        self.model = object()

    def loaded(self):
        return self.model is not None

    def _drop(self):
        self.model = None


def test_idle_models_unload_after_timeout_only():
    d = Dummy()
    d.use()
    t0 = d._last_used
    assert unload_idle([d], 5, now=t0 + 60) == []  # 1 minute: keep
    assert unload_idle([d], 0, now=t0 + 9999) == []  # 0 = never unload
    assert unload_idle([d], 5, now=t0 + 301) == ["Dummy"]
    assert not d.loaded()
    d.use()
    assert d.loaded()  # loads again on next use


def test_model_in_use_is_not_unloaded():
    d = Dummy()
    d.use()
    with d._lock:
        assert unload_idle([d], 5, now=d._last_used + 999) == []
    assert d.loaded()


def test_settings_api_routing(unlocked):
    c, state, _ = unlocked
    assert state.session.router is not None
    r = c.patch("/api/settings", json={"model_routing": {"extract_facts": "claude"}, "model_idle_minutes": 10})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["model_routing"]["extract_facts"] == "claude" and body["model_idle_minutes"] == 10
    assert body["model_routing"]["chat"] == "claude"
    r = c.patch("/api/settings", json={"model_routing": {"chat": "gpt"}})
    assert r.status_code == 422
