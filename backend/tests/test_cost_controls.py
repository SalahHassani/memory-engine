"""Review fixes 0.6 (spending cap reservation) and 0.7 (prompt caching). Models are mocked."""

import threading
import time
from types import SimpleNamespace

import pytest

from app.ai.client import SpendingCapReached
from app.ai.cost import estimate_cost_eur, request_cost_eur
from app.ai.costs_report import report


class SlowAPI:
    """Fake messages API that takes a while, so two calls overlap."""

    def __init__(self, delay=0.3, usage=None):
        self.delay, self.calls = delay, []
        self.usage = usage or SimpleNamespace(input_tokens=100, output_tokens=50)

    def create(self, **kw):
        self.calls.append(kw)
        time.sleep(self.delay)
        return SimpleNamespace(
            content=[SimpleNamespace(type="text", text="ok")], usage=self.usage, stop_reason="end_turn"
        )


def _call(ai, out, i):
    try:
        ai.complete(
            task="chat", model="claude-sonnet-5-5", system="s" * 3000, messages=[{"role": "user", "content": "hi"}]
        )
        out[i] = "ok"
    except SpendingCapReached:
        out[i] = "capped"


def test_parallel_calls_cannot_overshoot_the_cap(unlocked):
    _, state, config = unlocked
    s = state.session
    est = estimate_cost_eur(config, "claude-sonnet-5-5", 3000 + 2, expected_output_tokens=600)
    s.store.set_settings({"spending_cap_eur": est * 1.5})  # room for exactly one call
    s.ai._transport = api = SlowAPI()
    out: dict = {}
    threads = [threading.Thread(target=_call, args=(s.ai, out, i)) for i in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(out.values()) == ["capped", "capped", "ok"]
    assert len(api.calls) == 1


def test_reservation_is_settled_with_the_real_cost(unlocked):
    _, state, config = unlocked
    s = state.session
    s.ai._transport = SlowAPI(delay=0)
    res = s.ai.complete(
        task="chat", model="claude-sonnet-5-5", system="x", messages=[{"role": "user", "content": "hi"}]
    )
    row = s.store.one("SELECT status, cost_eur FROM ai_request_log WHERE id=?", (res.log_id,))
    assert row["status"] == "ok"
    assert row["cost_eur"] == pytest.approx(request_cost_eur(config, "claude-sonnet-5-5", 100, 50))


def test_failed_call_releases_its_reservation(unlocked, fake_ai):
    client, state, _ = unlocked
    s = state.session
    fake_ai.fail_with = RuntimeError("boom")
    with pytest.raises(Exception):
        s.ai.complete(task="chat", model="claude-sonnet-5-5", system="x", messages=[{"role": "user", "content": "hi"}])
    assert s.store.spend_today_eur() == 0


# ---- 0.7 prompt caching -----------------------------------------------------------
def test_chat_sends_the_stable_prompt_as_a_cached_block(unlocked, fake_ai):
    client, state, _ = unlocked
    s = state.session
    f = s.store.add_fact("me", "lives_in", "Munich", status="confirmed", topic="places")
    s.retriever.index_fact(f)
    client.post("/api/chat", json={"message": "Where do I live?"})
    client.post("/api/chat", json={"message": "Tell me something else."})
    first, second = (c["system_blocks"] for c in fake_ai.calls[-2:])
    assert first[0]["cache_control"] == {"type": "ephemeral"}
    assert "<style_card>" in first[0]["text"] and "<memories>\n" not in first[0]["text"]
    assert "cache_control" not in first[1] and first[1]["text"].startswith("<memories>")
    assert first[0]["text"] == second[0]["text"]  # byte-identical prefix → cache hits


def test_logged_payload_still_shows_the_whole_system_prompt(unlocked, fake_ai):
    client, state, _ = unlocked
    r = client.post("/api/chat", json={"message": "hi"}).json()
    row = state.session.store.one("SELECT redacted_payload FROM ai_request_log WHERE id=?", (r["request_log_id"],))
    text = row["redacted_payload"]
    assert "<style_card>" in text and "<memories>" in text


def test_cache_reads_are_priced_cheaper_and_writes_dearer(unlocked):
    _, _, config = unlocked
    base = request_cost_eur(config, "claude-sonnet-5-5", 1000, 0)
    assert request_cost_eur(config, "claude-sonnet-5-5", 0, 0, cache_read_tokens=1000) == pytest.approx(base * 0.1)
    assert request_cost_eur(config, "claude-sonnet-5-5", 0, 0, cache_write_tokens=1000) == pytest.approx(base * 1.25)


def test_cost_dashboard_counts_cache_reads_correctly(unlocked):
    _, state, config = unlocked
    s = state.session
    usage = SimpleNamespace(
        input_tokens=50, output_tokens=100, cache_read_input_tokens=900, cache_creation_input_tokens=0
    )
    s.ai._transport = SlowAPI(delay=0, usage=usage)
    s.ai.complete(task="chat", model="claude-sonnet-5-5", system="x", messages=[{"role": "user", "content": "hi"}])
    rep = report(s.store)
    expected = request_cost_eur(config, "claude-sonnet-5-5", 50, 100, cache_read_tokens=900)
    assert rep["today_eur"] == pytest.approx(round(expected, 4))
    chat = next(f for f in rep["by_feature"] if f["feature"] == "chat")
    assert chat["tokens"] == 50 + 900 + 100  # all tokens shown, only the euros are discounted
