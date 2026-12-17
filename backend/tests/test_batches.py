"""Phase 6 step 7: Message Batches for background work, and battery mode. Synthetic data
(fixture person Alex Beispiel); the Anthropic API is always faked."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app import resources
from app.ai.costs_report import report
from app.dataset.generator import collect_batches, generate_pending, pending_sources

SOURCE = (
    "Night shifts are the hardest part of nursing, but I like how calm the ward is at 3am. Mail me at alex@example.com."
)
EXAMPLES = {
    "examples": [
        {
            "question": "What's the hardest part of your job?",
            "answer": "Night shifts are the hardest part of nursing.",
            "type": "opinion",
            "topic": "work",
            "language": "en",
        }
    ]
}


class FakeBatches:
    def __init__(self):
        self.created, self.status, self.results_list = [], "in_progress", []

    def create(self, requests):
        self.created.append(requests)
        return SimpleNamespace(id=f"msgbatch_{len(self.created)}")

    def retrieve(self, remote_id):
        return SimpleNamespace(id=remote_id, processing_status=self.status)

    def results(self, remote_id):
        return iter(self.results_list)


def succeeded(custom_id, body):
    msg = SimpleNamespace(
        content=[SimpleNamespace(type="text", text=json.dumps(body))],
        usage=SimpleNamespace(input_tokens=1000, output_tokens=200),
        stop_reason="end_turn",
    )
    return SimpleNamespace(custom_id=custom_id, result=SimpleNamespace(type="succeeded", message=msg))


@pytest.fixture
def alex(unlocked, fake_ai):
    _, state, _ = unlocked
    s = state.session
    s.store.set_settings(
        {
            "user_name": "Alex Beispiel",
            "extract_on_save": False,
            "example_generator": "claude",
            "claude_generator_opt_in": True,
        }
    )
    s.store.add_entry("text", SOURCE)
    fake_ai.batches = FakeBatches()
    return s, fake_ai.batches


def test_background_generation_goes_into_one_redacted_batch(alex):
    s, batches = alex
    out = generate_pending(s)
    assert out["batched"] == 1
    req = batches.created[0][0]
    sent = json.dumps(req["params"])
    assert req["custom_id"].startswith("gen-entry-")
    assert "alex@example.com" not in sent and "[EMAIL_1]" in sent  # redacted like every other call
    log = s.store.one("SELECT status, cost_eur FROM ai_request_log ORDER BY id DESC LIMIT 1")
    assert log["status"] == "batched" and log["cost_eur"] > 0  # reserved against the daily cap
    assert generate_pending(s)["batched"] == 0  # not sent twice while it waits
    assert len(batches.created) == 1


def test_finished_batch_stores_examples_at_half_price(alex):
    s, batches = alex
    generate_pending(s)
    assert collect_batches(s) == {"done": 0, "failed": 0, "open_batches": 1}
    cid = batches.created[0][0]["custom_id"]
    batches.status, batches.results_list = "ended", [succeeded(cid, EXAMPLES)]
    assert collect_batches(s) == {"done": 1, "failed": 0, "open_batches": 0}
    ex = s.store.one("SELECT generator, status FROM training_examples")
    assert ex["generator"] == "claude" and ex["status"] in ("pending", "rejected")
    log = s.store.one("SELECT status, cost_eur, saved_eur FROM ai_request_log WHERE task='generate_examples'")
    assert log["status"] == "ok" and log["saved_eur"] == pytest.approx(log["cost_eur"])  # half price
    assert pending_sources(s.store) == []
    assert report(s.store)["saved_month_eur"] > 0


def test_failed_request_leaves_the_source_for_next_time(alex):
    s, batches = alex
    generate_pending(s)
    cid = batches.created[0][0]["custom_id"]
    batches.status = "ended"
    batches.results_list = [SimpleNamespace(custom_id=cid, result=SimpleNamespace(type="errored"))]
    assert collect_batches(s)["failed"] == 1
    assert len(pending_sources(s.store)) == 1
    assert generate_pending(s)["batched"] == 1  # tried again in a new batch


def test_batch_off_uses_normal_calls(alex, fake_ai):
    s, batches = alex
    s.store.set_settings({"use_batch_api": False})
    fake_ai.generation = EXAMPLES
    out = generate_pending(s)
    assert out["sources"] == 1 and batches.created == []


def power(tmp_path: Path, mains_online: str | None, bat_status: str = "Discharging") -> Path:
    d = tmp_path / "power"
    (d / "BAT0").mkdir(parents=True)
    (d / "BAT0" / "type").write_text("Battery\n")
    (d / "BAT0" / "status").write_text(bat_status + "\n")
    if mains_online is not None:
        (d / "AC").mkdir()
        (d / "AC" / "type").write_text("Mains\n")
        (d / "AC" / "online").write_text(mains_online + "\n")
    return d


def test_on_battery_reads_the_power_supply(tmp_path):
    assert resources.on_battery(power(tmp_path / "a", "0")) is True
    assert resources.on_battery(power(tmp_path / "b", "1")) is False
    assert resources.on_battery(power(tmp_path / "c", None, "Discharging")) is True
    assert resources.on_battery(power(tmp_path / "d", None, "Charging")) is False
    assert resources.on_battery(tmp_path / "missing") is False  # desktop / unknown


def test_heavy_jobs_wait_on_battery(unlocked, monkeypatch):
    _, state, _ = unlocked
    s = state.session
    s.store.x("DELETE FROM jobs")
    monkeypatch.setattr(resources, "on_battery", lambda *a, **k: True)
    heavy = s.jobs.enqueue("batch_poll", {})
    light = s.jobs.enqueue("tag_entries", {})
    s.jobs.run_pending()
    assert s.jobs.get(light)["status"] != "queued"
    assert s.jobs.get(heavy)["status"] == "queued"  # waits for mains power
    s.store.set_settings({"battery_saver": False})
    s.jobs.run_pending()
    assert s.jobs.get(heavy)["status"] != "queued"
