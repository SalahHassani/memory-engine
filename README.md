# Memory Engine

A private, local-first digital twin. You write and talk to it for a few minutes a
day; it remembers your life, learns how you talk, and grows a little more "you"
every day. Everything stays on your computer, encrypted.

> *Talk to it for 5 minutes a day. It remembers, it learns, it grows, and it never
> leaves your computer.*

**Version 0.6.0 (Phase 6, "Real App, Look & Insights")**: a desktop app with a tray, a new
design system, a Timeline and a weekly "what changed" card, a file organizer with undo,
cheaper background AI (Message Batches) and a battery saver, and a stronger security guard.
It builds on Phase 5 (watched folders, an encrypted file index with search, document dates,
a security guard), Phase 4 (capture from anywhere, collection modes, Data Health),
Phase 3 (Companion, Me Now, Future Me, Two Futures, goals, decisions, local voice),
Phase 2 (a reviewed training dataset in your own words, the Twin Test) and Phase 1 (journal,
encrypted memory you can see and edit, avatar, full transparency about what was sent to the AI).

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
| `keyfile.json` | The database and vault keys, wrapped (encrypted) by your passphrase and optionally your recovery code; useless without one of them |
| `vault/<random-id>.bin` | Voice notes, videos, images, each AES-256-GCM encrypted, random file names |
| `exports/` | Dataset exports you made (`ds-….meexport`, encrypted by default) |

Your Anthropic API key is in the OS keyring under the service name `memory-engine`.

**Lost passphrase = lost data**, unless you made a **recovery kit** (offered at setup and in
Settings): a printable recovery code that unlocks the app and lets you set a new passphrase.
Keep it away from the computer. You can change your passphrase any time in Settings.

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

* **Facts live in memory, personality will live in the weights** (later, Phase 7).
* Facts are `subject – relation – object` with confidence, status
  (`suggested | confirmed | rejected | outdated`), source entry and full history.
  New facts are only *suggested* until you confirm them. A rejected fact is never
  suggested again. Confirming "lives in Berlin" marks "lives in Munich" as outdated
  (history kept).
* **Process today** (Growth screen): transcribes leftover voice notes, extracts
  facts from unprocessed entries, re-indexes memory for search, updates the Style
  Card (computed locally, no AI call), and writes the Daily Growth Report. New entries
  are turned into training examples in the background (unless the generator is `off`).

## Privacy and security

* Server binds to `127.0.0.1` only and refuses anything else (`0.0.0.0` raises an error).
  Requests with a non-local `Host` or `Origin` header are rejected (DNS-rebinding guard).
* HttpOnly `SameSite=Strict` session cookie + CSRF token on every change; strict CSP;
  no third-party scripts, fonts or analytics. Zero telemetry.
* Random database and vault keys, wrapped by a key from your passphrase (Argon2id, 64 MiB,
  3 passes) and optionally by your recovery code. Backups and exports get their own keys from
  your passphrase. Keys are wiped from memory on lock (best-effort in Python).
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
* Not therapy: if you write about wanting to hurt yourself, help is shown
  (TelefonSeelsorge 0800 111 0 111 / 0800 111 0 222 and 112). Two checks, either one is
  enough: a local phrase list (English, German, Turkish, Arabic, Urdu, Russian, Ukrainian,
  Polish, Spanish; no AI involved) and a `distress` flag from the chat model, which works
  in any language.

## Files, insights and the guard (Phases 5–6)

* **Desktop app** (`desktop/`, Tauri 2): one window around the local server, a tray icon,
  start at login. See `docs/DESKTOP.md`.
* **Your files**: pick folders in Settings → Files & capture. Documents are read in a
  sandboxed process, summarized, searchable from the search palette, and their dates
  (contracts, deadlines, birthdays) show up under "Coming up". IDs, bank and medical papers
  are marked secret and never go to any AI.
* **Organize files**: suggestions such as "Move 12 × payslip to Finance/Payslips/2026" or
  "scan_001.pdf → 2026-03 Lohnabrechnung.pdf". Preview, pick, confirm, and undo later. Never
  deletes or overwrites, never touches secret files, no AI involved.
* **Timeline and weekly card** (About me → Timeline): entries, files, dates and alerts on one
  line; each week a short summary, written by the local model unless you choose Claude.
* **Security guard** (`make install-guard`, a systemd user service, no root): alerts for new
  autostart entries, new SSH keys, risky downloads, ransomware-like file changes and programs
  that start listening on a network port. Similar alerts are grouped. Risky downloads can be
  put in **quarantine** (a locked folder) and restored. It is an early warning, not an antivirus.
* **Costs**: background example generation uses the Message Batches API (half price, results
  within 24 h); the Cost page shows what was saved. On battery, heavy jobs wait for power.
  Both can be turned off in Settings → AI routing.

## Quick capture (Phase 4)

Capturing never needs your passphrase; reading does. Quick captures go into an encrypted
inbox (a sealed box: anyone on this computer can drop a note in, only the unlocked app can
open it). After you unlock, they become entries and the app says "3 new captures processed".

* **Hotkey:** `make install-hotkey` (GNOME and KDE are set up for you; choose another key
  with `HOTKEY=Ctrl+Alt+N`). `Ctrl+Alt+Space` opens a small capture window from any app:
  type and press Enter, hold the mic button to talk, or attach a photo. Esc closes. If the
  app isn't running, a plain dialog takes the note and seals it into the inbox. On X11 the
  window stays on top when `wmctrl` is installed.
* **Phone:** share `~/.memory-engine/inbox/phone/` with your phone through Syncthing
  (Settings → Capture from your phone has the steps). Voice memos, `.txt` notes and photos
  are sealed into the inbox within seconds, also while locked, and the originals are
  deleted (so they leave the phone too). No cloud involved.
* **Photos:** Journal → 📷 Photo (or the hotkey window, `me photo`, the phone). All metadata
  (GPS, camera, time) is removed before storing; GPS is kept only if you allow it in
  Settings, and then only in the entry. A small local vision model (`ollama pull
  qwen3-vl:4b`, changeable in Settings) describes the photo and the twin asks one question;
  your answer is what it learns from. Photos never go to Claude.
* **Links and quotes:** Journal → 🔗 Link or quote: paste it and say what you think. The app
  never opens the link.
* **Talk walks:** Journal → 🚶 Talk walk records up to 30 minutes of free talk (voice memos
  of 5+ minutes from the phone count too). It is transcribed locally and split into one
  entry per topic, each tagged.
* **Calendar:** Import → Calendar (.ics): past events become anchors in your timeline, and
  the evening reflection asks about today's event. Only title, time, place and notes are
  kept (never attendees). Import only, no sync.
* **Terminal:** `ln -s "$PWD/cli/me" ~/.local/bin/me` once, then `me note "text"`,
  `me voice` (records until Enter, needs `pw-record`, `parecord` or `arecord`), or
  `me photo <file> [caption]`. Works even when the app isn't running: the note waits in
  `~/.memory-engine/inbox/sealed/`. 

## Questions that draw you out (Phase 4)

* **Daily Question:** one deep but quick question a day on Home ("What's a smell that
  takes you back to childhood?"). It never repeats (not even an interview question),
  rotates across life areas (weakest first) and comes from a built-in EN/DE bank; when
  that is used up, the local model writes new ones. Your answer is a journal entry.
* **Opinion Cards:** Opinions → Play: 20-30 "this or that" cards in two minutes (← and →
  answer, ↓ skips). Taps only build your **values profile** (Opinions → My values, which
  you can edit; every change is a new version). A one-sentence "why" also becomes an
  example in your own words for review; no generator model is involved. When the cards
  run low, the local model writes new ones for your weakest areas (never Claude).
* **Life Story:** your autobiography in 15 chapters (childhood, family, school, moving,
  work, love, hard times, beliefs, food, music, the future…), 6 guided questions each.
  Type or talk (transcribed locally, never stored), in any language, and stop whenever
  you like. Each answer becomes a story example in your words (secret answers never do).
  At the end you write a short summary (the local model can draft it from your answers);
  it becomes a story memory the twin can recall.
* **Going deeper:** a short answer to an interview or Daily Question gets one follow-up
  ("You said "Bread". Why did that matter to you?"). When something you say now doesn't
  match what you said before ("In March you said you live in Leipzig, now Berlin"), Home
  asks kindly whether it changed; your answer keeps memory true and becomes correction
  data. **People** lists the people in your life with roles; names stay on this computer
  and are replaced by roles ("my sister") in every training example, including people
  you added or removed by hand. The twin asks about them one at a time.
* **Writing Practice:** Practice shows 3 everyday messages a day (a landlord's email, a
  friend's WhatsApp, a recruiter on LinkedIn…), adapted to your job and city once the twin
  knows them. You write the reply yourself; each reply becomes a gold "style" example in
  your own words, with no AI involved.

## Future Me (Phase 3)

* **Four modes** on Home (chips or keys 1–4): Companion; **Me Now** writes as you ("how would
  I reply to…"), with "Yes, that's me" / "Not like me" (your fixed version becomes a training
  example); **Future Me** is you in 1–30 years, grounded only in your confirmed facts and active
  goals ("a reflection tool, not a prediction"); **Two Futures** shows one future self per
  option, a summary of values, risks and what to find out first, never a recommendation, and
  saves the decision to your **decision journal**. The twin checks back after 30 days and 6
  months; patterns appear after 5 check-backs.
* **Goals** screen (`g o`): your goals, suggestions from what you keep mentioning (saved only
  when you confirm) and entries linked as suggestions.
* **Daily rhythm:** a 1-minute morning check-in, a short evening reflection that ends with
  "Process today", and a weekly review on the Growth screen. Optional local **reminders**
  (Settings), at most 2 a day, with generic texts.
* **Fully local voice:** Piper voices (natural, CPU) with lip sync from the real audio, live
  captions while you talk, and a **hands-free** mode (Silero VAD) that answers when you pause;
  say "stop" or "halt" to interrupt. Run `make models` once to download the voices.
* `make install-autostart` (optional): starts the backend locked at login and shows reminders
  when the app is closed (systemd user services; `make uninstall-autostart` removes it).
* `make doctor`: checks Python/Node, the keyring, voice/VAD models (checksums), Ollama and its
  model, disk space, backup age and the autostart units, with a fix for each red line.
* Not therapy, not a prediction: distress help in many languages, healthy-use nudges, no
  medical, legal or financial certainty.

## The dataset (Phase 2)

Details in [`docs/DATASET.md`](docs/DATASET.md).

* **Generation:** each processed entry becomes a few training examples in your own words
  (opinions, decisions, habits, stories, style…), checked for faithfulness, voice, PII and
  near-duplicates. Third parties become roles; secrets never appear.
* **Review** (Dataset screen): one card at a time, → approve, ← reject, E edit, S skip, about
  10 a day. Edited examples count double in training.
* **Interview mode** asks about the areas of your life the dataset knows least (coverage map).
* **Import** your own WhatsApp, Telegram, sent mail, notes and Google Keep exports: only your
  own messages become answers; others' messages are anonymized context. Parsed in a sandbox.
* **Twin Test:** 10% of approved examples are held out; a weekly blind test plus an automatic
  score give the Twin Score (0–100).
* **Versions & export:** "Freeze dataset" makes `ds-YYYY-MM-DD-vN` with a manifest; export
  `train.jsonl` + `eval.jsonl` + `manifest.json` (OpenAI/HF chat format) to
  `~/.memory-engine/exports/`, encrypted by default. Open one with `make open-export FILE=…`.
* Also new: change passphrase, recovery kit, weekly backup reminder, correcting memories from
  chat, hybrid keyword + meaning search, cost dashboard, offline chat via the local model,
  keyboard shortcuts everywhere (press `?`).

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
  ai/            client (cap → redact → log → call), ollama_client (local only), prompts,
                 chat (corrections, offline fallback), distress check, cost, costs_report
  daily/         consolidate ("Process today"), style (Style Card), report
  workers/       background job queue (transcribe, embed, extract, import, generate, twin_test)
  dataset/       schema, generator, quality, pii, anonymize, review, snapshot, importers/
  interview/     coverage map, questions
  eval/          eval split, Twin Test
  tools/         open_export (decrypt a dataset export)
  api/           auth, entries, memory, chat, daily, settings, vault, jobs, dataset,
                 interview, imports, twin
frontend/src/
  components/          Avatar, PassphraseMeter, RecoveryKit, CostDashboard, Shortcuts
  pages/               Unlock, Home, Journal, Memory, Dataset (+ Versions), Interview, Import,
                       Twin Test, Growth, Vault, Settings
  lib/                 api client, audio recorder, browser TTS, i18n (EN/DE), strength
```

Models are set in `backend/app/config.py` (`claude-sonnet-5-5` for chat,
`claude-haiku-5-5` for extraction) together with their prices for the spending cap.

## Roadmap

* **Phases 1–6** are done (v0.6). See `CHANGELOG.md` and `docs/specs/`.
* **Phase 7, My Own Model** (later): fine-tuning an open model on your reviewed dataset,
  once Data Health shows about 1,000 approved examples and a GPU is available. The dataset
  is kept training-ready until then.
* **Phase 8, Voice & Face** (later): voice clone and avatar from your recordings, with consent.
