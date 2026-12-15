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
 ~/.memory-engine/   memory.db (SQLCipher) · keyfile.json (salt only) · vault/*.bin
```

Data flow for an entry: save → encrypted DB → queued jobs (worker thread) embed + extract facts →
suggested facts you review. Chat: retrieve a few non-secret memories → redact → Claude →
restore placeholders locally → reply.

Phase 2 adds `dataset/`, `eval/`, `interview/`, `workers/` and a local Ollama client; see
`docs/specs/PHASE2_SPEC.md` section 11.
