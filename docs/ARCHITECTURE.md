# Architecture

```
 Browser UI (Vite/React, 127.0.0.1:5173 or :8765)
        │  same-origin JSON API, HttpOnly session cookie + CSRF header
        ▼
 FastAPI backend (127.0.0.1:8765 only)
   api/        routes
   security/   Argon2id key, SQLCipher DB, AES-GCM vault, redaction, backup
   memory/     facts, episodes, embeddings, retrieval
   speech/     local faster-whisper (+ live captions), Piper TTS, Silero VAD, model downloads
   ai/         the only door to the internet (Anthropic), spending cap, request log
   daily/      "Process today" consolidation, growth report, Style Card
   workers/    background job queue (transcribe, embed, extract, import, generate, twin_test)
   dataset/    example generation, quality, PII scanner, review, importers/
   interview/  coverage map, interview questions
   eval/       held-out eval split, Twin Test (twin or Me Now), persona eval set
   goals/      goals, suggestions from entries, entry links            (Phase 3)
   decisions/  Two Futures, decision journal, check-backs, patterns   (Phase 3)
   reminders.py  local reminder schedule shared with the autostart helper (Phase 3)
        │
        ▼
 ~/.memory-engine/   memory.db (SQLCipher) · keyfile.json (wrapped keys) · vault/*.bin · exports/
                     models/{piper,vad}/ (downloaded, hash-checked) · reminders.json (times only)
```

Keys: a random database key and vault key are wrapped (AES-256-GCM) by a key that Argon2id
derives from your passphrase, and optionally by a second one from your recovery code
(`security/keyslots.py`). Changing the passphrase re-wraps those keys; no data is re-encrypted.

Retrieval is hybrid: vector search (E5 embeddings) and keyword search (SQLite FTS5 table
`search_fts`, kept in sync by triggers) are fused by reciprocal rank, then a gentle recency
boost (up to +30%, half-life 45 days) is applied. Secret items are dropped at load time, so
neither path can return them to chat.

Data flow for an entry: save → encrypted DB → queued jobs (worker thread) embed + extract facts →
suggested facts you review. Chat: retrieve a few non-secret memories → redact → Claude →
restore placeholders locally → reply. If Claude can't be reached (no internet, no key, 5xx),
the same request goes to the local Ollama model and the reply is marked "offline". If you say
a remembered fact is wrong, the reply can carry a proposed correction; it is applied only when
you confirm it (the same path as editing the fact on the Memory screen).

Phase 2 adds `dataset/`, `eval/`, `interview/`, `workers/` and a local Ollama client; see
`docs/specs/PHASE2_SPEC.md` section 11.

## Phase 3: Future Me

- **Modes.** One system prompt per mode in `ai/prompts.py` (`PERSONAS` + the shared rules and
  injection guard): Companion, Me Now (writes as you), Future Me (you in N years, grounded only
  in confirmed facts and active goals) and Two Futures (`decisions/service.py`, a separate call
  whose schema has no recommendation field). The stable part of each prompt is sent as a cached
  prefix; memories go after the cache breakpoint.
- **Goals and decisions** live in the encrypted database (migrations 11-15). Saving a decision
  schedules check-backs (30 days / 6 months by default); answers and decisions become pending
  `decision` training examples.
- **Daily rhythm** (`daily/rhythm.py`): morning check-in and evening reflection are entries
  (`checkin` / `reflection`) that go through the normal embed + extract path; the evening
  questions and the weekly review are built locally (no AI call).
- **Voice.** Speech out: `POST /api/tts` (Piper, CPU) returns a WAV from our own origin; the
  browser drives the avatar's mouth from the audio with a Web Audio analyser (visemes). Speech
  in: push-to-talk or hands-free; the recording so far goes to `POST /api/stt/partial` about once
  a second (fast Whisper pass for live captions + Silero VAD for "stopped talking"); the final
  turn uses the normal `/api/chat/voice`. Nothing is stored.
- **Reminders.** The open app polls `/api/reminders/due`; the optional systemd user timer runs
  `python -m app.reminders notify`. Both use the plain `reminders.json` schedule and one shared
  "fired today" file, so the helper works while the database stays locked.
- **Quality.** `eval/persona.py` runs 30 fixed prompts per mode through the real code paths with
  rule-based checks (mocked model in CI; a real-model script on a throwaway profile).

## Roadmap

Phase 4 "Capture Everything" (`docs/specs/PHASE4_SPEC.md`) adds `capture/` (sealed-box inbox
that accepts writes while locked, hotkey endpoint, Syncthing watcher, photo, talk walk, .ics),
`collect/` (Life Story, Opinion Cards, Writing Practice, Daily Question, follow-ups,
contradictions), `quality/` and `health/`, plus a small `cli/me`. Later phases:
5 Files & Guard, 6 My Own Model (training, once about 1,000 examples are approved; no
training code exists yet), 7 Voice & Face.
