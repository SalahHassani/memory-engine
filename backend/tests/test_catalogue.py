"""Base model catalogue + hardware detection (Phase 4 step 3)."""

import re

import pytest

from app.dataset import synthetic
from app.models_registry import catalogue

hw = catalogue.hardware_module()


def test_catalogue_is_valid_and_pinned():
    data = catalogue.load()
    assert data["default"] == "qwen3-8b"
    for m in data["models"]:
        assert re.fullmatch(r"[0-9a-f]{40}", m["revision"]), m["id"]  # pinned commit
        assert m["license"] and m["license_note"] and m["license_url"].startswith("https://")
        assert m["vram_train_gb"] > 0 and m["ram_run_gb"] > 0
        if m["gated"]:
            assert "own account" in m["license_note"]
    assert {"qwen3-8b", "llama3.1-8b", "gemma3-4b", "gemma3-12b", "qwen3-1.7b", "qwen3-4b"} <= {
        m["id"] for m in data["models"]
    }


def test_catalogue_rejects_bad_files(tmp_path):
    bad = tmp_path / "m.yaml"
    bad.write_text("default: x\nmodels:\n  - {id: a, template: chatml}\ntemplates: {chatml: {}}\n")
    with pytest.raises(ValueError):
        catalogue.load(bad)


def test_parse_hardware():
    gpus = hw.parse_nvidia_smi("NVIDIA GeForce RTX 4070, 12282\nNVIDIA RTX A2000, 6138\n")
    assert [g.vram_gb for g in gpus] == [12.0, 6.0]
    assert hw.parse_meminfo("MemTotal:       32768000 kB\nMemFree: 1 kB\n") == 31.2
    found = hw.detect(run=lambda cmd: "NVIDIA GeForce RTX 3090, 24576\n", disk_path=None)
    assert found.best_vram_gb == 24.0 and found.ram_gb > 0
    assert hw.detect(run=lambda cmd: None).gpus == []


def test_assess_run_and_train_marks():
    m8 = catalogue.get_model("qwen3-8b")
    m17 = catalogue.get_model("qwen3-1.7b")
    laptop = hw.Hardware(gpus=[], ram_gb=16, cpus=8)
    a = hw.assess(m8, laptop)
    assert a["can_run"] and not a["can_train_local"] and "rented GPU" in a["train_reason"]
    assert hw.assess(m17, laptop)["can_cpu_trial"]
    small = hw.Hardware(gpus=[hw.Gpu("RTX 3060 Ti", 8.0)], ram_gb=8)
    assert (
        not hw.assess(m8, small)["can_train_local"]
        and hw.assess(catalogue.get_model("qwen3-4b"), small)["can_train_local"]
    )
    assert not hw.assess(m8, hw.Hardware(ram_gb=4))["can_run"]
    big = hw.Hardware(gpus=[hw.Gpu("RTX 4090", 24.0)], ram_gb=64)
    assert hw.assess(m8, big)["can_train_local"]


def test_recommend_falls_back_to_what_runs():
    models = catalogue.load()["models"]
    assert hw.recommend(models, hw.Hardware(ram_gb=32), "qwen3-8b") == "qwen3-8b"
    assert hw.recommend(models, hw.Hardware(ram_gb=6), "qwen3-8b") == "qwen3-4b"
    assert hw.recommend(models, hw.Hardware(ram_gb=1), "qwen3-8b") == "qwen3-0.6b"


def test_catalogue_api(unlocked):
    client, state, _ = unlocked
    synthetic.seed_store(state.session.store, 300)
    r = client.get("/api/models/catalogue").json()
    ids = [m["id"] for m in r["models"]]
    assert "smollm2-135m" not in ids  # CI-only model is hidden
    m = next(m for m in r["models"] if m["id"] == "qwen3-8b")
    assert {"can_run", "can_train_local", "license_note", "estimate"} <= set(m)
    small = next(m for m in r["models"] if m["id"] == "qwen3-1.7b")
    assert small["estimate"]["local_gpu"]["minutes"] <= m["estimate"]["local_gpu"]["minutes"]
    assert "ram_gb" in r["hardware"] and r["recommended"] in ids
