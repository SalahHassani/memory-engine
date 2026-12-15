"""Open an encrypted dataset export: `python -m app.tools.open_export FILE.meexport [OUT_DIR]`.
Asks for your passphrase and writes train.jsonl, eval.jsonl and manifest.json to OUT_DIR
(default: a folder next to the file). Keep the result safe: it is your personal data."""

from __future__ import annotations

import getpass
import io
import sys
import zipfile
from pathlib import Path

from app.dataset.snapshot import ExportError, decrypt_archive

NAMES = ("train.jsonl", "eval.jsonl", "manifest.json")


def main(argv: list[str]) -> int:
    if not argv:
        print(__doc__)
        return 2
    src = Path(argv[0]).expanduser()
    out = Path(argv[1]).expanduser() if len(argv) > 1 else src.with_suffix("")
    try:
        data = decrypt_archive(src.read_bytes(), getpass.getpass("Passphrase: "))
    except (ExportError, OSError) as exc:
        print(f"Could not open the export: {exc}", file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True, mode=0o700)
    with zipfile.ZipFile(io.BytesIO(data)) as zf:
        for name in NAMES:  # only the known files, never paths from the archive
            (out / name).write_bytes(zf.read(name))
            (out / name).chmod(0o600)
    print(f"Written to {out}. This contains your personal data: keep it safe.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
