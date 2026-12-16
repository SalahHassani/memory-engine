"""QLoRA training (Phase 4 spec section 5.3): Unsloth when available on an NVIDIA GPU,
otherwise Hugging Face TRL + PEFT (also used for the CPU trial).

Only my assistant turns are learned (assistant_only_loss), early stopping keeps the best
checkpoint by eval loss, the seed is fixed, and telemetry / Hub upload are always off.
Writes adapter/ (safetensors), metrics.json and train_log.jsonl into out_dir.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from me_train import config as cfgmod
from me_train.events import emit


def _progress_callback(started: float):
    from transformers import TrainerCallback

    class Progress(TrainerCallback):
        def on_log(self, args, state, control, logs=None, **kw):
            logs = logs or {}
            step, total = state.global_step, state.max_steps or 0
            elapsed = time.monotonic() - started
            eta = int(elapsed / step * (total - step)) if step and total else None
            emit(
                "progress",
                step=step,
                max_steps=total,
                loss=logs.get("loss"),
                eval_loss=logs.get("eval_loss"),
                epoch=round(state.epoch or 0, 3),
                eta_s=eta,
            )

    return Progress()


def _load(model_dir: Path, cfg: dict, cpu: bool) -> tuple[Any, Any, Any, str]:
    """Returns (model, tokenizer, peft_config or None, engine name)."""
    import torch

    lora = cfg["lora"]
    t = cfg["train"]
    if not cpu and torch.cuda.is_available():
        try:
            from unsloth import FastLanguageModel  # type: ignore[import-not-found]

            model, tok = FastLanguageModel.from_pretrained(
                model_name=str(model_dir), max_seq_length=int(t["max_seq_length"]), load_in_4bit=bool(t["load_in_4bit"])
            )
            model = FastLanguageModel.get_peft_model(
                model,
                r=int(lora["rank"]),
                lora_alpha=int(lora["alpha"]),
                lora_dropout=float(lora["dropout"]),
                target_modules=list(lora["target_modules"]),
                random_state=int(t["seed"]),
                use_gradient_checkpointing="unsloth",
            )
            return model, tok, None, "unsloth"
        except ImportError:
            pass
    from peft import LoraConfig
    from transformers import AutoModelForCausalLM, AutoTokenizer

    kwargs: dict[str, Any] = {}
    if not cpu and torch.cuda.is_available() and t["load_in_4bit"]:
        from transformers import BitsAndBytesConfig

        kwargs["quantization_config"] = BitsAndBytesConfig(
            load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16
        )
        kwargs["device_map"] = "auto"
    tok = AutoTokenizer.from_pretrained(str(model_dir))
    model = AutoModelForCausalLM.from_pretrained(str(model_dir), **kwargs)
    peft_cfg = LoraConfig(
        r=int(lora["rank"]),
        lora_alpha=int(lora["alpha"]),
        lora_dropout=float(lora["dropout"]),
        target_modules=list(lora["target_modules"]),
        task_type="CAUSAL_LM",
    )
    return model, tok, peft_cfg, "trl+peft"


def train(
    *,
    model_dir: Path,
    train_rows: list[dict],
    eval_rows: list[dict],
    cfg: dict,
    out_dir: Path,
    cpu: bool = False,
    resume: bool = False,
) -> dict:
    cfgmod.apply_no_telemetry()
    from datasets import Dataset
    from transformers import EarlyStoppingCallback, set_seed
    from trl import SFTConfig, SFTTrainer

    set_seed(int(cfg["train"]["seed"]))
    started = time.monotonic()
    model, tok, peft_cfg, engine = _load(model_dir, cfg, cpu)
    emit("status", message=f"Training with {engine}")
    ckpt_dir = out_dir / "checkpoints"
    kw = cfgmod.sft_kwargs(cfg, str(ckpt_dir), has_eval=bool(eval_rows), cpu=cpu)
    callbacks = [_progress_callback(started)]
    if eval_rows:
        callbacks.append(EarlyStoppingCallback(early_stopping_patience=int(cfg["train"]["early_stopping_patience"])))
    trainer = SFTTrainer(
        model=model,
        args=SFTConfig(**kw),
        train_dataset=Dataset.from_list(train_rows),
        eval_dataset=Dataset.from_list(eval_rows) if eval_rows else None,
        processing_class=tok,
        peft_config=peft_cfg,
        callbacks=callbacks,
    )
    has_ckpt = resume and any(ckpt_dir.glob("checkpoint-*"))
    result = trainer.train(resume_from_checkpoint=True if has_ckpt else None)
    adapter = out_dir / "adapter"
    trainer.save_model(str(adapter))
    tok.save_pretrained(str(adapter))
    evals = [h["eval_loss"] for h in trainer.state.log_history if "eval_loss" in h]
    metrics = {
        "engine": engine,
        "steps": trainer.state.global_step,
        "train_loss": round(float(result.training_loss), 4),
        "best_eval_loss": round(min(evals), 4) if evals else None,
        "train_examples": len(train_rows),
        "eval_examples": len(eval_rows),
        "duration_s": int(time.monotonic() - started),
        "cpu": cpu,
    }
    (out_dir / "metrics.json").write_text(json.dumps(metrics, indent=2))
    with (out_dir / "train_log.jsonl").open("w") as fh:
        for h in trainer.state.log_history:  # numbers only
            fh.write(json.dumps({k: v for k, v in h.items() if isinstance(v, int | float)}) + "\n")
    return metrics
