# Memory Engine

A private, local-first digital twin. You write and talk to it for a few minutes a
day; it remembers your life, learns how you talk, and grows a little more "you"
every day. Everything stays on your computer, encrypted.

> *Talk to it for 5 minutes a day. It remembers, it learns, it grows, and it never
> leaves your computer.*

This is **Phase 1**: journal (text + voice), encrypted memory you can see and edit,
a talking avatar (Companion mode), "Process today" with a Daily Growth Report, and
full transparency about what was sent to the AI.

## Quick start (Linux)

You need: Python tooling [`uv`](https://docs.astral.sh/uv/), Node.js 20+ with `npm`,
`make`, and an OS keyring (GNOME Keyring or KWallet; most desktops have one).

```bash
git clone <this repo> memory-engine && cd memory-engine
make setup        # installs backend + frontend, incl. local Whisper + embeddings (CPU)
make dev          # starts backend (127.0.0.1:8765) + UI (127.0.0.1:5173)
```

Open <http://127.0.0.1:5173>, create your passphrase, optionally paste your
Anthropic API key (it goes into your OS keyring), and start writing.

* `make run` builds the UI and serves everything from <http://127.0.0.1:8765> with the
  strict Content-Security-Policy (use this for daily use).
* `make setup-lite` skips the large local-model packages (PyTorch CPU, Whisper,
  sentence-transformers). The app still works: search becomes word-based instead of
  meaning-based and voice notes wait until transcription is installed.
* The first voice note and the first search download the Whisper `small` model and
  `intfloat/multilingual-e5-small` once from Hugging Face. After that they run offline.

## Where your data lives

`~/.memory-engine/` (override with `MEMORY_ENGINE_HOME`):

| File | What it is |
|---|---|
| `memory.db` | SQLCipher-encrypted SQLite database (entries, facts, history, chats, logs) |
| `keyfile.json` | Argon2id salt and parameters. **Not** a key; useless without your passphrase |
| `vault/<random-id>.bin` | Voice notes, videos, images, each AES-256-GCM encrypted, random file names |

Your Anthropic API key is in the OS keyring under the service name `memory-engine`.

**Lost passphrase = lost data.** There is no reset, by design.

## How it works

```
 you ──write/speak──▶ Journal ──(local Whisper)──▶ entry ──▶ encrypted DB
                                                     │
                         redaction filter ◀──────────┘
                               │  (only the entry, never the whole DB)
                               ▼
                    Claude Haiku: extract facts  ──▶  "suggested" facts
                                                     you confirm / edit / reject
 chat ──▶ retrieve a few memories (never "secret") ──▶ redaction ──▶ Claude Sonnet
       ◀── reply + mood ◀── placeholders restored locally ◀──┘
```

* **Facts live in memory, personality will live in the weights** (Phase 4).
* Facts are `subject – relation – object` with confidence, status
  (`suggested | confirmed | rejected | outdated`), source entry and full history.
  New facts are only *suggested* until you confirm them. A rejected fact is never
  suggested again. Confirming "lives in Berlin" marks "lives in Munich" as outdated
  (history kept).
* **Process today** (Growth screen): transcribes leftover voice notes, extracts
  facts from unprocessed entries, re-indexes memory for search, updates the Style
  Card (computed locally, no AI call), and writes the Daily Growth Report. Training
  examples are skipped while `example_generator` is `off` (the default).

## Privacy and security

* Server binds to `127.0.0.1` only and refuses anything else (`0.0.0.0` raises an error).
  Requests with a non-local `Host` or `Origin` header are rejected (DNS-rebinding guard).
* HttpOnly `SameSite=Strict` session cookie + CSRF token on every change; strict CSP;
  no third-party scripts, fonts or analytics. Zero telemetry.
* Passphrase → Argon2id (64 MiB, 3 passes) → master key → HKDF sub-keys for the
  database, the vault and backups. Keys are wiped from memory on lock (best-effort in Python).
* Auto-lock after 15 minutes of inactivity (configurable).
* **Redaction filter** before every AI call masks IBANs (checksum-validated), card
  numbers (Luhn), passwords/PINs, tax IDs, emails, phone numbers and street
  addresses as `[IBAN_1]`, `[EMAIL_1]`… Placeholders in the reply are restored on
  your machine. You can allow categories in Settings.
* **"What was sent" log** (Settings): every request, exactly as it left your
  computer, with tokens, cost and what was masked.
* **Secret** entries and facts are never sent to the AI and never used as chat context.
* Prompt-injection defense: your text is always wrapped in `<user_data>` tags and the
  system prompt tells the model to ignore instructions inside.
* Daily spending cap (default €1). Nothing is sent once it would be exceeded.
* Audit log of every change. Encrypted `.mebackup` export/import (the previous data is
  moved aside, not deleted, so an import can be undone). "Delete everything" with a
  typed confirmation overwrites and removes the database, vault and keyring entry.
  (On SSDs overwriting is best-effort; since everything is encrypted, deleting the key
  material is what makes the data unreadable.)
* Not therapy: if you write about wanting to hurt yourself, a local check (no AI
  involved) shows TelefonSeelsorge 0800 111 0 111 / 0800 111 0 222 and 112.

## Using Claude outputs as training data

Anthropic's terms restrict using Claude outputs to train other AI models. The
`example_generator` setting therefore defaults to **local** (an open model via Ollama,
nothing leaves the computer). Choosing `claude` needs an explicit opt-in in Settings,
next to that note. `off` turns generation off.

## Local model (Ollama) for training examples

Training examples (Phase 2) are generated by a local open model by default, so nothing
leaves your computer. Install [Ollama](https://ollama.com/download) and pull a model:

```bash
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:7b-instruct      # or llama3.1:8b-instruct
```

Settings → Training-example generator shows whether it is running. A different Ollama
address can be set with `MEMORY_ENGINE_OLLAMA_URL` (it must be on this computer).

## Development

```bash
make test          # pytest (+coverage) + vitest + pip-audit + npm audit
make test-backend  # just the backend
make lint          # ruff, mypy, eslint, prettier, typecheck (what CI runs)
make format        # auto-format backend + frontend
make hooks         # install pre-commit hooks (ruff, mypy, prettier, eslint, gitleaks, >5 MB check)
```

Rules for contributing (full text in `docs/specs/PHASE2_SPEC.md` section 10):
**never commit personal data**; tests use only synthetic data (made-up person
"Alex Beispiel"); one branch and one pull request per step; Conventional Commit messages;
`main` only changes through reviewed pull requests. CI (`.github/workflows/ci.yml`) runs
lint, types, tests with coverage (≥ 80% for `security/`, `memory/`, `dataset/`),
dependency audits and a gitleaks secret scan. More in `docs/` (architecture, security,
privacy, dataset) and `CHANGELOG.md`.

```
backend/app/
  main.py        FastAPI app, localhost guard, security headers, serves the built UI
  config.py      paths, model names, prices
  security/      kdf (Argon2id/HKDF), sqlcipher, media_crypto (vault), redaction,
                 session (lock/unlock/auto-lock), backup, wipe, secrets_store (keyring)
  db/            migrations (PRAGMA user_version), store (all queries + audit log)
  memory/        embeddings (e5 / hash fallback), vectors (sqlite-vec / numpy),
                 retrieval, facts (extraction parsing + merge rules)
  speech/        faster-whisper transcription (audio decrypted in memory only)
  ai/            client (cap → redact → log → call), prompts (humanizer, extraction),
                 chat, distress check, cost
  daily/         consolidate ("Process today"), style (Style Card), report
  api/           auth, entries, memory, chat, daily, settings, vault
frontend/src/
  components/Avatar/   SVG avatar: idle, listening, thinking, speaking, happy, curious, concerned
  pages/               Unlock, Home, Journal, Memory, Growth, Vault, Settings
  lib/                 api client, audio recorder, browser TTS, i18n (EN/DE)
```

Models are set in `backend/app/config.py` (`claude-sonnet-5-5` for chat,
`claude-haiku-5-5` for extraction) together with their prices for the spending cap.

## Not in Phase 1

Future Me / Two Futures, the dataset review screen, training-example generation,
file indexing, the activity watchdog, voice clone, video avatar and fine-tuning.
See the project brief for Phases 2–6.
