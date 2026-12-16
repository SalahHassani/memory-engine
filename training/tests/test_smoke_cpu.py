"""CPU smoke test (Phase 4 spec section 11): fine-tune a tiny model (SmolLM2 135M) on the
synthetic "Alex Beispiel" dataset for a few steps through the real pipeline.

Slow and downloads ~270 MB, so it only runs with ME_SMOKE=1 (CI: nightly and on PRs that
touch training/). It cannot run in the cloud build sandbox (Hugging Face is blocked there).
Packaging and answering one prompt are added with step 5.
"""

import json
import os

import pytest
import yaml

from me_train import bundle, config, targets
from tests.conftest import load_synthetic

pytestmark = [
    pytest.mark.smoke,
    pytest.mark.skipif(os.environ.get("ME_SMOKE") != "1", reason="set ME_SMOKE=1 (slow, downloads a tiny model)"),
]


def _catalogue_model(model_id: str) -> dict:
    data = yaml.safe_load((config.DEFAULT_PATH.parent / "models.yaml").read_text())
    return next(m for m in data["models"] if m["id"] == model_id)


def make_bundle(tmp_path, n=200):
    syn = load_synthetic()
    syn.write_jsonl(tmp_path / "ds", syn.examples(n))
    cfg = config.load()
    cfg["lora"]["target_modules"] = ["q_proj", "v_proj"]
    cfg["cpu_trial"]["max_steps"] = 8
    cfg["cpu_trial"]["eval_every_steps"] = 4
    files = {
        "train.jsonl": (tmp_path / "ds" / "train.jsonl").read_bytes(),
        "eval.jsonl": (tmp_path / "ds" / "eval.jsonl").read_bytes(),
        "manifest.json": json.dumps(
            {"base_model": _catalogue_model("smollm2-135m"), "user_name": "Alex Beispiel"}
        ).encode(),
        "train_config.yaml": yaml.safe_dump(cfg).encode(),
    }
    key = bundle.new_key()
    return bundle.make(files, key), key


def test_cpu_trial_trains_tiny_model(tmp_path):
    blob, key = make_bundle(tmp_path)
    out = tmp_path / "out"
    metrics = targets.get("cpu").run(blob, key, out, cache_dir=tmp_path / "cache")
    assert metrics["steps"] == 8 and metrics["cpu"] is True
    assert (out / "adapter" / "adapter_model.safetensors").exists()
    assert metrics["best_eval_loss"] is not None
