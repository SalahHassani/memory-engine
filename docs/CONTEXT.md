# Memory Engine: project context (short map)

Read this instead of all the specs. Full specs live in `docs/specs/` (open only the
section you need). Details: `ARCHITECTURE.md`, `PRIVACY.md`, `SECURITY.md`, `DATASET.md`.

## What it is
A private digital twin that runs on the user's own computer. It learns from journal
entries, voice notes, chats and captures; remembers facts; talks through an animated
avatar ("Doppel"); and builds a reviewed training dataset for a future personal model.
Principle: **facts live in memory, personality will live in the weights.**

## Status
| Phase | Name | State |
|---|---|---|
| 1 | Foundation (journal, memory, avatar, chat) | merged |
| 2 | Dataset (generation, review, importers, Twin Test) | v0.2.0 |
| 3 | Future Me (modes, goals, decisions, rhythm, local voice) | v0.3.0 |
| 4 | Capture Everything (inbox, hotkey, phone, photo, life story, practice, data health, UX) | PRs #33–#47 (#33 merged) |
| 5 | Files & Guard: routing, folders, file index, doc dates, guard (`specs/PHASE5_SPEC.md`) | PRs #49–#54, pending merge |
| 6 | Real App, Look & Insights: design system, Tauri app, timeline, organizer, guard+ (`specs/PHASE6_SPEC.md`) | in progress |
| 7 | My Own Model (training, needs ≥1,000 examples + GPU) | later |
| 8 | Voice & Face | later |

## Stack
Backend: Python 3.12, FastAPI, SQLCipher (sqlcipher3), sqlite-vec + FTS5, faster-whisper,
Piper TTS, Silero VAD, sentence-transformers (multilingual-e5-small), Anthropic SDK
(chat `claude-sonnet-5-5`, extraction `claude-haiku-5-5`), Ollama (local model), uv.
Frontend: Vite + React + TypeScript + Tailwind + Framer Motion, vitest. Linux first.

## Where things are
```
backend/app/
  main.py        app, localhost-only, Host/Origin guard, CSP
  config.py      settings, model names, paths (~/.memory-engine/)
  api/           FastAPI routes (one file per area); deps.py = session + CSRF
  security/      keyslots (Argon2id), sqlcipher, media_crypto (AES-GCM vault), redaction,
                 backup, wipe, session (AppState lock/unlock)
  ai/            client.py = ONLY door to Anthropic (cap, redaction, request log);
                 chat.py, prompts.py (humanizer + modes), ollama_client.py (local only),
                 distress.py, cost.py
  memory/        facts, retrieval (hybrid search), embeddings, vectors
  speech/        transcription, TTS, VAD, model downloads
  daily/         "Process today", growth report, Style Card
  workers/       background job queue (jobs table)
  dataset/       example generation, quality, pii, review, snapshot, importers/
  eval/          Twin Test, persona eval set
  goals/ decisions/ interview/ reminders.py   (Phase 3)
  capture/ collect/ quality/                  (Phase 4: inbox, life story, practice, tagging)
  files/ guard/  ai/routing.py                (Phase 5: folders, file index, doc dates; guard
                                               process writes alerts via the sealed inbox)
  insights/                                   (Phase 6: timeline, weekly what-changed card)
  db/            migrations.py (numbered), store.py (all DB access + audit)
backend/tests/   pytest; fakes.py mocks AI/Ollama; synthetic fixtures only
frontend/e2e/     Playwright smoke tests + axe accessibility check (Phase 6)
desktop/          Tauri 2 window + tray around 127.0.0.1:8765 (Phase 6); docs/DESKTOP.md
frontend/src/
  pages/         one page per screen (+ *.test.tsx)
  components/    Avatar/, ui/ (design system), shared widgets
  lib/           api.ts (client + CSRF), i18n.ts (EN/DE), recorder, tts, …
```
User data: `~/.memory-engine/` (memory.db, keyfile.json, vault/, models/, exports/,
inbox/). Never in the repo.

## Rules (apply to every change)
- Server binds 127.0.0.1 only. All routes except capture-inbox writes need session + CSRF.
- Everything at rest is encrypted (DB, vault, exports, inbox).
- Every Anthropic call goes through `ai/client.py` (redaction, cap, logged in
  `ai_request_log`), Message Batches included (`batch_request`). Secret-tagged items never go to any AI. Local model only via
  `ollama_client.py` (localhost).
- User text is passed to models inside `<user_data>` tags (prompt-injection guard).
- New facts/goals/tags are *suggested* until the user confirms. Nothing destructive
  without confirmation; offer undo.
- Claude-generated examples are excluded from future training by default (Anthropic terms).
- No telemetry, no third-party scripts/fonts, no cloud services besides the Anthropic API.
- UI text in EN and DE (`lib/i18n.ts`). Accessible (keyboard, labels, reduced motion).

## Conventions
- DB changes: new numbered migration in `db/migrations.py`; access via `Store`.
- New feature = backend module + route in `api/` + page/test in frontend + pytest.
- Mock all AI, Ollama, Whisper, Piper in tests (`tests/fakes.py`).
- CHANGELOG entry per PR under `[Unreleased]`.
