"""Start, follow, cancel and resume training runs (Phase 4 spec sections 4-5).

The app builds an encrypted bundle (.metrain) from the approved examples that may be
trained on, writes it into a private run folder (~/.memory-engine/runs/<id>/, 0700) and
starts the training process from the separate training environment. The bundle key goes
to that process over a pipe (stdin) and is never written next to the bundle. The process
prints progress as JSON lines; a reader thread appends them to the run's events file,
and the API turns them into the run's status, loss curve and ETA.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
from collections import Counter
from pathlib import Path
from typing import Any

from app.dataset import snapshot as snap
from app.models_registry import catalogue, readiness

ACTIVE = ("queued", "running")
LOCAL_TARGETS = ("local", "cpu")
CPU_TRIAL_MIN_TRAIN, CPU_TRIAL_MIN_EVAL = 10, 1


class TrainingError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def runs_dir(home: Path) -> Path:
    return home / "runs"


def training_python() -> Path:
    return Path(os.environ.get("MEMORY_ENGINE_TRAINING_PYTHON", catalogue.TRAINING_DIR / ".venv" / "bin" / "python"))


def command(target: str, bundle_path: Path, out_dir: Path, resume: bool) -> list[str]:
    cmd = [str(training_python()), "-m", "me_train.run", "--target", target]
    cmd += ["--bundle", str(bundle_path), "--out", str(out_dir)]
    return cmd + (["--resume"] if resume else [])


# ---- bundle -----------------------------------------------------------------------
def _line(messages: list[dict]) -> str:
    return json.dumps(
        {"messages": [{"role": m["role"], "content": m["content"]} for m in messages]}, ensure_ascii=False
    )


def _weight(row: dict, weights: dict) -> int:
    w = 1
    if row["edited"]:
        w = max(w, int(weights.get("edited", 2)))
    if row["type"] == "correction" or row["source_kind"] == "correction":
        w = max(w, int(weights.get("correction", 2)))
    return w


def _snapshot_id(store) -> int:
    """Freeze the approved examples (reproducibility), or reuse the last snapshot if unchanged."""
    try:
        return int(snap.freeze(store, note="training")["id"])
    except snap.ExportError as exc:
        if str(exc).startswith("Nothing changed"):
            last = store.one("SELECT id FROM dataset_snapshots ORDER BY id DESC LIMIT 1")
            if last:
                return int(last["id"])
        raise TrainingError(str(exc)) from exc


def build_files(store, model: dict, overrides: dict | None, now: str) -> tuple[dict[str, bytes], dict, dict]:
    """train.jsonl / eval.jsonl / manifest.json / train_config.yaml for one run."""
    catalogue.training_package()
    import yaml
    from me_train import config as cfgmod

    try:
        cfg = cfgmod.with_overrides(cfgmod.load(), overrides)
    except cfgmod.ConfigError as exc:
        raise TrainingError(str(exc), 400) from exc
    rows = readiness.training_rows(store)
    snap.pii_check(rows)  # never train on a secret
    sid = _snapshot_id(store)
    train, evals = [], []
    for r in rows:
        line = _line(json.loads(r["messages_json"]))
        if r["split"] == "eval":
            evals.append(line)
        else:
            train.extend([line] * _weight(r, cfg["weights"]))
    st = store.get_settings()
    snap_row = store.one("SELECT version FROM dataset_snapshots WHERE id=?", (sid,))
    manifest = {
        "created_at": now,
        "snapshot_id": sid,
        "snapshot_version": snap_row["version"] if snap_row else None,
        "base_model": {k: v for k, v in model.items() if not isinstance(v, dict)},
        "user_name": st.get("user_name") or None,
        "counts": {
            "train_examples": sum(1 for r in rows if r["split"] != "eval"),
            "train_lines": len(train),
            "eval_examples": len(evals),
            "by_language": dict(Counter(r["language"] for r in rows)),
        },
        "claude_examples_included": bool(st.get("train_include_claude_examples", False)),
        "excluded_claude": 0
        if st.get("train_include_claude_examples")
        else sum(
            1
            for r in store.q("SELECT generator FROM training_examples WHERE status='approved'")
            if r["generator"] == "claude"
        ),
        "weights": cfg["weights"],
        "eval_never_in_train": True,
    }
    files = {
        "train.jsonl": ("\n".join(train) + "\n").encode(),
        "eval.jsonl": ("\n".join(evals) + "\n" if evals else "").encode(),
        "manifest.json": json.dumps(manifest, ensure_ascii=False, indent=1).encode(),
        "train_config.yaml": yaml.safe_dump(cfg, sort_keys=False).encode(),
    }
    return files, manifest, cfg


# ---- process management -----------------------------------------------------------
class RunManager:
    """Training processes by run id. One run at a time."""

    def __init__(self) -> None:
        self._procs: dict[int, subprocess.Popen] = {}
        self._lock = threading.Lock()

    def start(self, run_id: int, run_dir: Path, cmd: list[str], key: bytes, cwd: Path) -> None:
        with self._lock:
            if any(p.poll() is None for p in self._procs.values()):
                raise TrainingError("A training run is already in progress.")
            env = {**os.environ, "PYTHONUNBUFFERED": "1"}
            proc = subprocess.Popen(  # noqa: S603 (fixed argv, no shell)
                cmd,
                cwd=str(cwd),
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL if os.environ.get("ME_TRAINING_QUIET") else None,
                text=True,
                env=env,
                start_new_session=True,
            )
            assert proc.stdin is not None
            proc.stdin.write(key.hex() + "\n")  # the key goes over a pipe, never to disk
            proc.stdin.close()
            self._procs[run_id] = proc
        threading.Thread(target=self._read, args=(run_id, proc, run_dir), daemon=True).start()

    def _read(self, run_id: int, proc: subprocess.Popen, run_dir: Path) -> None:
        events = run_dir / "events.jsonl"
        assert proc.stdout is not None
        with events.open("a", encoding="utf-8") as fh:
            for line in proc.stdout:
                line = line.strip()
                if line.startswith("{"):
                    fh.write(line + "\n")
                    fh.flush()
            code = proc.wait()
            fh.write(json.dumps({"event": "exit", "code": code}) + "\n")

    def running(self, run_id: int) -> bool:
        p = self._procs.get(run_id)
        return bool(p and p.poll() is None)

    def cancel(self, run_id: int) -> bool:
        p = self._procs.get(run_id)
        if p and p.poll() is None:
            p.terminate()
            try:
                p.wait(timeout=20)
            except subprocess.TimeoutExpired:
                p.kill()
            return True
        return False

    def wait(self, run_id: int, timeout: float = 30) -> None:
        p = self._procs.get(run_id)
        if p:
            p.wait(timeout=timeout)


MANAGER = RunManager()


def read_events(run_dir: Path) -> list[dict]:
    try:
        lines = (run_dir / "events.jsonl").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    out = []
    for line in lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return out


def summarize(events: list[dict]) -> dict[str, Any]:
    """Status, progress, loss points and ETA from the event stream (numbers only)."""
    loss: list[dict] = []
    s: dict[str, Any] = {"status": "running", "progress": 0.0, "eta_s": None, "message": None, "metrics": None}
    for e in events:
        kind = e.get("event")
        if kind == "status":
            s["message"] = e.get("message")
        elif kind == "progress":
            step, total = e.get("step") or 0, e.get("max_steps") or 0
            if total:
                s["progress"] = round(min(1.0, step / total), 4)
            s["eta_s"] = e.get("eta_s")
            point = {"step": step}
            if e.get("loss") is not None:
                point["loss"] = e["loss"]
            if e.get("eval_loss") is not None:
                point["eval_loss"] = e["eval_loss"]
            if len(point) > 1:
                loss.append(point)
        elif kind == "done":
            s.update(status="done", progress=1.0, eta_s=0, metrics=e.get("metrics"), adapter_dir=e.get("adapter_dir"))
        elif kind == "error":
            s.update(status="failed", message=e.get("message"))
        elif kind == "resume":
            s.update(status="running", message="Resuming from the last checkpoint", eta_s=None)
        elif kind == "exit" and s["status"] == "running":
            s.update(status="failed", message=s["message"] or f"Training stopped (exit code {e.get('code')}).")
    s["loss"] = loss
    return s


# ---- API-facing operations ---------------------------------------------------------
def start(store, home: Path, *, base_model: str, target: str, accept_license: bool, overrides: dict | None) -> dict:
    from app.db.store import now_iso

    model = catalogue.get_model(base_model, include_hidden=bool(os.environ.get("MEMORY_ENGINE_ALLOW_HIDDEN_MODELS")))
    if not model:
        raise TrainingError(f"Unknown base model {base_model!r}.", 400)
    if not accept_license:
        raise TrainingError(f"Please accept the {model['license']} first.", 400)
    if target not in LOCAL_TARGETS:
        raise TrainingError("Rented GPUs come in a later step. Use your GPU or the CPU trial.", 400)
    if store.one("SELECT id FROM training_runs WHERE status IN ('queued','running')"):
        raise TrainingError("A training run is already in progress.")
    catalogue.training_package()
    from me_train import targets

    reason = targets.get(target).check(model, catalogue.hardware(refresh=True))
    if reason:
        raise TrainingError(reason)
    ready = readiness.compute(store)
    if target == "cpu":
        if ready["counts"]["train"] < CPU_TRIAL_MIN_TRAIN or ready["counts"]["eval"] < CPU_TRIAL_MIN_EVAL:
            raise TrainingError("Approve a few more examples first (10 for training, 1 held out).")
    elif ready["verdict"]["level"] == readiness.RED:
        raise TrainingError(ready["verdict"]["text"])
    if not training_python().exists():
        raise TrainingError("The training environment is not installed yet. Run: make training-setup")

    now = now_iso()
    files, manifest, cfg = build_files(store, model, overrides, now)
    catalogue.training_package()
    from me_train import bundle

    key = bundle.new_key()
    blob = bundle.make(files, key, meta={"base_model": model["id"], "target": target})
    run_id = store.x(
        "INSERT INTO training_runs (base_model, snapshot_id, target, status, config_json, manifest_json, bundle_key, "
        "started_at) VALUES (?,?,?,?,?,?,?,?)",
        (
            model["id"],
            manifest["snapshot_id"],
            target,
            "running",
            json.dumps(cfg),
            json.dumps({k: v for k, v in manifest.items() if k != "user_name"}),
            key.hex(),  # in the encrypted database only, for resuming
            now,
        ),
    )
    run_dir = runs_dir(home) / str(run_id)
    bundle.write_private(run_dir / "bundle.metrain", blob)
    os.chmod(run_dir, 0o700)
    os.chmod(runs_dir(home), 0o700)
    store.audit("model.train.start", f"run:{run_id}", {"base_model": model["id"], "target": target})
    try:
        MANAGER.start(
            run_id,
            run_dir,
            command(target, run_dir / "bundle.metrain", run_dir / "out", False),
            key,
            catalogue.TRAINING_DIR,
        )
    except (TrainingError, OSError) as exc:
        store.x(
            "UPDATE training_runs SET status='failed', message=?, finished_at=? WHERE id=?",
            (str(exc), now_iso(), run_id),
        )
        raise TrainingError(str(exc)) from exc
    return get(store, home, run_id) or {}


def _next_version(store) -> str:
    from app.db.store import today_local

    n = (store.one("SELECT COUNT(*) c FROM models") or {"c": 0})["c"] + 1
    return f"{today_local()}-v{n}"


def sync(store, home: Path, run_id: int) -> dict | None:
    """Bring the run row up to date from its events; register the model when done."""
    from app.db.store import now_iso

    row = store.one("SELECT * FROM training_runs WHERE id=?", (run_id,))
    if not row:
        return None
    if row["status"] not in ACTIVE:
        return dict(row)
    run_dir = runs_dir(home) / str(run_id)
    s = summarize(read_events(run_dir))
    if s["status"] == "running" and not MANAGER.running(run_id) and not (run_dir / "events.jsonl").exists():
        s.update(status="failed", message="The training process is not running (was the app restarted?). Resume it.")
    fields: dict[str, Any] = {
        "progress": s["progress"],
        "loss_json": json.dumps(s["loss"][-2000:]),
        "eta_s": s["eta_s"],
        "message": s["message"],
        "status": s["status"],
    }
    if s["status"] in ("done", "failed"):
        fields["finished_at"] = now_iso()
    if s["status"] == "done" and not row["model_id"]:
        version = _next_version(store)
        target = "cpu" if row["target"] == "cpu" else "local" if row["target"] == "local" else "rented"
        mid = store.x(
            "INSERT INTO models (version, base_model, snapshot_id, target, metrics_json, status, created_at) "
            "VALUES (?,?,?,?,?, 'trained', ?)",
            (version, row["base_model"], row["snapshot_id"], target, json.dumps(s["metrics"] or {}), now_iso()),
        )
        fields["model_id"] = mid
        store.audit("model.train.done", f"model:{mid}", {"version": version, "run": run_id})
    sets = ", ".join(f"{k}=?" for k in fields)
    store.x(f"UPDATE training_runs SET {sets} WHERE id=?", (*fields.values(), run_id))  # noqa: S608 (fixed keys)
    return dict(store.one("SELECT * FROM training_runs WHERE id=?", (run_id,)) or {})


def view(row: dict) -> dict:
    out = {k: v for k, v in row.items() if k not in ("bundle_key", "config_json", "manifest_json", "loss_json")}
    out["loss"] = json.loads(row.get("loss_json") or "[]")
    out["config"] = json.loads(row.get("config_json") or "{}")
    manifest = json.loads(row.get("manifest_json") or "{}")
    out["counts"] = manifest.get("counts", {})
    out["excluded_claude"] = manifest.get("excluded_claude", 0)
    out["cpu_trial"] = row.get("target") == "cpu"
    return out


def get(store, home: Path, run_id: int) -> dict | None:
    row = sync(store, home, run_id)
    return view(row) if row else None


def list_runs(store, home: Path) -> list[dict]:
    rows = store.q("SELECT id FROM training_runs ORDER BY id DESC LIMIT 50")
    return [v for v in (get(store, home, r["id"]) for r in rows) if v]


def cancel(store, home: Path, run_id: int) -> dict:
    from app.db.store import now_iso

    row = sync(store, home, run_id)
    if not row:
        raise TrainingError("No such run.", 404)
    if row["status"] not in ACTIVE:
        raise TrainingError("This run is not in progress.")
    MANAGER.cancel(run_id)
    store.x(
        "UPDATE training_runs SET status='cancelled', message=?, finished_at=?, eta_s=NULL WHERE id=?",
        ("Cancelled. You can resume from the last checkpoint.", now_iso(), run_id),
    )
    store.audit("model.train.cancel", f"run:{run_id}")
    return view(dict(store.one("SELECT * FROM training_runs WHERE id=?", (run_id,)) or {}))


def resume(store, home: Path, run_id: int) -> dict:
    row = sync(store, home, run_id)
    if not row:
        raise TrainingError("No such run.", 404)
    if row["status"] not in ("failed", "cancelled"):
        raise TrainingError("Only a stopped or failed run can be resumed.")
    if store.one("SELECT id FROM training_runs WHERE status IN ('queued','running')"):
        raise TrainingError("A training run is already in progress.")
    run_dir = runs_dir(home) / str(run_id)
    bundle_path = run_dir / "bundle.metrain"
    if not bundle_path.exists() or not row["bundle_key"]:
        raise TrainingError("This run's files are gone; start a new run.")
    with (run_dir / "events.jsonl").open("a", encoding="utf-8") as fh:
        fh.write(json.dumps({"event": "resume"}) + "\n")
    store.x("UPDATE training_runs SET status='running', message=?, finished_at=NULL WHERE id=?", ("Resuming", run_id))
    store.audit("model.train.resume", f"run:{run_id}")
    MANAGER.start(
        run_id,
        run_dir,
        command(row["target"], bundle_path, run_dir / "out", True),
        bytes.fromhex(row["bundle_key"]),
        catalogue.TRAINING_DIR,
    )
    return get(store, home, run_id) or {}


def python_info() -> dict:
    p = training_python()
    return {"installed": p.exists(), "python": str(p), "backend_python": sys.executable}
