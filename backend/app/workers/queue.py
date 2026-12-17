"""Background job queue (Phase 2 spec section 8.9 + 11): transcription, embeddings,
fact extraction, imports and example generation run here, so no request waits on a
slow local model and the UI never freezes.

Jobs live in the encrypted `jobs` table, so they survive a lock or a crash: anything
that was 'running' when the app stopped is queued again on the next unlock. One worker
thread per unlocked session runs jobs one at a time (local models are CPU-heavy;
running two at once would only make both slower).

Modes:
- "thread": the real app; a daemon thread picks up jobs.
- "inline": run each job right away in the caller's thread (used by most tests, so
  they stay deterministic).
- "manual": jobs wait until `run_pending()` is called (tests for progress/cancel).
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable
from typing import Any

log = logging.getLogger(__name__)

KINDS = (
    "batch_poll",
    "transcribe",
    "embed",
    "extract",
    "import",
    "generate",
    "twin_test",
    "inbox",
    "describe_photo",
    "split_walk",
    "opinion_cards",
    "practice_scenarios",
    "tag_entries",
    "index_files",
)
ACTIVE = ("queued", "running")


# OCR + embeddings (file index), entry embeddings, example generation, batch collection.
HEAVY_KINDS = frozenset({"index_files", "embed", "generate", "batch_poll"})


class JobCancelled(Exception):
    """Raised inside a handler (via ctx.check_cancelled) when the user cancelled the job."""


class JobContext:
    """Handed to each handler: report progress and check for cancellation."""

    def __init__(self, queue: JobQueue, job_id: int):
        self.queue = queue
        self.job_id = job_id

    def progress(self, fraction: float, note: str | None = None) -> None:
        self.queue.store.x(
            "UPDATE jobs SET progress=?, note=COALESCE(?, note) WHERE id=?",
            (max(0.0, min(1.0, float(fraction))), note, self.job_id),
        )
        self.check_cancelled()

    def cancelled(self) -> bool:
        r = self.queue.store.one("SELECT cancel_requested FROM jobs WHERE id=?", (self.job_id,))
        return bool(r and r["cancel_requested"])

    def check_cancelled(self) -> None:
        if self.cancelled():
            raise JobCancelled()


Handler = Callable[[Any, dict, JobContext], Any]


class JobQueue:
    def __init__(self, store, mode: str = "thread"):
        if mode not in ("thread", "inline", "manual"):
            raise ValueError(mode)
        self.store = store
        self.mode = mode
        self.handlers: dict[str, Handler] = {}
        self.session: Any = None  # the Unlocked session, set by bind()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._run_lock = threading.RLock()  # re-entrant: inline jobs may enqueue jobs

    # ---- setup ---------------------------------------------------------------
    def register(self, kind: str, handler: Handler) -> None:
        if kind not in KINDS:
            raise ValueError(f"unknown job kind {kind!r}")
        self.handlers[kind] = handler

    def bind(self, session) -> None:
        self.session = session

    def start(self) -> None:
        # Jobs interrupted by a lock or crash run again.
        self.store.x("UPDATE jobs SET status='queued', started_at=NULL WHERE status='running'")
        if self.mode == "thread" and not self._thread:
            self._stop.clear()
            self._thread = threading.Thread(target=self._loop, name="me-worker", daemon=True)
            self._thread.start()
            self._wake.set()

    def stop(self, timeout: float = 5.0) -> None:
        """Called on lock. The running job finishes its current step or is retried next unlock."""
        self._stop.set()
        self._wake.set()
        t, self._thread = self._thread, None
        if t and t is not threading.current_thread():
            t.join(timeout)

    # ---- API -------------------------------------------------------------------
    def enqueue(self, kind: str, payload: dict | None = None, *, dedupe: bool = False) -> int:
        if kind not in self.handlers:
            raise ValueError(f"no handler for job kind {kind!r}")
        body = json.dumps(payload or {}, sort_keys=True)
        if dedupe:
            existing = self.store.one(
                "SELECT id FROM jobs WHERE kind=? AND payload=? AND status IN ('queued','running')", (kind, body)
            )
            if existing:
                return int(existing["id"])
        from app.db.store import now_iso

        jid = self.store.x(
            "INSERT INTO jobs (kind, payload, status, created_at) VALUES (?,?,'queued',?)", (kind, body, now_iso())
        )
        if self.mode == "inline":
            if not (kind in HEAVY_KINDS and self.held_on_battery()):
                self._run_one(jid)
        else:
            self._wake.set()
        return jid

    def cancel(self, job_id: int) -> dict | None:
        job = self.get(job_id)
        if not job:
            return None
        if job["status"] == "queued":
            self._finish(job_id, "cancelled")
        elif job["status"] == "running":
            self.store.x("UPDATE jobs SET cancel_requested=1 WHERE id=?", (job_id,))
        return self.get(job_id)

    def get(self, job_id: int) -> dict | None:
        r = self.store.one("SELECT * FROM jobs WHERE id=?", (job_id,))
        return _view(r) if r else None

    def list(self, limit: int = 50, kind: str | None = None) -> list[dict]:
        sql = "SELECT * FROM jobs"
        params: list[Any] = []
        if kind:
            sql += " WHERE kind=?"
            params.append(kind)
        params.append(limit)
        return [_view(r) for r in self.store.q(sql + " ORDER BY id DESC LIMIT ?", params)]

    def pending_count(self) -> int:
        r = self.store.one("SELECT COUNT(*) c FROM jobs WHERE status IN ('queued','running')")
        return int(r["c"]) if r else 0

    def run_pending(self, max_jobs: int = 1000) -> int:
        """Run queued jobs now, in this thread. Returns how many ran."""
        n = 0
        while n < max_jobs:
            job = self._next_job()
            if not job:
                break
            self._run_one(int(job["id"]))
            n += 1
        return n

    # ---- internals -------------------------------------------------------------
    def held_on_battery(self) -> bool:
        """Battery mode (Phase 6 step 7): heavy jobs wait while on battery."""
        from app.resources import on_battery

        try:
            saver = bool(self.store.get_settings().get("battery_saver", True))
        except Exception:
            return False
        return saver and on_battery()

    def _next_job(self):
        if self.held_on_battery():
            marks = ",".join("?" * len(HEAVY_KINDS))
            return self.store.one(
                f"SELECT id FROM jobs WHERE status='queued' AND kind NOT IN ({marks}) ORDER BY id LIMIT 1",
                tuple(sorted(HEAVY_KINDS)),
            )
        return self.store.one("SELECT id FROM jobs WHERE status='queued' ORDER BY id LIMIT 1")

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(timeout=5)
            self._wake.clear()
            while not self._stop.is_set():
                try:
                    job = self._next_job()
                except Exception:  # database closed by lock
                    return
                if not job:
                    break
                self._run_one(int(job["id"]))

    def _run_one(self, job_id: int) -> None:
        from app.db.store import now_iso

        with self._run_lock:
            job = self.store.one("SELECT * FROM jobs WHERE id=?", (job_id,))
            if not job or job["status"] != "queued":
                return
            self.store.x(
                "UPDATE jobs SET status='running', started_at=?, attempts=attempts+1 WHERE id=?", (now_iso(), job_id)
            )
            ctx = JobContext(self, job_id)
            try:
                result = self.handlers[job["kind"]](self.session, json.loads(job["payload"]), ctx)
            except JobCancelled:
                self._finish(job_id, "cancelled")
            except Exception as exc:
                if self._stop.is_set():  # locked mid-job: leave it for the next unlock
                    return
                log.warning("job %s (%s) failed: %s", job_id, job["kind"], exc)
                self._finish(job_id, "failed", error=f"{exc.__class__.__name__}: {exc}"[:500])
            else:
                self._finish(job_id, "done", result=result)

    def _finish(self, job_id: int, status: str, result: Any = None, error: str | None = None) -> None:
        from app.db.store import now_iso

        self.store.x(
            "UPDATE jobs SET status=?, finished_at=?, result=?, error=?, "
            "progress=CASE WHEN ?='done' THEN 1.0 ELSE progress END WHERE id=?",
            (
                status,
                now_iso(),
                json.dumps(result, ensure_ascii=False, default=str) if result is not None else None,
                error,
                status,
                job_id,
            ),
        )


def _view(r: dict) -> dict:
    out = dict(r)
    out["payload"] = json.loads(out["payload"] or "{}")
    out["result"] = json.loads(out["result"]) if out.get("result") else None
    out["cancel_requested"] = bool(out.get("cancel_requested"))
    return out
