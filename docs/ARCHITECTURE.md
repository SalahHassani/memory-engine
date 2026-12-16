# Architecture

> Skeleton (Phase 2 step 0). Completed in step 10.

```
 Browser UI (Vite/React, 127.0.0.1:5173 or :8765)
        │  same-origin JSON API, HttpOnly session cookie + CSRF header
        ▼
 FastAPI backend (127.0.0.1:8765 only)
   api/        routes
   security/   Argon2id key, SQLCipher DB, AES-GCM vault, redaction, backup
   memory/     facts, episodes, embeddings, retrieval
   speech/     local faster-whisper
   ai/         the only door to the internet (Anthropic), spending cap, request log
   daily/      "Process today" consolidation, growth report, Style Card
   workers/    background job queue (transcribe, embed, extract, import, generate, twin_test)
   dataset/    example generation, quality, PII scanner, review, importers/
   interview/  coverage map, interview questions
   eval/       held-out eval split, Twin Test
        │
        ▼
 ~/.memory-engine/   memory.db (SQLCipher) · keyfile.json (wrapped keys) · vault/*.bin · exports/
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
