"""Training runs from the app (Phase 4 step 4): bundle, key over a pipe, progress, cancel,
resume. The training process is a fake with the same CLI and events (no ML in CI)."""

import json
import os
import stat
import sys
import time
from pathlib import Path

import pytest

from app.dataset import synthetic
from app.models_registry import catalogue, training

FAKE = Path(__file__).with_name("fake_trainer.py")
hwmod = catalogue.hardware_module()


@pytest.fixture
def env(unlocked, monkeypatch):
    client, state, config = unlocked
    store = state.session.store
    store.set_settings({"user_name": "Alex Beispiel"})
    monkeypatch.setattr(training, "training_python", lambda: Path(sys.executable))
    monkeypatch.setattr(
        training, "command",
        lambda target, b, o, resume: [sys.executable, str(FAKE), "--target", target, "--bundle", str(b), "--out", str(o)]
        + (["--resume"] if resume else []),
    )  # fmt: skip
    gpu = hwmod.Hardware(gpus=[hwmod.Gpu("RTX 4090", 24.0)], ram_gb=64, cpus=16)
    monkeypatch.setattr(catalogue, "hardware", lambda refresh=False: gpu)
    monkeypatch.setenv("FAKE_TRAIN_MODE", "ok")
    return client, store, config


def wait_status(client, rid, want, timeout=15):
    end = time.time() + timeout
    while time.time() < end:
        r = client.get(f"/api/models/runs/{rid}").json()
        if r["status"] in want:
            return r
        time.sleep(0.1)
    raise AssertionError(f"run {rid} still {r['status']}")


def start(client, **kw):
    body = {"base_model": "qwen3-8b", "target": "local", "accept_license": True, **kw}
    return client.post("/api/models/train", json=body)


def test_needs_license_ready_data_and_known_model(env):
    client, store, _ = env
    assert start(client, accept_license=False).status_code == 400
    assert start(client, base_model="gpt-9").status_code == 400
    r = start(client)
    assert r.status_code == 409 and "Not yet" in r.json()["detail"]
    synthetic.seed_store(store, 600)
    assert start(client, target="rented").status_code == 400  # step 8
    assert start(client, overrides={"train.seed": 1}).status_code == 400


def test_local_run_end_to_end(env):
    client, store, config = env
    synthetic.seed_store(store, 600)
    r = start(client, overrides={"train.epochs": 2})
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    run = wait_status(client, rid, {"done"})
    assert run["progress"] == 1.0 and run["model_id"]
    assert [p["step"] for p in run["loss"]] == [1, 2, 3, 4, 5] and run["loss"][1]["eval_loss"] == 1.1
    assert run["config"]["train"]["epochs"] == 2

    run_dir = config.home / "runs" / str(rid)
    assert stat.S_IMODE(os.stat(run_dir).st_mode) == 0o700
    assert stat.S_IMODE(os.stat(run_dir / "bundle.metrain").st_mode) == 0o600
    key = store.one("SELECT bundle_key FROM training_runs WHERE id=?", (rid,))["bundle_key"]
    for p in run_dir.rglob("*"):  # the key is never written next to the bundle
        if p.is_file():
            assert key not in p.read_bytes().hex() and key not in p.read_text(errors="ignore")
    seen = json.loads((run_dir / "out" / "seen.json").read_text())
    assert seen["files"] == ["eval.jsonl", "manifest.json", "train.jsonl", "train_config.yaml"]
    m = seen["manifest"]
    assert m["base_model"]["id"] == "qwen3-8b" and m["user_name"] == "Alex Beispiel"
    assert m["claude_examples_included"] is False and m["excluded_claude"] > 0
    # edited and correction examples count twice
    rows = store.q("SELECT * FROM training_examples WHERE status='approved' AND split='train' AND generator!='claude'")
    doubled = sum(1 for r in rows if r["edited"] or r["type"] == "correction")
    assert seen["train_lines"] == len(rows) + doubled

    model = client.get("/api/models/runs").json()["runs"][0]
    assert model["id"] == rid
    row = store.one("SELECT * FROM models WHERE id=?", (run["model_id"],))
    assert row["status"] == "trained" and row["target"] == "local" and json.loads(row["metrics_json"])["steps"] == 5


def test_failure_is_reported(env, monkeypatch):
    client, store, _ = env
    synthetic.seed_store(store, 600)
    monkeypatch.setenv("FAKE_TRAIN_MODE", "fail")
    run = wait_status(client, start(client).json()["id"], {"failed"})
    assert run["message"] == "CUDA out of memory" and not run["model_id"]


def test_cancel_and_resume(env, monkeypatch):
    client, store, config = env
    synthetic.seed_store(store, 600)
    monkeypatch.setenv("FAKE_TRAIN_MODE", "slow")
    rid = start(client).json()["id"]
    assert start(client).status_code == 409  # one run at a time
    time.sleep(1.2)
    r = client.post(f"/api/models/runs/{rid}/cancel").json()
    assert r["status"] == "cancelled" and "resume" in r["message"]
    monkeypatch.setenv("FAKE_TRAIN_MODE", "ok")
    assert client.post(f"/api/models/runs/{rid}/resume").status_code == 200
    run = wait_status(client, rid, {"done"})
    assert json.loads((config.home / "runs" / str(rid) / "out" / "seen.json").read_text())["resume"] is True
    assert run["model_id"]


def test_cpu_trial_needs_tiny_model_and_little_data(env):
    client, store, _ = env
    synthetic.seed_store(store, 60)
    r = start(client, target="cpu")
    assert r.status_code == 409 and "too big for a CPU trial" in r.json()["detail"]
    r = start(client, target="cpu", base_model="qwen3-0.6b")
    assert r.status_code == 200, r.text
    run = wait_status(client, r.json()["id"], {"done"})
    assert run["cpu_trial"] is True


def test_local_target_without_gpu(env, monkeypatch):
    client, store, _ = env
    synthetic.seed_store(store, 600)
    monkeypatch.setattr(catalogue, "hardware", lambda refresh=False: hwmod.Hardware(ram_gb=16))
    r = start(client)
    assert r.status_code == 409 and "No NVIDIA GPU" in r.json()["detail"]
