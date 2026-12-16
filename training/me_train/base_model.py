"""Download a base model at its pinned revision and verify file checksums (spec section 9).

On first download the SHA-256 of every file is recorded next to the cache; later runs
verify against that record, so a changed file in the cache is caught.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as fh:
        while chunk := fh.read(1 << 20):
            h.update(chunk)
    return h.hexdigest()


def checksums(snapshot: Path) -> dict[str, str]:
    return {str(p.relative_to(snapshot)): _sha256(p) for p in sorted(snapshot.rglob("*")) if p.is_file()}


def verify_or_record(snapshot: Path, record: Path) -> None:
    sums = checksums(snapshot)
    if record.exists():
        expected = json.loads(record.read_text())
        bad = sorted(n for n, s in expected.items() if sums.get(n) != s)
        if bad:
            raise RuntimeError(f"Base model files changed since first download: {', '.join(bad[:5])}")
    else:
        record.parent.mkdir(parents=True, exist_ok=True)
        record.write_text(json.dumps(sums, indent=1, sort_keys=True))


def fetch(model: dict, cache_dir: Path) -> Path:
    """snapshot_download at the pinned revision (never uploads anything)."""
    from huggingface_hub import snapshot_download

    path = Path(
        snapshot_download(
            repo_id=model["hf_repo"],
            revision=model["revision"],
            cache_dir=str(cache_dir),
            token=bool(model.get("gated")),  # your own login, only for gated models
            allow_patterns=["*.json", "*.safetensors", "*.model", "*.txt", "*.jinja", "tokenizer*"],
        )
    )
    verify_or_record(path, cache_dir / "checksums" / f"{model['hf_repo'].replace('/', '__')}@{model['revision']}.json")
    return path
