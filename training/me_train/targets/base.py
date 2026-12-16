"""Common interface for training targets: local GPU, CPU trial, and (step 8) rented GPUs."""

from __future__ import annotations

import json
from pathlib import Path

from me_train import bundle, data
from me_train import config as cfgmod
from me_train.events import emit
from me_train.privacy import private_tempdir


class TargetUnavailable(RuntimeError):
    pass


class Target:
    name = "base"
    label = ""
    sends_data_off_machine = False

    def check(self, model: dict, hw) -> str | None:
        """None if this target can train `model` on `hw`, else the reason it can't."""
        raise NotImplementedError

    def prepare_config(self, cfg: dict) -> dict:
        return cfg

    def run(self, bundle_blob: bytes, key: bytes, out_dir: Path, *, resume: bool = False, cache_dir: Path) -> dict:
        """Decrypt into a private temp dir (wiped afterwards) and train in this process."""
        from me_train import hardware

        files = bundle.open_(bundle_blob, key)
        manifest = json.loads(files["manifest.json"])
        model = manifest["base_model"]
        reason = self.check(model, hardware.detect())
        if reason:
            raise TargetUnavailable(reason)
        cfg = self.prepare_config(cfgmod.load(text=files["train_config.yaml"].decode()))
        user = manifest.get("user_name")
        train_rows = data.load_jsonl(files["train.jsonl"].decode(), user)
        eval_rows = data.load_jsonl(files["eval.jsonl"].decode(), user)
        del files
        from me_train import base_model, train

        with private_tempdir():
            emit("status", message=f"Getting base model {model['name']}")
            model_dir = base_model.fetch(model, cache_dir)
            emit("status", message="Training")
            return train.train(
                model_dir=model_dir,
                train_rows=train_rows,
                eval_rows=eval_rows,
                cfg=cfg,
                out_dir=out_dir,
                cpu=self.name == "cpu",
                resume=resume,
            )
