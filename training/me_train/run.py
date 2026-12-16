"""Entry point the app starts for a training run:

    python -m me_train.run --target local|cpu --bundle run/bundle.metrain --out run/out [--resume]

The bundle key arrives on stdin (hex, one line) and is kept only in memory. Progress is
printed as JSON lines (see events.py). Exit code 0 on success.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from me_train import config as cfgmod

cfgmod.apply_no_telemetry()  # before any ML import

from me_train import bundle, targets
from me_train.events import emit


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", required=True, choices=sorted(targets.TARGETS))
    ap.add_argument("--bundle", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument(
        "--cache",
        type=Path,
        default=Path(os.environ.get("ME_BASE_MODEL_CACHE", Path.home() / ".cache/memory-engine/base-models")),
    )
    a = ap.parse_args(argv)
    key = bytes.fromhex(sys.stdin.readline().strip())
    a.out.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        metrics = targets.get(a.target).run(a.bundle.read_bytes(), key, a.out, resume=a.resume, cache_dir=a.cache)
    except (targets.TargetUnavailable, bundle.BundleError, cfgmod.ConfigError) as exc:
        emit("error", message=str(exc)[:300])
        return 1
    except Exception as exc:  # noqa: BLE001 - library errors can quote training text: name only
        emit("error", message=f"Training failed ({type(exc).__name__}). See the terminal for details.")
        print(repr(exc)[:2000], file=sys.stderr)
        return 1
    finally:
        key = b"\0" * len(key)
    emit("done", adapter_dir=str(a.out / "adapter"), metrics=metrics)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
