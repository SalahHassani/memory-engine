"""Bundle encryption, config safety, data prep, targets (Phase 4 step 4). No torch needed."""

import io
import json

import pytest
import yaml

from me_train import bundle, data, hardware, run, targets
from me_train import config as cfgmod
from tests.conftest import load_synthetic

FILES = {"train.jsonl": b'{"messages": []}\n', "eval.jsonl": b"", "manifest.json": b"{}"}


def test_bundle_round_trip_and_header_has_no_content():
    key = bundle.new_key()
    blob = bundle.make(FILES, key, meta={"examples": 1})
    assert bundle.open_(blob, key) == FILES
    assert bundle.header(blob)["files"] == sorted(FILES)
    assert b"messages" not in blob  # encrypted


def test_bundle_wrong_key_or_tamper_fails():
    key = bundle.new_key()
    blob = bundle.make(FILES, key)
    with pytest.raises(bundle.BundleError):
        bundle.open_(blob, bundle.new_key())
    bad = bytearray(blob)
    bad[-5] ^= 1
    with pytest.raises(bundle.BundleError):
        bundle.open_(bytes(bad), key)
    with pytest.raises(bundle.BundleError):
        bundle.make({"../x": b""}, key)
    with pytest.raises(bundle.BundleError):
        bundle.open_(b"nope", key)


def test_training_config_never_enables_telemetry_or_hub():
    cfg = cfgmod.load()
    for has_eval in (True, False):
        kw = cfgmod.sft_kwargs(cfg, "/tmp/x", has_eval=has_eval)
        assert kw["report_to"] == "none" and kw["push_to_hub"] is False and kw["hub_model_id"] is None
    env = cfgmod.apply_no_telemetry({})
    assert env["WANDB_DISABLED"] == "true" and env["HF_HUB_DISABLE_TELEMETRY"] == "1"
    raw = yaml.safe_load(cfgmod.DEFAULT_PATH.read_text())
    flat = json.dumps(raw)
    assert "push_to_hub" not in flat and "wandb" not in flat and "report_to" not in flat
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.load(text="train:\n  push_to_hub: true\n")
    with pytest.raises(cfgmod.ConfigError):
        cfgmod.load(text="train:\n  report_to: wandb\n")


def test_defaults_match_spec_and_overrides_are_bounded():
    cfg = cfgmod.load()
    assert (cfg["lora"]["rank"], cfg["lora"]["alpha"], cfg["lora"]["dropout"]) == (16, 32, 0.05)
    assert cfg["train"]["learning_rate"] == 2e-4 and cfg["train"]["max_seq_length"] == 2048
    assert cfg["train"]["assistant_only_loss"] is True and cfg["weights"] == {"edited": 2, "correction": 2}
    out = cfgmod.with_overrides(cfg, {"train.epochs": 2, "lora.rank": 32})
    assert out["train"]["epochs"] == 2 and out["lora"]["rank"] == 32 and cfg["lora"]["rank"] == 16
    for bad in ({"train.epochs": 50}, {"train.seed": 1}, {"lora.rank": True}):
        with pytest.raises(cfgmod.ConfigError):
            cfgmod.with_overrides(cfg, bad)
    cpu = cfgmod.for_cpu_trial(cfg)
    assert cpu["train"]["max_steps"] == 30 and cpu["train"]["load_in_4bit"] is False
    assert cfgmod.sft_kwargs(cpu, "/tmp/x", has_eval=True, cpu=True)["max_steps"] == 30


def test_system_line_is_the_runtime_persona_line():
    syn = load_synthetic()
    rows = syn.examples(20)
    text = "\n".join(json.dumps({"messages": r["messages"]}) for r in rows)
    out = data.load_jsonl(text, "Alex Beispiel")
    assert len(out) == 20
    assert all(
        r["messages"][0] == {"role": "system", "content": "You are Alex Beispiel. Speak as yourself."} for r in out
    )
    assert sum(m["role"] == "system" for m in out[0]["messages"]) == 1


def test_targets_check_hardware():
    big = {"name": "Qwen3 8B", "vram_train_gb": 12}
    tiny = {"name": "Qwen3 0.6B", "vram_train_gb": 4, "cpu_trial": True}
    none = hardware.Hardware(ram_gb=16)
    gpu8 = hardware.Hardware(gpus=[hardware.Gpu("RTX", 8.0)], ram_gb=16)
    local, cpu = targets.get("local"), targets.get("cpu")
    assert "No NVIDIA GPU" in local.check(big, none)
    assert "needs 12 GB" in local.check(big, gpu8)
    assert local.check(tiny, gpu8) is None
    assert "too big for a CPU trial" in cpu.check(big, none) and cpu.check(tiny, none) is None
    assert not local.sends_data_off_machine and not cpu.sends_data_off_machine


def test_run_entry_reads_key_from_stdin_and_reports(tmp_path, monkeypatch, capsys):
    key = bundle.new_key()
    path = tmp_path / "b.metrain"
    path.write_bytes(bundle.make(FILES, key))
    seen = {}

    def fake_run(self, blob, k, out_dir, *, resume, cache_dir):
        seen["key"] = k
        assert bundle.open_(blob, k) == FILES
        return {"steps": 3}

    monkeypatch.setattr(targets.CpuTrialTarget, "run", fake_run)
    monkeypatch.setattr("sys.stdin", io.StringIO(key.hex() + "\n"))
    assert run.main(["--target", "cpu", "--bundle", str(path), "--out", str(tmp_path / "out")]) == 0
    assert seen["key"] == key
    events = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert events[-1]["event"] == "done" and events[-1]["metrics"] == {"steps": 3}
    assert key.hex() not in "".join(p.read_bytes().hex() for p in (tmp_path / "out").rglob("*") if p.is_file())

    monkeypatch.setattr("sys.stdin", io.StringIO(bundle.new_key().hex() + "\n"))
    monkeypatch.undo()
    monkeypatch.setattr("sys.stdin", io.StringIO(bundle.new_key().hex() + "\n"))
    assert run.main(["--target", "cpu", "--bundle", str(path), "--out", str(tmp_path / "o2")]) == 1
    assert "Wrong key" in json.loads(capsys.readouterr().out.splitlines()[-1])["message"]
