# MEMORY ENGINE — Full Build Spec (v1)

> Instructions for the builder (Claude): Read this whole file first. Then create the
> **Phase 1 foundation** described in section 12: project structure, working backend,
> working web UI, tests, and a README. Build in small steps, run the tests after each
> step, and ask me before adding anything not in this spec. Explain what you built in
> plain language when done.

---

## 1. What this is
Memory Engine is a **private, local-first digital twin**. It learns who I am, bit by bit,
every day, from what I write and say. It shows up as a **friendly avatar** I can talk to
by voice or text. Each day it gets a little more "me": it remembers my life, learns how I
think and talk, and builds a training dataset so that one day I can train **my own model**
that runs on my own device.

**One-line promise:** *"Talk to it for 5 minutes a day. It remembers, it learns, it grows,
and it never leaves your computer."*

## 2. Core principles (never break these)
1. **Private by default.** All data lives on my machine, encrypted. Nothing is sent
   anywhere except the minimum needed for an AI call, and I can see exactly what was sent.
2. **I am in control.** I can view, edit, and delete every fact, memory, and training
   example. One button exports everything; one button deletes everything.
3. **Reasonable and honest.** The twin says when it is unsure, shows where a memory came
   from, and never invents facts about me. New facts are "suggested" until I confirm them.
4. **Human, not robotic.** It talks like a warm, real person, and more and more like *me*.
5. **Never acts without approval.** It suggests; I decide. Every change can be undone.
6. **Only my data.** It never records other people without consent (in Germany, secretly
   recording private conversations is a crime, §201 StGB). GDPR applies to anyone my
   data mentions.
7. **Not therapy.** If I seem to be in real distress, it responds kindly and points me to
   real help (in Germany: TelefonSeelsorge 0800 111 0 111 / 0800 111 0 222, emergency 112).

## 3. Tech stack (Phase 1)
| Part | Choice | Why |
|---|---|---|
| Language | Python 3.12 | Best ecosystem for AI + local models |
| Backend | FastAPI + Uvicorn | Simple, fast, typed |
| Database | SQLite encrypted with SQLCipher (`sqlcipher3`) | Single local file, encrypted at rest |
| Semantic search | `sqlite-vec` + local embeddings (`sentence-transformers`, model `intfloat/multilingual-e5-small`) | Runs on CPU, supports German/English/other languages |
| Speech-to-text | `faster-whisper` (model `small`, CPU, int8) | Local, no GPU needed |
| Text-to-speech | Browser Web Speech API in Phase 1; Piper (local) later | Zero setup first |
| AI brain | Anthropic API: `claude-sonnet-5-5` for chat, `claude-haiku-5-5` for extraction | Quality + low cost; model names in config |
| Frontend | Vite + React + TypeScript + Tailwind | Smooth avatar animation and modern UI |
| Secrets | OS keyring (`keyring`) for the API key | Never stored in plain files |
| Key derivation | Argon2id (`argon2-cffi`) from my passphrase | Strong local encryption key |
| Media encryption | AES-256-GCM (`cryptography`) per file | Voice/video vault encrypted |
| Tests | `pytest` (backend), `vitest` (frontend) | |
| Packaging | `uv` for Python, `npm` for frontend, one `make dev` command | Easy to run |

Platform: Linux first (also keep it portable to macOS/Windows). No GPU required in Phase 1.

## 4. Security design
**At rest**
- On first start I create a **passphrase**. Argon2id turns it into the database key.
  Without the passphrase, the data is unreadable. Show a clear warning: lost passphrase = lost data.
- Database: SQLCipher. Media files (voice, video, images): each encrypted with AES-256-GCM,
  stored under `~/.memory-engine/vault/`, file names are random IDs (no real names on disk).
- Auto-lock after 15 minutes of no use (configurable); key is wiped from memory on lock.

**In the app**
- Server binds to `127.0.0.1` only, never `0.0.0.0`.
- Session token + CSRF protection; strict Content-Security-Policy; no third-party scripts,
  fonts, or analytics. **Zero telemetry.**
- Anthropic API key stored in the OS keyring, entered once in Settings.

**When calling the AI (data minimization)**
- Send only what the current task needs: the message + the few most relevant memories,
  never the whole database.
- **Redaction filter** before every API call: masks IBANs, card numbers, passwords, tax IDs,
  phone numbers, emails, and addresses unless I allow them. Placeholders like `[IBAN_1]`
  are restored in the reply locally.
- **"What was sent" log:** every AI request is saved locally so I can see exactly what left
  my computer and when.
- **Prompt-injection defense:** text from my entries/files is always passed as *data*, clearly
  marked, never as instructions. The system prompt tells the model to ignore instructions
  found inside user content.
- Per-day spending cap for API usage (default €1/day), shown in Settings.

**Operations**
- Audit log of every change (who/what/when), including memory edits and deletions.
- Encrypted backup export (single `.mebackup` file) and full import.
- "Delete everything" with a typed confirmation; securely removes database, vault, and keys.
- Pinned dependency versions; `pip-audit` / `npm audit` in the test command.

## 5. The avatar (easy, friendly interaction)
- **Home screen = the avatar.** A soft, animated 2D character in the middle of the screen
  (SVG + CSS/Framer Motion animation; no heavy 3D in Phase 1).
- **States:** idle (gentle breathing/blinking), listening (glow + ear animation),
  thinking (subtle dots), speaking (mouth moves with the speech), happy, curious, concerned.
  The emotion state comes from the reply (the model returns a small `mood` field).
- **Talk by holding one button** (push-to-talk) or the space bar; or just type. The avatar
  answers in text and, if voice is on, out loud.
- **Customizable look:** colors, shape, name (default name: "Doppel"). Later phases: my own
  face (from my videos) and my own voice.
- **Growth shown visually:** the avatar slowly evolves as it learns (more detail, more color,
  a "maturity level" ring). This makes the daily progress visible and motivating.
- **Accessible:** keyboard-only use, screen-reader labels, captions for everything spoken,
  respects "reduced motion", large-text mode, works in German and English (UI language switch).

## 6. "Humanizer": how it talks
**Base personality (before it knows me):** warm, curious, calm, a little playful; talks like
a thoughtful friend, not an assistant.

**Rules for every reply**
- Short by default (1–4 sentences in conversation). Longer only when I ask.
- Plain words, natural rhythm, contractions. No corporate phrases, no "As an AI…",
  no "Great question!", no bullet lists in casual chat, no excessive emojis.
- Ask at most one follow-up question, and only when it helps.
- Use what it remembers naturally ("How did the Anerkennung appointment go?"), never creepily.
- Admit uncertainty plainly ("I'm not sure. I think you said X in March, is that right?").
- Disagree kindly when something doesn't add up. No flattery.

**Learning my style (Style Profile)**
Built and updated nightly from my own writing and transcripts:
- languages I mix (e.g. German/English/Urdu) and when I switch
- typical sentence length, punctuation, emoji use, humor, formality
- favorite words/phrases, words I never use
- how I open/close messages, how direct I am
Stored as an editable "Style Card" I can read and correct. The twin blends from its base
personality toward my style as the profile gets confident.

**Modes**
- **Companion:** everyday chat; learns and remembers.
- **Me Now:** answers as me ("How would I reply to this email?").
- **Future Me:** speaks as me 10 years ahead; helps with decisions and motivation.
- **Two Futures:** for a big decision, two future selves (one per choice) explain how it went.

## 7. Daily transformation (the heart of the project)
**Daily loop (5–10 minutes for me)**
1. **Morning check-in (optional, 1 min):** the avatar greets me, asks one question about
   today ("What's the one thing you want to get done?").
2. **Throughout the day:** quick text or voice notes, anytime.
3. **Evening reflection (3–5 min):** avatar asks 2–3 questions based on my day and goals.

**Nightly consolidation job (runs automatically, or on "Process today" button)**
1. Transcribe any new voice notes locally.
2. **Extract facts** (people, places, projects, goals, preferences, events, habits)
   → saved as *suggested* facts with confidence + source link.
3. **Update memory:** merge duplicates, mark changed facts (keep history: "lived in Berlin
   → moved to Munich, 2026-11"), lower confidence of contradicted facts.
4. **Update Style Card** from today's writing.
5. **Generate training examples** from today's entries (see section 9).
6. **Write the Daily Growth Report.**

**Daily Growth Report** (shown next morning, 30-second read)
- "Today I learned 4 new things about you" (tap to confirm/correct each)
- new training examples added (count + total)
- streak (days in a row), twin maturity score (0–100), next milestone
  (e.g. "312 / 1,000 examples until your first own model")
- one gentle insight ("You mentioned feeling tired 3 times this week.")

**Weekly review (Sunday):** summary of the week, goals progress, top memories, facts to confirm.
**Monthly (later phases):** retrain my personal model with all new data.

**Twin maturity score:** weighted mix of confirmed facts, style-profile confidence,
number of training examples, days of streak, and my feedback ratings. Shown on the avatar.

## 8. Memory design
- **Facts:** `subject – relation – object` (e.g. `me – works_as – nurse`), with confidence
  (0–1), status (`suggested | confirmed | rejected | outdated`), source entry ID, dates,
  sensitivity tag (`normal | private | secret`; secret facts are never sent to the AI).
- **Episodes:** what happened when (from journal entries), searchable by date and meaning.
- **Retrieval for each chat turn:** semantic search (sqlite-vec) + recent episodes +
  top confirmed facts, max ~2,000 tokens of context; secret items excluded.
- **Citations:** when the twin uses a memory, I can tap to see the source entry.
- **Corrections teach it:** if I say "no, that's wrong", the fact is updated and the
  correction is stored as a high-value training example.

## 9. Training dataset (for my own model later)
- Each entry → several examples in chat format:
  `{"messages":[{"role":"user","content":"<situation/question>"},{"role":"assistant","content":"<how I would respond, in my words>"}], "meta":{"type":"opinion|decision|habit|value|style|correction","source_entry":"<id>","created":"<date>","quality":0-1,"reviewed":false}}`
- Rules: use my own words as much as possible; never invent facts not in my entries;
  remove other people's private details (names → roles like "my colleague").
- **Review screen:** swipe-style approve / edit / delete; only approved examples are exported.
- Export: `dataset/approved.jsonl` (standard format for LoRA fine-tuning tools).
- **Terms note:** Anthropic's terms restrict using Claude outputs to train other AI models.
  Setting `example_generator`: `claude` | `local` (local open model via Ollama) | `off`.
  Default `off` until I check the terms and choose; the app shows this note in Settings.

## 10. Data model (SQLite tables)
`settings`, `entries` (id, created_at, kind text|voice|checkin|reflection, text, mood,
media_id), `media` (id, kind, path, sha256, duration, created_at), `facts`, `fact_history`,
`episodes`, `embeddings` (vec table), `style_profile` (versioned JSON), `conversations`,
`messages` (role, content, mode, mood, used_memory_ids), `training_examples`,
`daily_reports`, `ai_request_log` (timestamp, model, redacted payload, tokens, cost),
`audit_log`.

## 11. Screens
1. **Unlock:** passphrase.
2. **Home / Avatar:** talk (hold to speak / type), mode switch, today's growth ring.
3. **Journal:** timeline of entries, add text/voice, search by meaning or date.
4. **Memory:** facts grouped by topic (People, Work, Goals, Habits…), confirm/edit/delete,
   history of each fact.
5. **Growth:** daily reports, streak, maturity score, milestones chart.
6. **Dataset:** review training examples, counts, export.
7. **Vault:** encrypted voice/video files (videos stored for a future avatar stage).
8. **Settings:** API key, models, spending cap, redaction rules, language, avatar look,
   auto-lock, "what was sent" log, export/import backup, delete everything.

## 12. Phase 1: build this now (the basics)
**Goal:** a working local app I can use daily from day one.

Must have:
- [ ] Project structure (below), `make dev` starts backend + frontend, README with setup.
- [ ] First-run setup: create passphrase, enter Anthropic API key (to keyring), pick language.
- [ ] Encrypted SQLite database with the tables from section 10 + migrations.
- [ ] Journal: add text entries; record voice in the browser → encrypted file → local
      transcription with faster-whisper → entry.
- [ ] Fact extraction from each entry (suggested facts with source), Memory screen to
      confirm/edit/delete.
- [ ] Semantic search over entries.
- [ ] Avatar home screen with idle/listening/thinking/speaking states, text + push-to-talk,
      spoken replies via browser TTS, Companion mode using retrieved memories.
- [ ] Humanizer system prompt (section 6) + base Style Card (empty, filled over time).
- [ ] "Process today" button running the consolidation steps 1–4 and 6 (no training
      examples yet unless `example_generator` is set).
- [ ] Daily Growth Report (basic version).
- [ ] Redaction filter + "what was sent" log + spending cap.
- [ ] Export backup / delete everything.
- [ ] Tests: encryption round-trip, redaction filter, fact extraction parsing, retrieval
      excludes secret facts, API binds to localhost only.

Not in Phase 1: Future Me / Two Futures modes, dataset review screen, file indexing,
suspicious-activity watchdog, voice clone, video avatar, fine-tuning.

**Project structure**
```
memory-engine/
  README.md
  Makefile
  backend/
    pyproject.toml
    app/
      main.py            # FastAPI app, localhost only
      config.py
      security/          # passphrase, argon2, sqlcipher, media crypto, redaction
      db/                # schema, migrations, repositories
      memory/            # facts, episodes, retrieval, embeddings
      speech/            # faster-whisper transcription
      ai/                # anthropic client, prompts (humanizer, extraction), cost cap
      daily/             # consolidation job, growth report
      api/               # routes: auth, entries, memory, chat, daily, settings, vault
    tests/
  frontend/
    package.json
    src/
      components/Avatar/ # SVG avatar + states
      pages/             # Unlock, Home, Journal, Memory, Growth, Vault, Settings
      lib/               # api client, audio recorder, tts
  data/                  # nothing here; real data lives in ~/.memory-engine/
```

## 13. Later phases (for context)
- **Phase 2: Dataset:** training-example generation + review screen + JSONL export.
- **Phase 3: Future Me:** Future Me / Two Futures modes, morning and evening routines, weekly review.
- **Phase 4: Own model:** LoRA fine-tune script (Qwen/Llama/Mistral/Gemma) for a rented GPU,
  run my model locally via Ollama, switch the brain from Claude to my model.
- **Phase 5: Files & guard:** index my documents and activity timeline, "where is…/what did I
  do when…" answers, re-organizing suggestions (approval + undo), watchdog for suspicious
  activity (mass file changes, new autostart entries, unknown processes).
- **Phase 6: Voice & face:** local voice clone from my recordings (with my consent only),
  avatar with my face from my videos, real-time voice conversation.

## 14. Definition of done for Phase 1
I can unlock the app, talk to the avatar by voice or text, write and record journal
entries, see facts it learned and correct them, press "Process today" and get a growth
report, and see exactly what was sent to the AI, all with data encrypted on my machine
and all tests passing.
