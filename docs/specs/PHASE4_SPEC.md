# MEMORY ENGINE: Phase 4 Spec: "Capture Everything" (v0.4)

> Instructions for the builder (Claude): Phases 1–3 are merged on `main`.
> Read `docs/specs/` (MEMORY_ENGINE_SPEC, PHASE2_SPEC, PHASE3_SPEC) and this file
> completely, and save this file as `docs/specs/PHASE4_SPEC.md` in step 0.
> Do **section 0** first. Then build Phase 4 in the order of section 12, one branch and
> pull request per step, following the Git rules of Phase 2 section 10 (plus section 11
> here). Ask me before adding anything not in these specs. When done, explain in plain
> language what changed.

---

## 0. Housekeeping and new roadmap

**Decision: training my own model is postponed.** I have no GPU, and the model is only
as good as my data. The goal now is to make the engine excellent and to **collect as
much good data from me as possible, with as little effort as possible.** Training comes
later, when the dataset is big enough (see section 13).

New roadmap (update `docs/ARCHITECTURE.md`, README, and the "Looking ahead" parts):
- **Phase 4: Capture Everything** (this file): more ways to capture, better data, every screen better.
- **Phase 5: Files & Guard**: index my documents and activity timeline, re-organizing
  suggestions with undo, suspicious-activity watchdog. (Also a new data source.)
- **Phase 6: My Own Model**: training, when the dataset is ready (≥ 1,000 approved examples).
- **Phase 7: Voice & Face**: voice clone and avatar from my recordings (consent-gated).

Housekeeping:
1. **Tag `v0.3.0`** on the merge commit of PR #26 and create a GitHub release from the
   CHANGELOG (ask me first). From now on, tagging is the last step of every phase.
2. **Autostart robustness:** the systemd unit hard-codes the `uv` path found at install
   time. Use a small wrapper script and check it in `make doctor`.
3. **`make doctor`:** one command that checks Python/Node versions, keyring, models +
   checksums, Ollama reachable + model pulled, Piper/VAD present, disk space, last
   backup age, autostart units. Green/red lines with a fix for each red one.
4. Remove or clearly mark as "later" anything in the docs that suggests training is
   available now.

## 1. Goal of Phase 4
**Capturing my life should take seconds, from anywhere, and the data should be the best
possible quality for my future model.** At the end of Phase 4:
- I can capture a thought in under 5 seconds: from any app on my computer, from my
  phone, by voice, by photo, by one tap
- the app actively and playfully draws out who I am (life story, opinions, writing
  exercises), not just waits for me to write
- every piece of data is cleaner, tagged, and as much as possible **in my own words**
- a Data Health screen shows how my dataset is growing and where it's weak
- every existing screen is reviewed and improved

## 2. Capture from anywhere (less friction = more data)

**2.1 Quick capture on the computer**
- **Global hotkey** (default `Ctrl+Alt+Space`, configurable): opens a tiny always-on-top
  capture window (text field + hold-to-talk mic + "attach photo"). `Enter` saves and
  closes. Implemented as a small local helper (desktop shortcut → opens
  `http://127.0.0.1:8765/capture` in an app-style window), with setup in `make install-hotkey`.
- If the app is **locked**, quick captures are still accepted into an **encrypted inbox**
  (see 2.4) and processed after unlock. Capturing never requires the passphrase; reading does.
- **CLI:** `me note "text"`, `me voice` (records until Enter), `me photo <file>`. Same inbox.

**2.2 Capture from my phone (without any cloud)**
- **Phone inbox via Syncthing** (peer-to-peer sync, no cloud server): I record voice
  memos, write notes or take photos on my phone into a synced folder; the app watches
  `~/.memory-engine/inbox/phone/`, imports new files, then deletes them from the
  synced folder after a successful import (so they don't stay on the phone).
  - Setup guide in the app (Syncthing on Android/iOS: Möbius Sync), step by step with screenshots.
  - Files on the phone/in transit are not encrypted by us: the guide says so plainly
    and recommends phone encryption + screen lock. Imported files are encrypted
    immediately and the originals removed.
- **Later (not Phase 4):** a phone PWA over the local Wi-Fi with pairing code + TLS.
  Write this down in `docs/` as a future idea; do not build it now (the app stays
  localhost-only).

**2.3 Capture types**
- **Text** (exists), **voice** (exists), and new:
- **Photo journaling:** a photo + optional caption. A **local vision model via Ollama**
  (e.g. `qwen2.5vl`/`llava`/`moondream`; builder: pick the best small one available at
  build time) writes a short description; the twin then asks one question about it
  ("Who's this with? Why did you take it?"). My answer is the valuable part. Photos are
  encrypted in the vault; EXIF location is stripped unless I allow it.
- **Talk walk:** a long free-talk recording (up to 30 min, e.g. while walking). Local
  transcription, then automatic splitting into topics → several entries, each tagged.
- **Link/quote save:** paste a link or quote + "what I think about it" → entry. The app
  never fetches the link (no network); it saves the text I pasted.
- **Calendar import (.ics file):** past events as timeline anchors ("what did I do in
  March?"); the twin can ask about past events in reflections. Import only; no sync.

**2.4 Encrypted inbox (works while locked)**
- Inbox items are encrypted with a separate **inbox public key** (X25519 sealed box,
  e.g. `pynacl`): anything can *write* to the inbox without the passphrase, only the
  unlocked app (which holds the private key, stored in the key slots) can *read* it.
- After unlock: items are processed in the worker queue (transcribe, describe, extract,
  generate) with a small "3 new captures processed" note.

## 3. Collection modes that draw me out (more data, better data)

**3.1 Life Story (autobiography interview)**
- Chapters: childhood, family, school, friends, moving/migration, studies, work,
  love/relationships, hard times, proud moments, beliefs, places, food, music, future.
- Each chapter: 5–15 guided questions, voice or text, can pause and resume. Progress
  per chapter ("Childhood: 60%").
- At the end of a chapter: a short written summary in my words that I can edit →
  becomes a "story" memory and many high-quality examples.
- Language: I answer in whatever language I want (mixing is fine).

**3.2 Opinion Cards ("this or that", 2 minutes)**
- Fast cards: a statement or a choice ("Tea or coffee?", "Rules are there to be broken",
  "Would you move abroad for a job?"). Tap agree/disagree/choice, then **optionally** say
  one sentence why. 20–30 cards in 2 minutes.
- Builds a **values and preferences profile** (shown as a page I can edit). Cards with
  a "why" become examples; taps alone go to the profile (not the dataset).
- Card bank in EN/DE, plus new cards generated locally from weak coverage areas.

**3.3 Writing Practice ("how would you reply?")**
- Realistic scenarios: an email from a landlord, a WhatsApp from a friend, a LinkedIn
  message, a complaint, a birthday message. **I write the reply myself.**
- These are the **best training data possible**: 100% my own words, no generator
  involved (no terms issue). Marked `type: style`, `source_kind: practice`, `gold: true`.
- 3 scenarios a day ≈ 3 minutes. Scenarios adapt to my life (from facts: my job, my city).

**3.4 Daily Question**
- One deep, interesting question per day on Home ("What's a smell that takes you back
  to childhood?"). Never repeats. Rotates across coverage areas. Answer in 30 seconds.

**3.5 Smarter interview and reflection**
- Follow-up questions go deeper on short answers ("Tell me more: why did that matter?").
- The twin notices **contradictions** with earlier answers and asks kindly ("In March you
  said X, now Y. Did something change?") → this creates `correction` data and keeps
  memory true.
- Asks about **people** in my life one at a time ("Tell me about your sister"), building
  a people map (stored as roles + names locally; names never go into examples).

## 4. Better data quality

- **Own-words ratio:** every example is tagged by how it was made: `own_words`
  (practice, direct answers, my imported messages), `light_edit`, `generated`. Data Health
  shows the ratio; target: ≥ 60% own words. Generation prompts keep my exact phrasing
  even more strictly; a check rejects answers that paraphrase too much (similarity to
  the source below a threshold).
- **Context with every entry:** automatic tags: topics, people (roles), mood, place (only
  if I give it), time of day, language. Shown as editable chips on each entry.
- **Duplicate and near-duplicate entries** (e.g. the same thought captured twice) are
  merged with my OK.
- **Short/empty entries** ("ok", "tired") are kept as mood data but not used for examples.
- **Sensitive auto-tagging:** health, money, legal, relationships, other people's
  secrets → suggested `private`/`secret` tag; I confirm. Secret never leaves the machine,
  never enters examples.
- **Review got smarter:** the review queue shows the most valuable examples first
  (gold, weak areas, high quality), and batches similar ones.
- **Dataset format stays training-ready** (train/eval split, snapshots, export) so
  Phase 6 can start any day.

## 5. Data Health screen (replaces the training readiness idea for now)
- Total entries, minutes of voice, photos, approved examples, own-words ratio.
- Growth chart per week, by source (journal, voice, photo, life story, opinions,
  practice, imports, chat).
- Coverage map (exists) + people map + language balance.
- **"Ready to train later" meter:** progress to 300 (trial) and 1,000 (recommended)
  approved examples, with an honest estimate: "At your pace: about N weeks".
- Suggestions: "Your 'work' area is weak. Do 3 Writing Practice scenarios about work?"
  (one tap to start).

## 6. Make every part better (UX audit)
Go through **every screen** (Unlock, Home, Journal, Memory, Goals, Growth, Dataset,
Dataset Versions, Interview, Import, Twin Test, Vault, Settings, Settings Security) and
improve each against this checklist. One PR per group of screens, with before/after
screenshots.

Checklist per screen:
- **First use:** a friendly empty state that explains in one line what this is and
  offers the first action.
- **Speed:** opens in < 300 ms with 10,000 entries (pagination/virtual lists, indexes).
- **Errors:** every error says what happened and what to do, in plain words (EN/DE).
- **Undo** for every destructive action.
- **Keyboard:** everything reachable, shortcuts listed in the `?` overlay.
- **Search:** global search (`Ctrl+K`) across entries, memories, goals, decisions,
  examples, by meaning and by word.
- **Layout:** works from 360 px (phone width) to wide screens; dark mode + light mode
  (follows system, can override).
- **Language:** full German translation, no English leftovers; date/number formats per locale.
- **Accessibility:** contrast AA, focus visible, screen-reader labels, captions.
- **Consistency:** same buttons, spacing, wording everywhere (small design system:
  `components/ui/`).

Specific improvements:
- **Onboarding:** a 3-minute guided first session: name, avatar look, language, first
  voice note, 5 opinion cards, first Daily Question. Ends with "Your twin learned 6
  things about you."
- **Home:** a "Today" panel: Daily Question, today's capture count, one suggested 2-minute
  activity (review / cards / practice / life story), streak.
- **Journal:** timeline with filters (source, people, topic, mood), calendar view,
  "on this day" (one year ago).
- **Memory:** people map view, fact timeline, merge duplicate facts.
- **Avatar:** reacts when something is captured ("Got it."), celebrates milestones in
  data health.
- **Notifications:** the daily reminder can suggest the activity that helps the weakest area.

## 7. Engine improvements
- **Search quality:** better chunking of long entries (talk walks, life story), hybrid
  search tuned on the synthetic test set, results show *why* they matched.
- **Memory quality:** fact confidence decays slowly if never confirmed; "still true?"
  questions for old facts in reflections.
- **Worker queue:** priorities (quick captures first), retry with backoff, a jobs panel.
- **Performance budget:** test with a synthetic profile of 10,000 entries + 5,000 examples;
  CI fails if key endpoints get slower than the budget.
- **Backup:** automatic encrypted backup to a folder I choose (e.g. an external drive),
  weekly; restore test in CI.

## 8. Security and privacy additions
- Inbox uses public-key encryption: writing without the passphrase, reading only unlocked.
- Hotkey window and CLI only talk to `127.0.0.1`; the capture endpoint accepts only
  inbox writes (no reads) without a session, size-limited, rate-limited.
- Syncthing folder: imported files are deleted after successful import; the app warns
  if the folder holds files older than 24 h.
- Photo EXIF (GPS, device) stripped by default.
- Vision model runs locally via Ollama; no photo ever goes to Claude unless I explicitly
  send it in a chat (and then it's logged in "what was sent").
- New data sources are covered by export, backup and delete-everything.

## 9. Data model changes
New tables: `inbox` (id, received_at, source hotkey|cli|phone, sealed_blob, status),
`life_story_chapters`, `life_story_answers`, `opinion_cards`, `opinion_answers`,
`values_profile` (versioned), `practice_scenarios`, `practice_answers`,
`daily_questions`, `people` (id, role, display_name local only, notes),
`entry_tags` (entry_id, kind topic|person|mood|place|language, value, status
suggested|confirmed), `calendar_events`.
`entries.kind` gains `photo | talk_walk | link | life_story | opinion | practice | daily_question`.
`training_examples` gains `origin_quality` (`own_words | light_edit | generated`) and `gold`.
`training_examples.source_kind` gains `practice | life_story | opinion | photo`.

## 10. Code structure (new parts)
```
backend/app/
  capture/        # inbox (sealed box), hotkey endpoint, cli, syncthing watcher, photo, talk-walk splitter, ics
  collect/        # life_story.py, opinions.py, practice.py, daily_question.py, followups.py, contradictions.py
  quality/        # own_words.py, tagging.py, sensitivity.py, dedupe_entries.py
  health/         # data health metrics + estimates
cli/me            # small CLI (`me note`, `me voice`, `me photo`)
frontend/src/
  pages/  Capture.tsx  LifeStory.tsx  Opinions.tsx  Practice.tsx  DataHealth.tsx  People.tsx  Onboarding.tsx
  components/ui/   # shared design system
```

## 11. Git additions for Phase 4
- Branches `phase4/NN-short-name`; version `v0.4.0` at the end.
- `.gitignore`: add `inbox/`; test fixtures use only the synthetic profile "Alex Beispiel".
- CI: performance budget test with the synthetic 10k profile; restore-from-backup test.
- Each UI PR includes before/after screenshots. I review and merge; no direct commits
  to `main`, no force-push.

## 12. Build order (one PR each)
0. Tag `v0.3.0` (after my OK), roadmap update in docs, autostart wrapper, `make doctor`.
1. Synthetic profile generator (10k entries) + performance budget test.
2. Encrypted inbox + capture endpoint + CLI.
3. Global hotkey capture window.
4. Phone inbox via Syncthing (watcher + setup guide).
5. Photo journaling (local vision model, EXIF strip) + link/quote save.
6. Talk walk (long recording, topic splitting) + calendar import.
7. Daily Question + Opinion Cards + values profile.
8. Writing Practice (gold examples).
9. Life Story chapters.
10. Smarter follow-ups, contradictions, people map.
11. Data quality: own-words ratio, tagging, sensitivity, entry dedupe, smarter review order.
12. Data Health screen.
13. Onboarding + Home "Today" panel + global search.
14. UX audit, screen group A: Unlock, Home, Journal, Memory, Goals.
15. UX audit, screen group B: Growth, Dataset, Versions, Interview, Import, Twin Test, Vault, Settings.
16. Engine improvements (search, memory decay, queue priorities, auto-backup).
17. Docs, CHANGELOG, `make doctor` updated, tag `v0.4.0` after my OK.

## 13. Training: postponed (kept for Phase 6)
- No training code in Phase 4. No GPU needed for anything in Phase 4.
- When Data Health shows ≥ 1,000 approved examples (or I decide to try at 300), we
  write the Phase 6 spec: base model choice (e.g. a multilingual open model), training on
  a rented GPU (EU region, encrypted, wiped after) or a GPU I own, local packaging with
  Ollama, evaluation with the Twin Test and a privacy/memorization check before use.
- Until then: keep the dataset clean, reviewed, and training-ready.

## 14. Tests that must exist
- inbox: write works while locked, read fails while locked, items processed after unlock
- capture endpoint without session can only write, is size- and rate-limited
- Syncthing watcher imports, encrypts, then deletes originals; ignores partial files
- EXIF GPS is stripped by default
- vision model calls go only to local Ollama
- talk-walk splitter produces sensible topic segments on fixtures
- practice answers become gold `own_words` examples without any generator call
- opinion taps without "why" never become examples
- secret-tagged entries never become examples; names from the people map never appear
  in examples
- contradiction detection on fixtures
- performance budget on the 10k profile
- backup → restore round-trip

## 15. Definition of done for Phase 4 (v0.4.0)
- I can capture a thought in under 5 seconds from anywhere on my computer, even when the
  app is locked, and from my phone through Syncthing.
- Photos, talk walks, links and calendar events become entries.
- Life Story, Opinion Cards, Writing Practice and the Daily Question work and feel fun.
- Data Health shows my growth, own-words ratio and "ready to train later" progress.
- Every screen passed the UX checklist (before/after screenshots in the PRs).
- Works smoothly with 10,000 entries. CI green, docs updated, `v0.4.0` tagged.
