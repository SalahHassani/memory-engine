"""Parse an upload in a separate process with resource limits (Phase 2 spec section 9).

The parser runs in a fresh, isolated Python interpreter (`python -I`: no user site
packages, no environment variables, no current directory on the import path). It holds no
keys and no database, gets capped memory and CPU time, and is killed after a time-out.
Data goes in and comes out as plain bytes/JSON (never pickle), so even a compromised
parser can't hand the app code to run. Parsers use only the standard library and never
execute content or fetch links.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from app.dataset.importers import Files, ImportFormatError

MEMORY_LIMIT = 2 * 1024 * 1024 * 1024
CPU_SECONDS = 240
WALL_SECONDS = 300
BACKEND_ROOT = str(Path(__file__).resolve().parents[3])

CHILD = (
    "import sys; sys.path.insert(0, sys.argv[1]); from app.dataset.importers.sandbox import child_main; child_main()"
)


def child_main() -> None:
    try:
        import resource

        for res, val in ((resource.RLIMIT_AS, MEMORY_LIMIT), (resource.RLIMIT_CPU, CPU_SECONDS)):
            try:
                resource.setrlimit(res, (val, val))
            except (ValueError, OSError):
                pass  # not supported on this OS
    except ImportError:
        pass
    from app.dataset.importers import parse

    stdin = sys.stdin.buffer
    header = json.loads(stdin.readline())
    files = [(name, stdin.read(size)) for name, size in header["files"]]
    try:
        out: dict[str, Any] = {"status": "ok", "payload": parse(header["source"], files, header.get("owner_name"))}
    except ImportFormatError as exc:
        out = {"status": "format", "payload": str(exc)}
    except MemoryError:
        out = {"status": "error", "payload": "The file is too large to parse."}
    except Exception as exc:  # noqa: BLE001
        out = {"status": "error", "payload": f"Could not read the file ({exc.__class__.__name__})."}
    sys.stdout.write(json.dumps(out))
    sys.stdout.flush()


def parse_isolated(
    source: str, files: Files, owner_name: str | None = None, timeout: float = WALL_SECONDS
) -> dict[str, Any]:
    header = {"source": source, "owner_name": owner_name, "files": [[n, len(d)] for n, d in files]}
    stdin = json.dumps(header).encode() + b"\n" + b"".join(d for _, d in files)
    try:
        proc = subprocess.run(
            [sys.executable, "-I", "-c", CHILD, BACKEND_ROOT],
            input=stdin,
            capture_output=True,
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise ImportFormatError("Reading the file took too long and was stopped.") from exc
    try:
        out = json.loads(proc.stdout)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ImportFormatError("The file could not be read (the parser stopped).") from exc
    if out.get("status") != "ok":
        raise ImportFormatError(str(out.get("payload")))
    return out["payload"]
