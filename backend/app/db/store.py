"""Data access for the encrypted database. Every change goes through here so it
can be written to the audit log."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

DEFAULT_SETTINGS: dict[str, Any] = {
    "language": "en",
    "spending_cap_eur": 1.0,
    "autolock_minutes": 15,
    # claude | local | off. Phase 2: 'local' (Ollama, nothing leaves the machine) is the
    # recommended default; 'claude' needs claude_generator_opt_in (Anthropic terms).
    "example_generator": "local",
    "ollama_model": "qwen2.5:7b-instruct",
    "claude_generator_opt_in": False,
    "redaction_allowed": [],  # categories the user allows to be sent unmasked
    "voice_replies": True,
    "avatar": {"name": "Doppel", "color": "#7c9cff", "accent": "#ffb4a2", "shape": "blob"},
    "large_text": False,
    "user_name": "",
    "extract_on_save": True,  # learn facts right after an entry is saved (else only on "Process today")
    "last_backup_at": None,  # set when an encrypted backup is exported
    "backup_snoozed_until": None,  # "remind me later" on the weekly backup prompt
    "model_routing": {},  # task -> claude | local | auto (defaults in ai/routing.py)
    "model_idle_minutes": 5,
    "use_batch_api": True,  # Claude background work via Message Batches (half price, within 24 h)
    "battery_saver": True,  # on battery, heavy jobs (OCR, embeddings, generation, batches) wait  # unload idle local models after this many minutes (0 = never)
    "offline_fallback": True,  # chat falls back to the local Ollama model when Claude is unreachable
    "future_years": 10,  # Future Me speaks from this many years ahead (1-30)
    # Healthy use (Phase 3): after this many messages in a day, Future Me gently suggests
    # going out and living. On by default, can be turned off.
    "healthy_use": True,
    "healthy_use_daily_messages": 40,
    "decision_followup_days": [30, 182],
    "onboarding_done": False,  # Phase 4: the 3-minute first session (skipped for existing data)
    # Photo journaling (Phase 4): a small local vision model via Ollama describes photos.
    "vision_model": "qwen3-vl:4b",
    "photo_keep_location": False,  # GPS from photos is dropped unless this is on
    "tts_engine": "piper",  # local Piper voices; "browser" = the browser's local voices only  # the twin checks back on a decision after these days
}


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def today_local() -> str:
    return datetime.now().astimezone().date().isoformat()


def example_view(r: dict) -> dict:
    """Row -> the spec's example shape (messages + meta), plus review fields."""
    out = {k: v for k, v in r.items() if k not in ("vector", "messages_json", "quality_detail")}
    out["messages"] = json.loads(r["messages_json"])
    out["quality_detail"] = json.loads(r.get("quality_detail") or "{}")
    out["edited"] = bool(r.get("edited"))
    return out


def _row(r) -> dict | None:
    return dict(r) if r is not None else None


class Store:
    def __init__(self, conn):
        self.conn = conn
        self.lock = threading.RLock()

    @staticmethod
    def _must(row: dict | None) -> dict:
        if row is None:
            raise LookupError("row vanished right after insert")
        return row

    # ---- low level -------------------------------------------------------
    def q(self, sql: str, params: Iterable = ()) -> list[dict]:
        with self.lock:
            return [dict(r) for r in self.conn.execute(sql, tuple(params)).fetchall()]

    def one(self, sql: str, params: Iterable = ()) -> dict | None:
        with self.lock:
            return _row(self.conn.execute(sql, tuple(params)).fetchone())

    def x(self, sql: str, params: Iterable = ()) -> int:
        with self.lock:
            cur = self.conn.execute(sql, tuple(params))
            return cur.lastrowid

    def audit(self, action: str, target: str | None = None, details: Any = None, actor: str = "user") -> None:
        self.x(
            "INSERT INTO audit_log (timestamp, actor, action, target, details) VALUES (?,?,?,?,?)",
            (
                now_iso(),
                actor,
                action,
                target,
                json.dumps(details, ensure_ascii=False) if details is not None else None,
            ),
        )

    # ---- settings ----------------------------------------------------------
    def get_settings(self) -> dict:
        out = json.loads(json.dumps(DEFAULT_SETTINGS))
        for r in self.q("SELECT key, value FROM settings"):
            out[r["key"]] = json.loads(r["value"])
        return out

    def set_settings(self, changes: dict) -> dict:
        allowed = set(DEFAULT_SETTINGS)
        for k, v in changes.items():
            if k not in allowed:
                raise KeyError(k)
            self.x(
                "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (k, json.dumps(v, ensure_ascii=False)),
            )
        self.audit("settings.update", details=changes)
        return self.get_settings()

    # ---- media ------------------------------------------------------------
    def add_media(
        self, media_id: str, kind: str, path: str, sha256: str, mime: str | None, duration: float | None = None
    ):
        self.x(
            "INSERT INTO media (id, kind, path, sha256, duration, mime, created_at) VALUES (?,?,?,?,?,?,?)",
            (media_id, kind, path, sha256, duration, mime, now_iso()),
        )
        self.audit("media.add", media_id, {"kind": kind})

    def list_media(self) -> list[dict]:
        return self.q(
            "SELECT m.*, e.id AS entry_id FROM media m LEFT JOIN entries e ON e.media_id = m.id ORDER BY m.created_at DESC"
        )

    def get_media(self, media_id: str) -> dict | None:
        return self.one("SELECT * FROM media WHERE id=?", (media_id,))

    def delete_media(self, media_id: str) -> None:
        self.x("DELETE FROM media WHERE id=?", (media_id,))
        self.audit("media.delete", media_id)

    # ---- entries ----------------------------------------------------------
    def add_entry(
        self,
        kind: str,
        text: str = "",
        media_id: str | None = None,
        status: str = "new",
        created_at: str | None = None,
        sensitivity: str = "normal",
        actor: str = "user",
        meta: dict | None = None,
        context: str | None = None,
    ) -> dict:
        eid = self.x(
            "INSERT INTO entries (created_at, kind, text, media_id, status, sensitivity, meta, context) "
            "VALUES (?,?,?,?,?,?,?,?)",
            (
                created_at or now_iso(),
                kind,
                text,
                media_id,
                status,
                sensitivity,
                json.dumps(meta, ensure_ascii=False) if meta else None,
                context,
            ),
        )
        self.audit("entry.add", f"entry:{eid}", {"kind": kind}, actor=actor)
        return self._must(self.get_entry(eid))

    @staticmethod
    def _entry(r: dict | None) -> dict | None:
        if r is not None and "meta" in r:
            r["meta"] = json.loads(r["meta"]) if r["meta"] else None
        return r

    def get_entry(self, eid: int) -> dict | None:
        return self._entry(self.one("SELECT * FROM entries WHERE id=?", (eid,)))

    def set_entry_meta(self, eid: int, meta: dict, actor: str = "system") -> None:
        self.x("UPDATE entries SET meta=? WHERE id=?", (json.dumps(meta, ensure_ascii=False), eid))
        self.audit("entry.meta", f"entry:{eid}", sorted(meta), actor=actor)

    def list_entries(
        self,
        day_from: str | None = None,
        day_to: str | None = None,
        limit: int = 200,
        imported: bool = False,
        *,
        kinds: tuple[str, ...] = (),
        tag: tuple[str, str] | None = None,
        mood: str | None = None,
        before_id: int | None = None,
    ) -> list[dict]:
        # Imported writing (WhatsApp, notes, ...) feeds the dataset, not the Journal.
        sql = "SELECT * FROM entries WHERE " + ("import_id IS NOT NULL" if imported else "import_id IS NULL")
        params: list[Any] = []
        if kinds:
            sql += f" AND kind IN ({','.join('?' * len(kinds))})"
            params += list(kinds)
        if tag:
            sql += (" AND id IN (SELECT entry_id FROM entry_tags WHERE kind=? AND lower(value)=lower(?) "
                    "AND status != 'dismissed')")  # fmt: skip
            params += list(tag)
        if mood:
            sql += " AND lower(mood)=lower(?)"
            params.append(mood)
        if before_id:
            # Page back from an entry (ties on the second are broken by id).
            sql += (" AND (created_at < (SELECT created_at FROM entries WHERE id=?) OR (created_at = "
                    "(SELECT created_at FROM entries WHERE id=?) AND id < ?))")  # fmt: skip
            params += [before_id, before_id, before_id]
        if day_from:
            sql += " AND date(created_at, 'localtime') >= ?"
            params.append(day_from)
        if day_to:
            sql += " AND date(created_at, 'localtime') <= ?"
            params.append(day_to)
        sql += " ORDER BY created_at DESC, id DESC LIMIT ?"
        params.append(limit)
        return [self._entry(r) for r in self.q(sql, params)]  # type: ignore[misc]

    def update_entry(self, eid: int, actor: str = "user", **fields) -> dict | None:
        allowed = {"text", "mood", "status", "sensitivity"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        if sets:
            self.x(f"UPDATE entries SET {', '.join(f'{k}=?' for k in sets)} WHERE id=?", (*sets.values(), eid))
            self.audit("entry.update", f"entry:{eid}", sorted(sets), actor=actor)
        return self.get_entry(eid)

    def delete_entry(self, eid: int) -> None:
        self.x("DELETE FROM embeddings WHERE owner_kind='entry' AND owner_id=?", (eid,))
        self.x("DELETE FROM entries WHERE id=?", (eid,))
        self.audit("entry.delete", f"entry:{eid}")

    # ---- facts --------------------------------------------------------------
    def add_fact(
        self,
        subject: str,
        relation: str,
        obj: str,
        *,
        topic: str = "other",
        confidence: float = 0.5,
        status: str = "suggested",
        sensitivity: str = "normal",
        source_entry_id: int | None = None,
        valid_from: str | None = None,
        actor: str = "system",
    ) -> dict:
        ts = now_iso()
        fid = self.x(
            """INSERT INTO facts (subject, relation, object, topic, confidence, status, sensitivity,
               source_entry_id, valid_from, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
            (subject, relation, obj, topic, confidence, status, sensitivity, source_entry_id, valid_from, ts, ts),
        )
        self.x(
            "INSERT INTO fact_history (fact_id, changed_at, change, new_value) VALUES (?,?,?,?)",
            (
                fid,
                ts,
                "created",
                json.dumps({"subject": subject, "relation": relation, "object": obj, "status": status}),
            ),
        )
        self.audit("fact.add", f"fact:{fid}", {"status": status}, actor=actor)
        return self._must(self.get_fact(fid))

    def get_fact(self, fid: int) -> dict | None:
        return self.one("SELECT * FROM facts WHERE id=?", (fid,))

    def list_facts(self, status: str | None = None, include_rejected: bool = False) -> list[dict]:
        sql, params = "SELECT * FROM facts WHERE 1=1", []
        if status:
            sql += " AND status=?"
            params.append(status)
        elif not include_rejected:
            sql += " AND status != 'rejected'"
        return self.q(sql + " ORDER BY topic, updated_at DESC", params)

    def update_fact(self, fid: int, actor: str = "user", note: str | None = None, **fields) -> dict | None:
        allowed = {"subject", "relation", "object", "topic", "confidence", "status", "sensitivity", "valid_to"}
        sets = {k: v for k, v in fields.items() if k in allowed}
        old = self.get_fact(fid)
        if not old or not sets:
            return old
        ts = now_iso()
        self.x(
            f"UPDATE facts SET {', '.join(f'{k}=?' for k in sets)}, updated_at=? WHERE id=?", (*sets.values(), ts, fid)
        )
        change = f"status:{sets['status']}" if "status" in sets else "edited"
        self.x(
            "INSERT INTO fact_history (fact_id, changed_at, change, old_value, new_value, note) VALUES (?,?,?,?,?,?)",
            (
                fid,
                ts,
                change,
                json.dumps({k: old[k] for k in sets}, ensure_ascii=False),
                json.dumps(sets, ensure_ascii=False),
                note,
            ),
        )
        self.audit("fact.update", f"fact:{fid}", sets, actor=actor)
        return self.get_fact(fid)

    def delete_fact(self, fid: int) -> None:
        self.x("DELETE FROM embeddings WHERE owner_kind='fact' AND owner_id=?", (fid,))
        self.x("DELETE FROM facts WHERE id=?", (fid,))
        self.audit("fact.delete", f"fact:{fid}")

    def fact_history(self, fid: int) -> list[dict]:
        return self.q("SELECT * FROM fact_history WHERE fact_id=? ORDER BY changed_at, id", (fid,))

    # ---- episodes ---------------------------------------------------------
    def add_episode(self, entry_id: int | None, happened_on: str, summary: str, sensitivity: str = "normal") -> int:
        return self.x(
            "INSERT INTO episodes (entry_id, happened_on, summary, sensitivity, created_at) VALUES (?,?,?,?,?)",
            (entry_id, happened_on, summary, sensitivity, now_iso()),
        )

    def recent_episodes(self, limit: int = 5) -> list[dict]:
        return self.q(
            "SELECT * FROM episodes WHERE sensitivity != 'secret' ORDER BY happened_on DESC, id DESC LIMIT ?", (limit,)
        )

    # ---- conversations ------------------------------------------------------
    def new_conversation(self, mode: str = "companion", future_years: int | None = None) -> int:
        return self.x(
            "INSERT INTO conversations (started_at, mode, future_years) VALUES (?, ?, ?)",
            (now_iso(), mode, future_years),
        )

    def add_message(
        self,
        conv_id: int,
        role: str,
        content: str,
        mode: str = "companion",
        mood: str | None = None,
        used_memory_ids: list | None = None,
    ) -> int:
        return self.x(
            "INSERT INTO messages (conversation_id, created_at, role, content, mode, mood, used_memory_ids) VALUES (?,?,?,?,?,?,?)",
            (conv_id, now_iso(), role, content, mode, mood, json.dumps(used_memory_ids or [])),
        )

    def conversation_messages(self, conv_id: int, limit: int = 20) -> list[dict]:
        rows = self.q("SELECT * FROM messages WHERE conversation_id=? ORDER BY id DESC LIMIT ?", (conv_id, limit))
        return list(reversed(rows))

    # ---- style profile ------------------------------------------------------
    def latest_style(self) -> dict | None:
        r = self.one("SELECT * FROM style_profile ORDER BY version DESC LIMIT 1")
        if not r:
            return None
        return {
            "version": r["version"],
            "created_at": r["created_at"],
            "edited_by_user": bool(r["edited_by_user"]),
            **json.loads(r["profile_json"]),
        }

    def save_style(self, profile: dict, edited_by_user: bool = False) -> int:
        clean = {k: v for k, v in profile.items() if k not in ("version", "created_at", "edited_by_user")}
        v = self.x(
            "INSERT INTO style_profile (created_at, profile_json, edited_by_user) VALUES (?,?,?)",
            (now_iso(), json.dumps(clean, ensure_ascii=False), int(edited_by_user)),
        )
        self.audit("style.save", f"style:{v}", actor="user" if edited_by_user else "system")
        return v

    # ---- training examples ------------------------------------------------
    def add_training_example(
        self,
        messages: list[dict],
        type_: str,
        source_entry_id: int | None = None,
        quality: float = 0.5,
        actor: str = "system",
        *,
        topic: str = "other",
        language: str = "en",
        source_kind: str = "entry",
        generator: str = "local",
        status: str = "pending",
        quality_detail: dict | None = None,
        reject_reason: str | None = None,
        vector: bytes | None = None,
        origin_quality: str | None = None,
        gold: bool = False,
    ) -> int:
        import secrets as _secrets

        if origin_quality is None:  # who wrote the answer (Phase 4 spec 4)
            origin_quality = "own_words" if source_kind == "correction" else "generated"

        uid = "ex_" + _secrets.token_hex(8)
        tid = self.x(
            "INSERT INTO training_examples (uid, created_at, messages_json, type, topic, language, source_entry_id, "
            "source_kind, generator, quality, quality_detail, status, reject_reason, vector, origin_quality, gold) "
            "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                uid,
                now_iso(),
                json.dumps(messages, ensure_ascii=False),
                type_,
                topic,
                language,
                source_entry_id,
                source_kind,
                generator,
                round(float(quality), 3),
                json.dumps(quality_detail or {}, ensure_ascii=False),
                status,
                reject_reason,
                vector,
                origin_quality,
                int(gold),
            ),
        )
        self.audit("example.add", f"example:{tid}", {"type": type_, "status": status}, actor=actor)
        return tid

    def get_example(self, tid: int) -> dict | None:
        r = self.one("SELECT * FROM training_examples WHERE id=?", (tid,))
        return example_view(r) if r else None

    # ---- AI log -------------------------------------------------------------
    def log_ai_request(self, **row) -> int:
        cols = ", ".join(row)
        return self.x(f"INSERT INTO ai_request_log ({cols}) VALUES ({', '.join('?' * len(row))})", tuple(row.values()))

    def update_ai_request(self, rid: int, **fields) -> None:
        self.x(f"UPDATE ai_request_log SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", (*fields.values(), rid))

    def spend_today_eur(self) -> float:
        r = self.one(
            "SELECT COALESCE(SUM(cost_eur),0) AS s FROM ai_request_log WHERE date(timestamp,'localtime') = ?",
            (today_local(),),
        )
        return float(r["s"]) if r else 0.0

    # ---- reports ------------------------------------------------------------
    def save_report(self, day: str, report: dict) -> None:
        self.x(
            "INSERT INTO daily_reports (day, created_at, report_json) VALUES (?,?,?) "
            "ON CONFLICT(day) DO UPDATE SET created_at=excluded.created_at, report_json=excluded.report_json",
            (day, now_iso(), json.dumps(report, ensure_ascii=False)),
        )

    def list_reports(self, limit: int = 30) -> list[dict]:
        return [
            {"day": r["day"], **json.loads(r["report_json"])}
            for r in self.q("SELECT * FROM daily_reports ORDER BY day DESC LIMIT ?", (limit,))
        ]
