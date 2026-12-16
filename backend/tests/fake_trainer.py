"""Stand-in for `python -m me_train.run` in tests: same CLI, same events, no ML.

FAKE_TRAIN_MODE: ok (default) | fail | slow. Writes what it saw to out/seen.json."""

import json
import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[2] / "training"))
from me_train import bundle  # noqa: E402
from me_train.events import emit  # noqa: E402


def main(argv):
    rest = [a for a in argv if a != "--resume"]
    args = dict(zip(rest[1::2], rest[2::2], strict=False))
    key = bytes.fromhex(sys.stdin.readline().strip())
    files = bundle.open_(Path(args["--bundle"]).read_bytes(), key)
    out = Path(args["--out"])
    out.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(files["manifest.json"])
    (out / "seen.json").write_text(
        json.dumps({"files": sorted(files), "target": args["--target"], "resume": "--resume" in argv,
                    "train_lines": files["train.jsonl"].decode().count("\n"), "manifest": manifest})
    )  # fmt: skip
    mode = os.environ.get("FAKE_TRAIN_MODE", "ok")
    emit("status", message="Training with fake")
    for step in range(1, 6):
        emit("progress", step=step, max_steps=5, loss=2.0 / step, eval_loss=2.2 / step if step % 2 == 0 else None,
             epoch=step / 5, eta_s=5 - step)  # fmt: skip
        if mode == "slow":
            time.sleep(1)
        if mode == "fail" and step == 3:
            emit("error", message="CUDA out of memory")
            return 1
    (out / "adapter").mkdir(exist_ok=True)
    (out / "adapter" / "adapter_model.safetensors").write_bytes(b"fake")
    emit("done", adapter_dir=str(out / "adapter"), metrics={"steps": 5, "train_loss": 0.4, "best_eval_loss": 0.44})
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
