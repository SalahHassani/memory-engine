"""FastAPI app. Listens on 127.0.0.1 only; strict CSP; no third-party anything."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from pathlib import Path
from urllib.parse import urlparse

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException

from app.api import (
    auth,
    calendar,
    capture,
    chat,
    collect,
    daily,
    dataset,
    decisions,
    entries,
    files,
    goals,
    imports,
    insights,
    interview,
    jobs,
    memory,
    people,
    quality,
    reminders,
    settings,
    stt,
    tts,
    twin,
    vault,
)
from app.api import guard as guard_api
from app.config import Config, assert_localhost, load_config
from app.memory.embeddings import make_embedder
from app.security.session import AppState
from app.speech.transcribe import WhisperTranscriber

log = logging.getLogger("memory_engine")
LOCAL_HOSTNAMES = {"127.0.0.1", "localhost", "[::1]", "::1"}
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
    "media-src 'self' blob:; connect-src 'self'; font-src 'self'; object-src 'none'; base-uri 'none'; "
    "frame-ancestors 'none'; form-action 'self'"
)
FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"


def _hostname(value: str) -> str:
    return (urlparse(f"//{value}").hostname or "").lower()


def create_app(config: Config | None = None, state: AppState | None = None) -> FastAPI:
    config = config or load_config()
    assert_localhost(config.host)
    if state is None:
        state = AppState(
            config,
            embedder_factory=lambda: make_embedder(config.embedding_model, config.embedding_dim),
            transcriber_factory=lambda: WhisperTranscriber(config.whisper_model),
        )

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI):
        async def autolock_loop():
            while True:
                await asyncio.sleep(30)
                try:
                    if state.autolock_if_idle():
                        log.info("auto-locked after inactivity")
                    if unloaded := state.unload_idle_models():
                        log.info("unloaded idle models: %s", ", ".join(unloaded))
                except Exception:
                    log.exception("autolock check failed")

        async def batch_loop():
            # Phase 6 step 7: look for finished Message Batches every 10 minutes while unlocked.
            from app.dataset.generator import open_batches

            while True:
                await asyncio.sleep(600)
                try:
                    sess = state.session
                    if sess and open_batches(sess.store):
                        sess.jobs.enqueue("batch_poll", {}, dedupe=True)
                except Exception:
                    log.exception("batch check failed")

        async def inbox_loop():
            # Phone files (Syncthing) are sealed into the inbox every few seconds, also while
            # locked. Sealed captures (CLI while the server was down, phone) are opened within
            # a few seconds while the app is unlocked.
            from app.capture import phone
            from app.capture.inbox import pending_files

            while True:
                await asyncio.sleep(5)
                try:
                    if state.initialized:
                        await asyncio.to_thread(phone.scan, config.home)
                except Exception:
                    log.exception("phone inbox scan failed")
                try:
                    s = state.session
                    if s and pending_files(config.home):
                        s.jobs.enqueue("inbox", dedupe=True)
                except Exception:
                    log.exception("inbox check failed")

        async def files_loop():
            # Phase 5: refresh the file index every 10 minutes while unlocked (incremental:
            # unchanged files are skipped by size and modification time).
            while True:
                await asyncio.sleep(600)
                try:
                    s = state.session
                    if s and s.store.one("SELECT 1 FROM watched_folders WHERE index_content=1 LIMIT 1"):
                        s.jobs.enqueue("index_files", dedupe=True)
                except Exception:
                    log.exception("file index refresh failed")

        tasks = [
            asyncio.create_task(autolock_loop()),
            asyncio.create_task(inbox_loop()),
            asyncio.create_task(files_loop()),
            asyncio.create_task(batch_loop()),
        ]
        yield
        for task in tasks:
            task.cancel()
        state.lock()

    app = FastAPI(title="Memory Engine", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.me = state

    @app.middleware("http")
    async def guard(request: Request, call_next):
        # DNS-rebinding / cross-site protection: only local Host and Origin headers.
        if _hostname(request.headers.get("host", "")) not in LOCAL_HOSTNAMES:
            return JSONResponse({"detail": "forbidden host"}, status_code=403)
        origin = request.headers.get("origin")
        if origin and _hostname(urlparse(origin).netloc) not in LOCAL_HOSTNAMES:
            return JSONResponse({"detail": "forbidden origin"}, status_code=403)
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Permissions-Policy"] = "microphone=(self), camera=(), geolocation=()"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        if request.url.path.startswith("/api"):
            response.headers["Cache-Control"] = "no-store"
        return response

    for r in (
        auth,
        calendar,
        collect,
        capture,
        entries,
        memory,
        people,
        quality,
        chat,
        daily,
        settings,
        vault,
        jobs,
        dataset,
        interview,
        imports,
        twin,
        goals,
        decisions,
        reminders,
        tts,
        stt,
        files,
        guard_api,
        insights,
    ):
        app.include_router(r.router)

    if FRONTEND_DIST.exists():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

        # A catch-all GET route would shadow the router's 405 for POST-only APIs.
        @app.exception_handler(404)
        def spa(request: Request, exc: HTTPException):
            path = request.url.path.removeprefix("/")
            if request.method != "GET" or path.split("/", 1)[0] in {"api", "assets"}:
                return JSONResponse({"detail": exc.detail}, status_code=exc.status_code, headers=exc.headers)
            f = (FRONTEND_DIST / path).resolve()
            if path and f.is_file() and FRONTEND_DIST in f.parents:
                return FileResponse(f)
            return FileResponse(FRONTEND_DIST / "index.html")

    return app


class _NoQueryStrings(logging.Filter):
    """The access log goes to the system journal unencrypted: keep search text and other query
    parameters out of it (Phase 6 step 9)."""

    def filter(self, record: logging.LogRecord) -> bool:
        args = record.args
        if isinstance(args, tuple) and len(args) >= 3 and isinstance(args[2], str) and "?" in args[2]:
            record.args = (*args[:2], args[2].split("?", 1)[0], *args[3:])
        return True


def install_log_filters() -> None:
    logging.getLogger("uvicorn.access").addFilter(_NoQueryStrings())


def run() -> None:
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    config = load_config()
    host = assert_localhost(config.host)
    install_log_filters()
    uvicorn.run(
        create_app(config), host=host, port=config.port, log_level="info", server_header=False, proxy_headers=False
    )


if __name__ == "__main__":
    run()
