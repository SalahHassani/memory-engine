"""Parse an upload in a separate process with resource limits (Phase 2 spec section 9):
a fresh interpreter (spawn) that holds no keys and no database, with capped memory and
CPU time, killed if it takes too long. Parsers use only the standard library and never
execute content or fetch links."""

from __future__ import annotations

import multiprocessing as mp
from typing import Any

from app.dataset.importers import Files, ImportFormatError, parse

MEMORY_LIMIT = 2 * 1024 * 1024 * 1024
CPU_SECONDS = 240
WALL_SECONDS = 300


def _child(conn, source: str, files: Files, owner_name: str | None) -> None:
    try:
        import resource

        for res, val in ((resource.RLIMIT_AS, MEMORY_LIMIT), (resource.RLIMIT_CPU, CPU_SECONDS)):
            try:
                resource.setrlimit(res, (val, val))
            except (ValueError, OSError):
                pass  # not supported on this OS
    except ImportError:
        pass
    try:
        conn.send(("ok", parse(source, files, owner_name)))
    except ImportFormatError as exc:
        conn.send(("format", str(exc)))
    except MemoryError:
        conn.send(("error", "The file is too large to parse."))
    except Exception as exc:  # noqa: BLE001
        conn.send(("error", f"Could not read the file ({exc.__class__.__name__})."))
    finally:
        conn.close()


def parse_isolated(
    source: str, files: Files, owner_name: str | None = None, timeout: float = WALL_SECONDS
) -> dict[str, Any]:
    ctx = mp.get_context("spawn")
    recv, send = ctx.Pipe(duplex=False)
    proc = ctx.Process(target=_child, args=(send, source, files, owner_name), daemon=True)
    proc.start()
    send.close()
    try:
        if not recv.poll(timeout):
            raise ImportFormatError("Reading the file took too long and was stopped.")
        status, payload = recv.recv()
    except EOFError as exc:
        raise ImportFormatError("The file could not be read (the parser stopped).") from exc
    finally:
        recv.close()
        if proc.is_alive():
            proc.kill()
        proc.join(5)
    if status != "ok":
        raise ImportFormatError(payload)
    return payload
