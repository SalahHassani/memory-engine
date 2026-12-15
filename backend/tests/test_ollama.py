"""Local model client (Ollama) and the generator setting (Phase 2 step 2).
No real Ollama is needed: httpx.MockTransport stands in for it."""

import json

import httpx
import pytest

from app.ai.client import AIError
from app.ai.ollama_client import OllamaClient, OllamaUnavailable, assert_local_url
from app.db.migrations import migrate


def fake_ollama(reply: dict | str, models=("qwen2.5:7b-instruct",), seen: list | None = None, status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/version":
            return httpx.Response(200, json={"version": "0.13.0"})
        if request.url.path == "/api/tags":
            return httpx.Response(200, json={"models": [{"name": m} for m in models]})
        if request.url.path == "/api/chat":
            body = json.loads(request.content)
            if seen is not None:
                seen.append(body)
            if status != 200:
                return httpx.Response(status, json={"error": "nope"})
            content = reply if isinstance(reply, str) else json.dumps(reply)
            return httpx.Response(
                200,
                json={"message": {"role": "assistant", "content": content}, "prompt_eval_count": 50, "eval_count": 9},
            )
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def refuse_all():
    def handler(request):
        raise httpx.ConnectError("connection refused", request=request)

    return httpx.MockTransport(handler)


def test_status_reports_models(unlocked):
    _, state, _ = unlocked
    store = state.session.store
    st = OllamaClient(store, transport=fake_ollama({})).status("qwen2.5:7b-instruct")
    assert st["running"] and st["version"] == "0.13.0" and st["model_ready"]
    assert not OllamaClient(store, transport=fake_ollama({})).status("llama3.1:8b-instruct")["model_ready"]
    down = OllamaClient(store, transport=refuse_all()).status("qwen2.5:7b-instruct")
    assert down["running"] is False and "ollama" in down["install_guide"].lower()


def test_complete_logs_locally_with_zero_cost(unlocked):
    _, state, _ = unlocked
    store = state.session.store
    seen: list = []
    client = OllamaClient(store, transport=fake_ollama({"ok": True}, seen=seen))
    schema = {"type": "object", "properties": {"ok": {"type": "boolean"}}}
    res = client.complete(
        task="generate_examples",
        model="qwen2.5:7b-instruct",
        system="sys",
        messages=[{"role": "user", "content": "mail me at alex@example.org"}],
        schema=schema,
    )
    assert res.data == {"ok": True} and res.cost_eur == 0.0
    assert seen[0]["format"] == schema and seen[0]["stream"] is False
    assert seen[0]["messages"][0] == {"role": "system", "content": "sys"}
    assert "alex@example.org" not in json.dumps(seen[0])  # the redaction filter ran
    log = store.q("SELECT * FROM ai_request_log ORDER BY id DESC LIMIT 1")[0]
    assert log["model"] == "ollama:qwen2.5:7b-instruct" and log["status"] == "ok" and log["cost_eur"] == 0
    assert log["task"] == "generate_examples" and log["output_tokens"] == 9


def test_restore_false_keeps_placeholders(unlocked):
    _, state, _ = unlocked
    store = state.session.store
    client = OllamaClient(store, transport=fake_ollama({"answer": "write to [EMAIL_1]"}))
    msgs = [{"role": "user", "content": "alex@example.org"}]
    kept = client.complete(task="t", model="m", system="s", messages=msgs, schema={"type": "object"}, restore=False)
    assert kept.data == {"answer": "write to [EMAIL_1]"}
    restored = client.complete(task="t", model="m", system="s", messages=msgs, schema={"type": "object"})
    assert restored.data == {"answer": "write to alex@example.org"}


def test_errors_are_friendly(unlocked):
    _, state, _ = unlocked
    store = state.session.store
    with pytest.raises(OllamaUnavailable):
        OllamaClient(store, transport=refuse_all()).complete(task="t", model="m", system="s", messages=[])
    with pytest.raises(AIError, match="ollama pull m"):
        OllamaClient(store, transport=fake_ollama({}, status=404)).complete(
            task="t", model="m", system="s", messages=[]
        )
    statuses = [r["status"] for r in store.q("SELECT status FROM ai_request_log")]
    assert statuses == ["error", "error"]


def test_ollama_must_be_local():
    assert assert_local_url("http://localhost:11434/") == "http://localhost:11434"
    with pytest.raises(ValueError):
        assert_local_url("http://ollama.example.com:11434")


def test_generator_defaults_to_local(unlocked):
    client, _, _ = unlocked
    s = client.get("/api/settings").json()
    assert s["example_generator"] == "local" and s["ollama_model"] == "qwen2.5:7b-instruct"
    assert s["claude_generator_opt_in"] is False
    assert "anthropic.com/legal" in s["terms_note"]


def test_existing_off_setting_migrates_to_local(unlocked):
    _, state, _ = unlocked
    store = state.session.store
    store.set_settings({"example_generator": "off"})
    store.conn.execute("PRAGMA user_version = 2")  # as on a Phase 1/step-1 install
    migrate(store.conn)
    assert store.get_settings()["example_generator"] == "local"


def test_claude_generator_needs_explicit_opt_in(unlocked):
    client, _, _ = unlocked
    r = client.patch("/api/settings", json={"example_generator": "claude"})
    assert r.status_code == 400 and "anthropic.com/legal" in r.json()["detail"]
    r = client.patch("/api/settings", json={"example_generator": "claude", "claude_generator_opt_in": True})
    assert r.status_code == 200 and r.json()["example_generator"] == "claude"
    # withdrawing the opt-in switches Claude generation off
    r = client.patch("/api/settings", json={"claude_generator_opt_in": False})
    assert r.json()["example_generator"] == "off"
    assert client.patch("/api/settings", json={"ollama_model": "bad model; rm -rf"}).status_code == 422


def test_generator_status_endpoint(app_env):
    client, state, _ = app_env
    state.ollama_transport = fake_ollama({}, models=("llama3.1:8b-instruct",))
    from tests.conftest import PASS

    r = client.post("/api/auth/setup", json={"passphrase": PASS, "language": "en"})
    client.headers["X-CSRF-Token"] = r.json()["csrf"]
    g = client.get("/api/settings/generator").json()
    assert g["ollama"]["running"] and not g["ollama"]["model_ready"]
    client.patch("/api/settings", json={"ollama_model": "llama3.1:8b-instruct"})
    assert client.get("/api/settings/generator").json()["ollama"]["model_ready"]
