"""Numbered schema migrations, tracked with PRAGMA user_version."""

from __future__ import annotations

MIGRATIONS: list[str] = [
    # 1: Phase 1 schema (spec section 10)
    """
    CREATE TABLE settings (
        key TEXT PRIMARY KEY,
        value TEXT NOT NULL
    );
    CREATE TABLE media (
        id TEXT PRIMARY KEY,
        kind TEXT NOT NULL CHECK (kind IN ('voice','video','image')),
        path TEXT NOT NULL,
        sha256 TEXT NOT NULL,
        duration REAL,
        mime TEXT,
        created_at TEXT NOT NULL
    );
    CREATE TABLE entries (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('text','voice','checkin','reflection')),
        text TEXT NOT NULL DEFAULT '',
        mood TEXT,
        media_id TEXT REFERENCES media(id) ON DELETE SET NULL,
        status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('pending_transcription','new','processed','failed')),
        sensitivity TEXT NOT NULL DEFAULT 'normal' CHECK (sensitivity IN ('normal','private','secret'))
    );
    CREATE INDEX idx_entries_created ON entries(created_at);
    CREATE TABLE facts (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        subject TEXT NOT NULL,
        relation TEXT NOT NULL,
        object TEXT NOT NULL,
        topic TEXT NOT NULL DEFAULT 'other',
        confidence REAL NOT NULL DEFAULT 0.5 CHECK (confidence BETWEEN 0 AND 1),
        status TEXT NOT NULL DEFAULT 'suggested' CHECK (status IN ('suggested','confirmed','rejected','outdated')),
        sensitivity TEXT NOT NULL DEFAULT 'normal' CHECK (sensitivity IN ('normal','private','secret')),
        source_entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL,
        valid_from TEXT,
        valid_to TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE INDEX idx_facts_status ON facts(status);
    CREATE TABLE fact_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fact_id INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
        changed_at TEXT NOT NULL,
        change TEXT NOT NULL,
        old_value TEXT,
        new_value TEXT,
        note TEXT
    );
    CREATE TABLE episodes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_id INTEGER REFERENCES entries(id) ON DELETE CASCADE,
        happened_on TEXT NOT NULL,
        summary TEXT NOT NULL,
        sensitivity TEXT NOT NULL DEFAULT 'normal',
        created_at TEXT NOT NULL
    );
    CREATE INDEX idx_episodes_date ON episodes(happened_on);
    -- embeddings: owner -> vector. The vector index itself is the sqlite-vec
    -- virtual table embeddings_vec (created in code, because it needs the
    -- extension); this table is the portable fallback and the id map.
    CREATE TABLE embeddings (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        owner_kind TEXT NOT NULL CHECK (owner_kind IN ('entry','fact','episode')),
        owner_id INTEGER NOT NULL,
        model TEXT NOT NULL,
        vector BLOB NOT NULL,
        UNIQUE (owner_kind, owner_id)
    );
    CREATE TABLE style_profile (
        version INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        profile_json TEXT NOT NULL,
        edited_by_user INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE conversations (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        started_at TEXT NOT NULL,
        mode TEXT NOT NULL DEFAULT 'companion',
        title TEXT
    );
    CREATE TABLE messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        conversation_id INTEGER NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
        created_at TEXT NOT NULL,
        role TEXT NOT NULL CHECK (role IN ('user','assistant')),
        content TEXT NOT NULL,
        mode TEXT NOT NULL DEFAULT 'companion',
        mood TEXT,
        used_memory_ids TEXT NOT NULL DEFAULT '[]'
    );
    CREATE TABLE training_examples (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        messages_json TEXT NOT NULL,
        type TEXT NOT NULL CHECK (type IN ('opinion','decision','habit','value','style','correction')),
        source_entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL,
        quality REAL NOT NULL DEFAULT 0.5,
        reviewed INTEGER NOT NULL DEFAULT 0,
        approved INTEGER NOT NULL DEFAULT 0
    );
    CREATE TABLE daily_reports (
        day TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        report_json TEXT NOT NULL
    );
    CREATE TABLE ai_request_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT NOT NULL,
        task TEXT NOT NULL,
        model TEXT NOT NULL,
        redacted_payload TEXT NOT NULL,
        response_text TEXT,
        input_tokens INTEGER NOT NULL DEFAULT 0,
        output_tokens INTEGER NOT NULL DEFAULT 0,
        cost_eur REAL NOT NULL DEFAULT 0,
        status TEXT NOT NULL DEFAULT 'ok',
        redaction_counts TEXT NOT NULL DEFAULT '{}'
    );
    CREATE TABLE audit_log (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        timestamp TEXT NOT NULL,
        actor TEXT NOT NULL,
        action TEXT NOT NULL,
        target TEXT,
        details TEXT
    );
    """,
    # 2: Phase 2 step 1: background worker queue
    """
    CREATE TABLE jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        payload TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed','cancelled')),
        progress REAL NOT NULL DEFAULT 0,
        note TEXT,
        result TEXT,
        error TEXT,
        attempts INTEGER NOT NULL DEFAULT 0,
        cancel_requested INTEGER NOT NULL DEFAULT 0,
        created_at TEXT NOT NULL,
        started_at TEXT,
        finished_at TEXT
    );
    CREATE INDEX idx_jobs_status ON jobs(status, id);
    """,
    # 3: Phase 2 step 2: 'local' becomes the generator default (owner's decision,
    # 2026-12-15), also for installs that still had the old default 'off'.
    """
    UPDATE settings SET value = '"local"' WHERE key = 'example_generator' AND value = '"off"';
    """,
]


def migrate(conn) -> int:
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for idx, sql in enumerate(MIGRATIONS[current:], start=current + 1):
        conn.execute("BEGIN")
        try:
            for stmt in _split(sql):
                conn.execute(stmt)
            conn.execute(f"PRAGMA user_version = {idx}")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _split(sql: str) -> list[str]:
    lines = [ln for ln in sql.splitlines() if not ln.strip().startswith("--")]
    return [s.strip() for s in "\n".join(lines).split(";") if s.strip()]
