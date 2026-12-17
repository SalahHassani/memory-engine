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
    # 4: Phase 2 step 3: training examples get the Phase 2 fields (spec 2 + 11). The table
    # is rebuilt because the type CHECK gains 'story' and 'knowledge'.
    """
    CREATE TABLE training_examples_v2 (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL,
        messages_json TEXT NOT NULL,
        type TEXT NOT NULL CHECK (type IN ('opinion','decision','habit','value','style','story','correction','knowledge')),
        topic TEXT NOT NULL DEFAULT 'other',
        language TEXT NOT NULL DEFAULT 'en',
        source_entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL,
        source_kind TEXT NOT NULL DEFAULT 'entry' CHECK (source_kind IN ('entry','chat','correction','import','interview')),
        generator TEXT NOT NULL DEFAULT 'local' CHECK (generator IN ('local','claude')),
        quality REAL NOT NULL DEFAULT 0.5,
        quality_detail TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
        reject_reason TEXT,
        edited INTEGER NOT NULL DEFAULT 0,
        split TEXT NOT NULL DEFAULT 'train' CHECK (split IN ('train','eval')),
        vector BLOB,
        reviewed_at TEXT
    );
    INSERT INTO training_examples_v2 (id, uid, created_at, messages_json, type, source_entry_id, source_kind,
        quality, status, reviewed_at)
        SELECT id, 'ex_' || lower(hex(randomblob(8))), created_at, messages_json, type, source_entry_id,
            CASE WHEN type = 'correction' THEN 'correction' ELSE 'entry' END, quality,
            CASE WHEN approved = 1 THEN 'approved' WHEN reviewed = 1 THEN 'rejected' ELSE 'pending' END,
            CASE WHEN reviewed = 1 THEN created_at END
        FROM training_examples;
    DROP TABLE training_examples;
    ALTER TABLE training_examples_v2 RENAME TO training_examples;
    CREATE INDEX idx_examples_status ON training_examples(status, quality);
    CREATE INDEX idx_examples_source ON training_examples(source_entry_id);
    ALTER TABLE entries ADD COLUMN examples_generated_at TEXT;
    ALTER TABLE messages ADD COLUMN examples_generated_at TEXT;
    """,
    # 5: Phase 2 step 5: interview mode
    """
    CREATE TABLE interview_questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        area TEXT NOT NULL,
        text TEXT NOT NULL,
        language TEXT NOT NULL DEFAULT 'en',
        source TEXT NOT NULL DEFAULT 'bank' CHECK (source IN ('bank','model')),
        created_at TEXT NOT NULL,
        answered_at TEXT,
        skipped INTEGER NOT NULL DEFAULT 0,
        entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL
    );
    CREATE INDEX idx_interview_open ON interview_questions(answered_at, skipped);
    """,
    # 6: Phase 2 step 6 - imports of my existing writing.
    """
    CREATE TABLE import_jobs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        source TEXT NOT NULL CHECK (source IN ('whatsapp','telegram','notes','mbox','keep')),
        status TEXT NOT NULL DEFAULT 'queued' CHECK (status IN ('queued','running','done','failed','cancelled')),
        token TEXT,
        job_id INTEGER,
        file_names TEXT NOT NULL DEFAULT '[]',
        date_from TEXT,
        date_to TEXT,
        counts TEXT NOT NULL DEFAULT '{}',
        entries_created INTEGER NOT NULL DEFAULT 0,
        original_media_id TEXT,
        error TEXT,
        finished_at TEXT
    );
    ALTER TABLE entries ADD COLUMN import_id INTEGER REFERENCES import_jobs(id) ON DELETE SET NULL;
    ALTER TABLE entries ADD COLUMN context TEXT;
    CREATE INDEX idx_entries_import ON entries(import_id);
    """,
    # 7: Phase 2 step 7 - Twin Test.
    """
    CREATE TABLE twin_test_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'preparing' CHECK (status IN ('preparing','ready','done','failed','cancelled')),
        job_id INTEGER,
        model TEXT,
        n_items INTEGER NOT NULL DEFAULT 0,
        answered INTEGER NOT NULL DEFAULT 0,
        fooled INTEGER NOT NULL DEFAULT 0,
        fooled_rate REAL,
        auto_meaning REAL,
        auto_style REAL,
        auto_facts REAL,
        auto_score REAL,
        twin_score INTEGER,
        error TEXT,
        finished_at TEXT
    );
    CREATE TABLE twin_test_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL REFERENCES twin_test_runs(id) ON DELETE CASCADE,
        example_id INTEGER REFERENCES training_examples(id) ON DELETE SET NULL,
        question TEXT NOT NULL,
        twin_answer TEXT,
        real_index INTEGER NOT NULL CHECK (real_index IN (0,1)),
        choice INTEGER CHECK (choice IN (0,1)),
        fooled INTEGER,
        meaning REAL,
        style REAL,
        facts REAL,
        auto REAL,
        answered_at TEXT
    );
    CREATE INDEX idx_twin_items_run ON twin_test_items(run_id);
    """,
    # 8: Phase 2 step 8 - frozen dataset versions.
    """
    CREATE TABLE dataset_snapshots (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        version TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL,
        manifest_json TEXT NOT NULL,
        train_jsonl TEXT NOT NULL,
        eval_jsonl TEXT NOT NULL,
        sha256 TEXT NOT NULL
    );
    """,
    # 9: Phase 2 step 9 - keyword search (FTS5) next to vector search, kept in sync by
    # triggers. rowid = id*4 + kind (1 entry, 2 fact, 3 episode), so updates are cheap.
    """
    CREATE VIRTUAL TABLE search_fts USING fts5(body, tokenize='unicode61 remove_diacritics 2');
    INSERT INTO search_fts (rowid, body) SELECT id*4+1, text FROM entries;
    INSERT INTO search_fts (rowid, body)
        SELECT id*4+2, subject || ' ' || replace(relation, '_', ' ') || ' ' || object FROM facts;
    INSERT INTO search_fts (rowid, body) SELECT id*4+3, summary FROM episodes;
    CREATE TRIGGER fts_entry_ai AFTER INSERT ON entries BEGIN
        INSERT INTO search_fts (rowid, body) VALUES (new.id*4+1, new.text);
    END;
    CREATE TRIGGER fts_entry_au AFTER UPDATE OF text ON entries BEGIN
        DELETE FROM search_fts WHERE rowid = old.id*4+1;
        INSERT INTO search_fts (rowid, body) VALUES (new.id*4+1, new.text);
    END;
    CREATE TRIGGER fts_entry_ad AFTER DELETE ON entries BEGIN
        DELETE FROM search_fts WHERE rowid = old.id*4+1;
    END;
    CREATE TRIGGER fts_fact_ai AFTER INSERT ON facts BEGIN
        INSERT INTO search_fts (rowid, body)
        VALUES (new.id*4+2, new.subject || ' ' || replace(new.relation, '_', ' ') || ' ' || new.object);
    END;
    CREATE TRIGGER fts_fact_au AFTER UPDATE OF subject, relation, object ON facts BEGIN
        DELETE FROM search_fts WHERE rowid = old.id*4+2;
        INSERT INTO search_fts (rowid, body)
        VALUES (new.id*4+2, new.subject || ' ' || replace(new.relation, '_', ' ') || ' ' || new.object);
    END;
    CREATE TRIGGER fts_fact_ad AFTER DELETE ON facts BEGIN
        DELETE FROM search_fts WHERE rowid = old.id*4+2;
    END;
    CREATE TRIGGER fts_episode_ai AFTER INSERT ON episodes BEGIN
        INSERT INTO search_fts (rowid, body) VALUES (new.id*4+3, new.summary);
    END;
    CREATE TRIGGER fts_episode_au AFTER UPDATE OF summary ON episodes BEGIN
        DELETE FROM search_fts WHERE rowid = old.id*4+3;
        INSERT INTO search_fts (rowid, body) VALUES (new.id*4+3, new.summary);
    END;
    CREATE TRIGGER fts_episode_ad AFTER DELETE ON episodes BEGIN
        DELETE FROM search_fts WHERE rowid = old.id*4+3;
    END;
    """,
    # 10: Phase 3 step 1 - "Yes, that's me" / "Not like me" on Me Now drafts.
    """
    ALTER TABLE messages ADD COLUMN feedback TEXT CHECK (feedback IN ('me','not_me'));
    ALTER TABLE messages ADD COLUMN feedback_example_id INTEGER;
    """,
    # 11: Phase 3 step 2 - goals, links from entries to goals (suggested by the twin,
    # confirmed or unlinked by the user), and decisions on goal suggestions.
    """
    CREATE TABLE goals (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT NOT NULL,
        why TEXT NOT NULL DEFAULT '',
        area TEXT NOT NULL DEFAULT 'other',
        target_date TEXT,
        status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','paused','done','dropped')),
        next_step TEXT NOT NULL DEFAULT '',
        source_fact_id INTEGER REFERENCES facts(id) ON DELETE SET NULL,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE TABLE goal_links (
        goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
        entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
        status TEXT NOT NULL DEFAULT 'suggested' CHECK (status IN ('suggested','confirmed','unlinked')),
        score REAL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (goal_id, entry_id)
    );
    CREATE INDEX goal_links_entry ON goal_links(entry_id);
    CREATE TABLE goal_suggestion_decisions (
        fact_id INTEGER PRIMARY KEY REFERENCES facts(id) ON DELETE CASCADE,
        decision TEXT NOT NULL CHECK (decision IN ('accepted','dismissed')),
        decided_at TEXT NOT NULL
    );
    """,
    # 12: Phase 3 step 3 - Future Me speaks from N years ahead (per conversation).
    """
    ALTER TABLE conversations ADD COLUMN future_years INTEGER;
    """,
    # 13: Phase 3 step 4 - decision journal (Two Futures) and its check-backs.
    """
    CREATE TABLE decisions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        question TEXT NOT NULL,
        options_json TEXT NOT NULL,
        chosen TEXT NOT NULL DEFAULT '',
        reason TEXT NOT NULL DEFAULT '',
        feeling TEXT NOT NULL DEFAULT '',
        expectation TEXT NOT NULL DEFAULT '',
        confidence INTEGER CHECK (confidence BETWEEN 0 AND 100),
        futures_json TEXT,
        created_at TEXT NOT NULL,
        follow_up_dates_json TEXT NOT NULL DEFAULT '[]'
    );
    CREATE TABLE decision_followups (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        decision_id INTEGER NOT NULL REFERENCES decisions(id) ON DELETE CASCADE,
        due_at TEXT NOT NULL,
        answered_at TEXT,
        outcome TEXT,
        matched_expectation REAL CHECK (matched_expectation BETWEEN 0 AND 1)
    );
    CREATE INDEX decision_followups_due ON decision_followups(due_at);
    ALTER TABLE conversations ADD COLUMN decision_id INTEGER REFERENCES decisions(id) ON DELETE SET NULL;
    """,
    # 14: Phase 3 step 5 - weekly review reports (viewable on the Growth screen).
    """
    CREATE TABLE weekly_reports (
        week_start TEXT PRIMARY KEY,
        created_at TEXT NOT NULL,
        report_json TEXT NOT NULL,
        answer TEXT NOT NULL DEFAULT ''
    );
    """,
    # 15: Phase 3 step 10 - the Twin Test can also compare my real answer with Me Now's.
    """
    ALTER TABLE twin_test_runs ADD COLUMN source TEXT NOT NULL DEFAULT 'twin' CHECK (source IN ('twin','me_now'));
    """,
    # 16: Phase 4 step 2 - the encrypted inbox. Sealed captures written while locked are moved
    # here after unlock; the sealed blob is dropped once the item became an entry.
    """
    CREATE TABLE inbox (
        id TEXT PRIMARY KEY,
        received_at TEXT NOT NULL,
        source TEXT NOT NULL CHECK (source IN ('hotkey','cli','phone','app')),
        kind TEXT NOT NULL CHECK (kind IN ('note','voice','photo')),
        sealed_blob BLOB,
        status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','processed','failed')),
        error TEXT,
        entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL,
        processed_at TEXT,
        seen INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX idx_inbox_status ON inbox(status, received_at);
    """,
    # 17: Phase 4 step 5 - entries gain the Phase 4 kinds (spec 9) and a `meta` JSON column
    # (photo description + question, link). The kind CHECK needs a table rebuild; foreign
    # keys are switched off for it (see FK_OFF) so dependent rows are not touched.
    """
    -- fk-off
    CREATE TABLE entries_new (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        kind TEXT NOT NULL CHECK (kind IN ('text','voice','checkin','reflection','photo','talk_walk','link',
            'life_story','opinion','practice','daily_question')),
        text TEXT NOT NULL DEFAULT '',
        mood TEXT,
        media_id TEXT REFERENCES media(id) ON DELETE SET NULL,
        status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('pending_transcription','new','processed','failed')),
        sensitivity TEXT NOT NULL DEFAULT 'normal' CHECK (sensitivity IN ('normal','private','secret')),
        examples_generated_at TEXT,
        import_id INTEGER REFERENCES import_jobs(id) ON DELETE SET NULL,
        context TEXT,
        meta TEXT
    );
    INSERT INTO entries_new (id, created_at, kind, text, mood, media_id, status, sensitivity,
        examples_generated_at, import_id, context)
        SELECT id, created_at, kind, text, mood, media_id, status, sensitivity, examples_generated_at, import_id, context
        FROM entries;
    DROP TABLE entries;
    ALTER TABLE entries_new RENAME TO entries;
    CREATE INDEX idx_entries_created ON entries(created_at);
    CREATE INDEX idx_entries_import ON entries(import_id);
    CREATE INDEX idx_entries_kind ON entries(kind, created_at);
    CREATE TRIGGER fts_entry_ai AFTER INSERT ON entries BEGIN
        INSERT INTO search_fts (rowid, body) VALUES (new.id*4+1, new.text);
    END;
    CREATE TRIGGER fts_entry_au AFTER UPDATE OF text ON entries BEGIN
        DELETE FROM search_fts WHERE rowid = old.id*4+1;
        INSERT INTO search_fts (rowid, body) VALUES (new.id*4+1, new.text);
    END;
    CREATE TRIGGER fts_entry_ad AFTER DELETE ON entries BEGIN
        DELETE FROM search_fts WHERE rowid = old.id*4+1;
    END;
    """,
    # 18: Phase 4 step 6 - past calendar events (.ics import) as timeline anchors.
    """
    CREATE TABLE calendar_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid TEXT NOT NULL,
        start TEXT NOT NULL,
        end TEXT,
        all_day INTEGER NOT NULL DEFAULT 0,
        summary TEXT NOT NULL,
        location TEXT,
        description TEXT,
        recurring INTEGER NOT NULL DEFAULT 0,
        imported_at TEXT NOT NULL,
        UNIQUE (uid, start)
    );
    CREATE INDEX idx_calendar_start ON calendar_events(start);
    """,
    # 19: Phase 4 step 7 - Daily Question, Opinion Cards and the values profile (spec 3.2,
    # 3.4, 9). Training examples gain `origin_quality` and `gold` and the new source kinds;
    # that CHECK change needs a rebuild (FK_OFF keeps Twin Test links intact).
    """
    -- fk-off
    CREATE TABLE training_examples_v3 (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        uid TEXT NOT NULL UNIQUE,
        created_at TEXT NOT NULL,
        messages_json TEXT NOT NULL,
        type TEXT NOT NULL CHECK (type IN ('opinion','decision','habit','value','style','story','correction','knowledge')),
        topic TEXT NOT NULL DEFAULT 'other',
        language TEXT NOT NULL DEFAULT 'en',
        source_entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL,
        source_kind TEXT NOT NULL DEFAULT 'entry' CHECK (source_kind IN ('entry','chat','correction','import',
            'interview','practice','life_story','opinion','photo')),
        generator TEXT NOT NULL DEFAULT 'local' CHECK (generator IN ('local','claude','none')),
        quality REAL NOT NULL DEFAULT 0.5,
        quality_detail TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','approved','rejected')),
        reject_reason TEXT,
        edited INTEGER NOT NULL DEFAULT 0,
        split TEXT NOT NULL DEFAULT 'train' CHECK (split IN ('train','eval')),
        vector BLOB,
        reviewed_at TEXT,
        origin_quality TEXT NOT NULL DEFAULT 'generated' CHECK (origin_quality IN ('own_words','light_edit','generated')),
        gold INTEGER NOT NULL DEFAULT 0
    );
    INSERT INTO training_examples_v3 (id, uid, created_at, messages_json, type, topic, language, source_entry_id,
        source_kind, generator, quality, quality_detail, status, reject_reason, edited, split, vector, reviewed_at,
        origin_quality)
        SELECT id, uid, created_at, messages_json, type, topic, language, source_entry_id, source_kind, generator,
            quality, quality_detail, status, reject_reason, edited, split, vector, reviewed_at,
            CASE WHEN source_kind = 'correction' THEN 'own_words' WHEN edited = 1 THEN 'light_edit' ELSE 'generated' END
        FROM training_examples;
    DROP TABLE training_examples;
    ALTER TABLE training_examples_v3 RENAME TO training_examples;
    CREATE INDEX idx_examples_status ON training_examples(status, quality);
    CREATE INDEX idx_examples_source ON training_examples(source_entry_id);
    CREATE TABLE daily_questions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        day TEXT NOT NULL UNIQUE,
        area TEXT NOT NULL,
        language TEXT NOT NULL DEFAULT 'en',
        text TEXT NOT NULL,
        source TEXT NOT NULL DEFAULT 'bank' CHECK (source IN ('bank','local')),
        entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL,
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','answered','skipped')),
        answered_at TEXT
    );
    CREATE TABLE opinion_cards (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL UNIQUE,
        language TEXT NOT NULL DEFAULT 'en',
        kind TEXT NOT NULL CHECK (kind IN ('statement','choice')),
        text TEXT NOT NULL,
        option_a TEXT,
        option_b TEXT,
        area TEXT NOT NULL DEFAULT 'opinions',
        origin TEXT NOT NULL DEFAULT 'bank' CHECK (origin IN ('bank','local')),
        created_at TEXT NOT NULL
    );
    CREATE TABLE opinion_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        card_id INTEGER NOT NULL REFERENCES opinion_cards(id) ON DELETE CASCADE,
        answer TEXT NOT NULL CHECK (answer IN ('agree','disagree','a','b','skip')),
        why TEXT,
        source TEXT NOT NULL DEFAULT 'card' CHECK (source IN ('card','edit')),
        entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL,
        example_id INTEGER REFERENCES training_examples(id) ON DELETE SET NULL,
        created_at TEXT NOT NULL
    );
    CREATE INDEX idx_opinion_answers_card ON opinion_answers(card_id, id);
    CREATE TABLE values_profile (
        version INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        reason TEXT NOT NULL,
        items_json TEXT NOT NULL
    );
    """,
    # 20: Phase 4 step 8 - Writing Practice: realistic messages I answer myself (spec 3.3).
    """
    CREATE TABLE practice_scenarios (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        key TEXT NOT NULL UNIQUE,
        language TEXT NOT NULL DEFAULT 'en',
        channel TEXT NOT NULL CHECK (channel IN ('email','whatsapp','linkedin','sms','letter')),
        sender TEXT NOT NULL,
        message TEXT NOT NULL,
        area TEXT NOT NULL DEFAULT 'daily_life',
        origin TEXT NOT NULL DEFAULT 'bank' CHECK (origin IN ('bank','local')),
        created_at TEXT NOT NULL
    );
    CREATE TABLE practice_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        scenario_id INTEGER NOT NULL REFERENCES practice_scenarios(id) ON DELETE CASCADE,
        day TEXT NOT NULL,
        prompt TEXT NOT NULL,
        reply TEXT,
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','answered','skipped')),
        example_id INTEGER REFERENCES training_examples(id) ON DELETE SET NULL,
        answered_at TEXT
    );
    CREATE INDEX idx_practice_day ON practice_answers(day, id);
    """,
    # 21: Phase 4 step 9 - Life Story chapters (spec 3.1): guided questions, pause/resume,
    # and a summary in my words at the end of each chapter.
    """
    CREATE TABLE life_story_chapters (
        key TEXT PRIMARY KEY,
        started_at TEXT,
        summary TEXT,
        summary_draft TEXT,
        summary_entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL,
        summary_example_id INTEGER REFERENCES training_examples(id) ON DELETE SET NULL,
        finished_at TEXT
    );
    CREATE TABLE life_story_answers (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        chapter_key TEXT NOT NULL,
        question_index INTEGER NOT NULL,
        question TEXT NOT NULL,
        answer TEXT,
        status TEXT NOT NULL CHECK (status IN ('answered','skipped')),
        sensitivity TEXT NOT NULL DEFAULT 'normal' CHECK (sensitivity IN ('normal','private','secret')),
        entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL,
        example_id INTEGER REFERENCES training_examples(id) ON DELETE SET NULL,
        created_at TEXT NOT NULL,
        UNIQUE (chapter_key, question_index)
    );
    """,
    # 22: Phase 4 step 10 - people map (names stay local, never in examples), kind
    # questions about contradictions between what I said earlier and now, and interview
    # follow-ups on short answers (source 'followup').
    """
    CREATE TABLE people (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        role TEXT NOT NULL DEFAULT '',
        display_name TEXT NOT NULL,
        notes TEXT NOT NULL DEFAULT '',
        source TEXT NOT NULL DEFAULT 'facts' CHECK (source IN ('facts','user')),
        hidden INTEGER NOT NULL DEFAULT 0,
        asked_at TEXT,
        created_at TEXT NOT NULL,
        updated_at TEXT NOT NULL
    );
    CREATE UNIQUE INDEX idx_people_name ON people(lower(display_name));
    CREATE TABLE contradictions (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        old_fact_id INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
        new_fact_id INTEGER NOT NULL REFERENCES facts(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('single_value','opposite')),
        status TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open','changed','old_true','both','dismissed')),
        answer TEXT,
        example_id INTEGER REFERENCES training_examples(id) ON DELETE SET NULL,
        created_at TEXT NOT NULL,
        resolved_at TEXT,
        UNIQUE (old_fact_id, new_fact_id)
    );
    CREATE INDEX idx_contradictions_status ON contradictions(status, id);
    CREATE TABLE interview_questions_new (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        area TEXT NOT NULL,
        text TEXT NOT NULL,
        language TEXT NOT NULL DEFAULT 'en',
        source TEXT NOT NULL DEFAULT 'bank' CHECK (source IN ('bank','model','followup')),
        created_at TEXT NOT NULL,
        answered_at TEXT,
        skipped INTEGER NOT NULL DEFAULT 0,
        entry_id INTEGER REFERENCES entries(id) ON DELETE SET NULL
    );
    INSERT INTO interview_questions_new SELECT id, area, text, language, source, created_at, answered_at, skipped,
        entry_id FROM interview_questions;
    DROP TABLE interview_questions;
    ALTER TABLE interview_questions_new RENAME TO interview_questions;
    CREATE INDEX idx_interview_open ON interview_questions(answered_at, skipped);
    """,
    # 23: Phase 4 step 11 - data quality: tags on every entry (editable chips), merges of
    # near-duplicate entries (with undo) and pairs I said are not duplicates.
    """
    CREATE TABLE entry_tags (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        entry_id INTEGER NOT NULL REFERENCES entries(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('topic','person','mood','place','language','time','sensitivity')),
        value TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'suggested' CHECK (status IN ('suggested','confirmed','dismissed')),
        created_at TEXT NOT NULL,
        UNIQUE (entry_id, kind, value)
    );
    CREATE INDEX idx_entry_tags_entry ON entry_tags(entry_id);
    CREATE INDEX idx_entry_tags_kind ON entry_tags(kind, value);
    ALTER TABLE entries ADD COLUMN tagged_at TEXT;
    CREATE TABLE entry_merges (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        kept_id INTEGER NOT NULL,
        removed_id INTEGER NOT NULL,
        kept_text_before TEXT NOT NULL,
        removed_json TEXT NOT NULL,
        created_at TEXT NOT NULL,
        undone_at TEXT
    );
    CREATE TABLE duplicate_dismissed (
        a_id INTEGER NOT NULL,
        b_id INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        PRIMARY KEY (a_id, b_id)
    );
    """,
    # 24: Phase 5 step 1 - folders I chose for the file index and the guard.
    """
    CREATE TABLE watched_folders (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        path TEXT NOT NULL UNIQUE,
        index_content INTEGER NOT NULL DEFAULT 1,
        include_guard INTEGER NOT NULL DEFAULT 1,
        added_at TEXT NOT NULL
    );
    """,
    # 25: Phase 5 step 2 - file index: one row per file, text chunks with vectors + FTS.
    """
    CREATE TABLE files (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        folder_id INTEGER NOT NULL REFERENCES watched_folders(id) ON DELETE CASCADE,
        path TEXT NOT NULL UNIQUE,
        name TEXT NOT NULL,
        ext TEXT NOT NULL,
        size INTEGER NOT NULL,
        mtime REAL NOT NULL,
        hash TEXT,
        title TEXT NOT NULL DEFAULT '',
        pages INTEGER,
        doc_type TEXT NOT NULL DEFAULT 'other',
        summary TEXT NOT NULL DEFAULT '',
        sensitivity TEXT NOT NULL DEFAULT 'normal' CHECK (sensitivity IN ('normal','private','secret')),
        status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','indexed','error','needs_ocr')),
        error TEXT,
        indexed_at TEXT,
        understood_at TEXT
    );
    CREATE INDEX idx_files_folder ON files(folder_id);
    CREATE TABLE file_chunks (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
        seq INTEGER NOT NULL,
        page INTEGER,
        text TEXT NOT NULL,
        vector BLOB
    );
    CREATE INDEX idx_file_chunks_file ON file_chunks(file_id);
    CREATE VIRTUAL TABLE file_fts USING fts5(text, tokenize = 'unicode61 remove_diacritics 2');
    CREATE TRIGGER file_chunks_ai AFTER INSERT ON file_chunks BEGIN
        INSERT INTO file_fts(rowid, text) VALUES (new.id, new.text);
    END;
    CREATE TRIGGER file_chunks_ad AFTER DELETE ON file_chunks BEGIN
        DELETE FROM file_fts WHERE rowid = old.id;
    END;
    """,  # 26: Phase 5 step 3 - key dates found in documents; suggested until I confirm them.
    """
    CREATE TABLE doc_dates (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        file_id INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
        kind TEXT NOT NULL CHECK (kind IN ('deadline','expiry','notice','payment')),
        date TEXT NOT NULL,
        meaning TEXT NOT NULL DEFAULT '',
        status TEXT NOT NULL DEFAULT 'suggested' CHECK (status IN ('suggested','confirmed','dismissed')),
        created_at TEXT NOT NULL,
        UNIQUE (file_id, kind, date)
    );
    CREATE INDEX idx_doc_dates_date ON doc_dates(status, date);
    """,  # 27: Phase 5 step 4 - alerts from the guard process (they arrive through the sealed inbox).
    """
    CREATE TABLE guard_events (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        alert_id TEXT NOT NULL UNIQUE,
        detected_at TEXT NOT NULL,
        severity TEXT NOT NULL CHECK (severity IN ('info','warning','high')),
        check_name TEXT NOT NULL,
        title TEXT NOT NULL,
        detail TEXT NOT NULL DEFAULT '',
        path TEXT,
        fingerprint TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'new' CHECK (status IN ('new','seen','this_was_me','dismissed')),
        updated_at TEXT
    );
    CREATE INDEX idx_guard_events_status ON guard_events(status, detected_at);
    """,
    # 28: Phase 6 step 5 - the weekly look-back sentence (local model by default; never secret items).
    """
    CREATE TABLE weekly_summaries (
        week_start TEXT PRIMARY KEY,
        text TEXT NOT NULL,
        backend TEXT NOT NULL CHECK (backend IN ('local','claude')),
        created_at TEXT NOT NULL
    );
    """,
    # 29: Phase 6 step 6 - file organizer undo log (one run per "Apply", moves in order).
    """
    CREATE TABLE organize_runs (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        created_at TEXT NOT NULL,
        undone_at TEXT
    );
    CREATE TABLE organize_moves (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        run_id INTEGER NOT NULL REFERENCES organize_runs(id) ON DELETE CASCADE,
        file_id INTEGER REFERENCES files(id) ON DELETE SET NULL,
        src TEXT NOT NULL,
        dst TEXT NOT NULL,
        created_dirs TEXT NOT NULL DEFAULT '[]'
    );
    """,
    # 30: Phase 6 step 7 - Message Batches for background work, and what they saved.
    """
    ALTER TABLE ai_request_log ADD COLUMN saved_eur REAL NOT NULL DEFAULT 0;
    CREATE TABLE ai_batches (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        remote_id TEXT NOT NULL UNIQUE,
        task TEXT NOT NULL,
        created_at TEXT NOT NULL,
        status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted','ended')),
        ended_at TEXT
    );
    CREATE TABLE ai_batch_items (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        batch_id INTEGER NOT NULL REFERENCES ai_batches(id) ON DELETE CASCADE,
        custom_id TEXT NOT NULL,
        log_id INTEGER NOT NULL,
        model TEXT NOT NULL,
        mapping TEXT NOT NULL DEFAULT '{}',
        context TEXT NOT NULL DEFAULT '{}',
        status TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting','done','failed'))
    );
    CREATE INDEX idx_batch_items_custom ON ai_batch_items(custom_id, status);
    """,
    # 31: Phase 6 step 8 - grouped guard alerts (every member kept) and the quarantine folder log.
    """
    ALTER TABLE guard_events ADD COLUMN items TEXT NOT NULL DEFAULT '[]';
    CREATE TABLE guard_quarantine (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        event_id INTEGER REFERENCES guard_events(id) ON DELETE SET NULL,
        original_path TEXT NOT NULL,
        stored_name TEXT NOT NULL UNIQUE,
        mode INTEGER NOT NULL,
        created_at TEXT NOT NULL,
        restored_at TEXT
    );
    """,
]


FK_OFF = "-- fk-off"  # first line of a migration that rebuilds a table others point to


def migrate(conn) -> int:
    current = conn.execute("PRAGMA user_version").fetchone()[0]
    for idx, sql in enumerate(MIGRATIONS[current:], start=current + 1):
        fk_off = sql.lstrip().startswith(FK_OFF)
        if fk_off:  # SQLite's table-rebuild recipe: only possible outside a transaction
            fk_was = conn.execute("PRAGMA foreign_keys").fetchone()[0]
            conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("BEGIN")
        try:
            for stmt in _split(sql):
                conn.execute(stmt)
            if fk_off and conn.execute("PRAGMA foreign_key_check").fetchall():
                raise RuntimeError(f"migration {idx} broke a foreign key")
            conn.execute(f"PRAGMA user_version = {idx}")
            conn.execute("COMMIT")
        except Exception:
            conn.execute("ROLLBACK")
            raise
        finally:
            if fk_off:
                conn.execute(f"PRAGMA foreign_keys = {int(fk_was)}")
    return conn.execute("PRAGMA user_version").fetchone()[0]


def _split(sql: str) -> list[str]:
    """Split on ';' but keep CREATE TRIGGER ... BEGIN ...; END; bodies whole."""
    import sqlite3

    lines = [ln for ln in sql.splitlines() if not ln.strip().startswith("--")]
    out, buf = [], ""
    for part in "\n".join(lines).split(";"):
        buf += part + ";"
        if sqlite3.complete_statement(buf):
            if buf.strip(" \n;"):
                out.append(buf.strip().rstrip(";").strip())
            buf = ""
    if buf.strip(" \n;"):
        out.append(buf.strip().rstrip(";").strip())
    return out
