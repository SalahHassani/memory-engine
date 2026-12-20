# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow the phases
(Phase 1 = 0.1.x, Phase 2 = 0.2.x, …).

## [Unreleased]

## [0.6.0] - 2026-12-20

This release includes Phases 4–6. Capture entries from a phone or desktop,
search indexed files, review changes on the timeline and organize files with undo.

### Fixed (Phase 6 steps 10–11)
- Playwright waits for the unlock response and distinguishes Lock from Unlock.
- With the frontend installed, GET /api/capture now returns 405 and lists POST
  as the allowed method. Missing API paths still return 404.

### Review scope
- Security regression tests, dependency audits and repository policy checks passed.
  The full automated source security review remains outstanding.

### Security (Phase 6 step 12)
- Added `make security` and CI checks for restricted paths, direct Anthropic SDK imports and expected CI steps.
- Git now ignores keyfile.json, backend/uv.lock and Git bundles.

### Security (Phase 6 step 9)
- Review by hand of the Phase 6 checklist (see docs/SECURITY.md); `pip-audit` and `npm audit`
  clean. Fixed: the server log keeps query strings (search text) out; opening a program or
  script from search shows its folder instead of running it; photo captions and decision
  options are now inside the prompt-injection guard tags.

### Added (Phase 6 step 8)
- Guard: alert when one of your programs starts listening on a network port (`/proc/net`,
  own processes; info if only this computer can connect, warning otherwise).
- Alerts of one kind found in one run are grouped (20 risky downloads = one alert); "This was
  me" ignores every member. Migration 31.
- Quarantine button on risky downloads: moves the files into a locked folder, Restore puts
  them back without overwriting.

### Added (Phase 6 step 7)
- Claude example generation goes through the Message Batches API (half price, results within
  24 h), with the same redaction, daily cap and request log; "Saved this month" on the Cost
  page; can be turned off in Settings. Migration 30.
- Battery saver: on battery, heavy jobs (file indexing, embeddings, generation, batch
  collection) wait for power; can be turned off.

### Added (Phase 6 step 6)
- File organizer (Settings → Files & capture → Organize files): rule-based suggestions to move
  documents by type ("Move 12 × payslip to Finance/Payslips/2026") and to rename unclear names
  ("scan_001.pdf" → "2026-03 Lohnabrechnung.pdf"). Grouped preview, pick per group or per file,
  confirm, then "Undo" in the toast or "Undo last organize" later.
- Safety: never deletes, never overwrites (no-replace move; a free name like "(2)" if taken),
  never touches secret files or folders that hold them or excluded places, stays inside the
  same watched folder, applies only server-made suggestions (ids, not paths), skips files that
  changed since indexing. No AI involved. Migration 29 adds the undo log.

### Added (Phase 6 step 5)
- Timeline page (About me → Timeline): entries, files, key dates (documents and calendar) and
  guard alerts on one line, grouped by day, upcoming days marked, with type filters and
  "30 more days back". Secret entries show without their text.
- Weekly "what changed" card: entries, new facts, finished goals and new files with count-up
  numbers and the difference to last week, mood trend, the next 14 days, new guard alerts.
- Weekly summary: written by the local model by default ("Weekly summary" in model routing can
  switch it to Claude); built only from non-secret items; no silent switch when the local
  model is off. `GET /api/insights/timeline`, `GET /api/insights/weekly`, `POST /api/insights/weekly/summary`.

### Added (Phase 6 step 4)
- Desktop app (`desktop/`, Tauri 2): one window around 127.0.0.1:8765 with a tray (Open,
  Quick capture, Guard status, Lock now, Start on login, Quit), one instance only, closes
  to the tray, a start page while the backend isn't running, and app icons.
- `make desktop`, `make desktop-build`; CI builds the `.deb` and AppImage. Guide: docs/DESKTOP.md.
- Settings opens a group from the address (`#/settings/privacy`); the page locks on the tray's
  "Lock now" event.

### Added (Phase 6 step 3)
- New app shell: a sidebar on wide screens (search button with Ctrl K hint, every page visible in groups,
  theme / shortcuts / Lock at the bottom); on phones a top bar plus a bottom bar (Home, Journal, Search,
  More), where More opens the full menu as a bottom sheet.
- Settings: five groups as tabs (AI & costs, Privacy & security, Files & capture, Language & look,
  Backup & data) and a settings search across all groups (EN and DE words, accents ignored).
- Browser test that visits every page at 1280 px and 360 px: one heading, no sideways scroll, no
  serious accessibility issue.

### Changed (Phase 6 step 3)
- One orange main action per screen: card, edit and Settings buttons are normal buttons now.
- Selected choices (language, import source, answers) use a quiet blue tint instead of orange.
- Dataset, Opinions and Memory view switches use the shared tabs; tabs scroll inside their row.
- Faint see-through text replaced with the readable gray; Memory dropdowns have labels; Home has a
  heading for screen readers.

### Added (Phase 6 step 2)
- Shared components in `components/ui`: Button (variants, small size, busy state, type
  "button" by default), Field/TextInput/TextArea/Select (label above, hint and error wired
  to screen readers), Card, Skeleton, Popover and Menu (grow from their button, arrow keys,
  Escape returns focus), Dialog on native `<dialog>` with `useConfirm()` (destructive: Cancel
  has focus, red button kept apart), Toast with `useToast()` (errors stay, others fade,
  pause on hover), Tabs (arrow keys, roving focus, sliding highlight). One `UIProvider`
  mounts confirm and toasts for the whole app. Keyboard and accessibility tests for all.

### Changed (Phase 6 step 2)
- Removing a watched folder and importing a backup ask with the new confirm dialog instead
  of the browser's `window.confirm`.
- Journal: the Timeline/Calendar switch is a quiet tab control instead of two buttons (one
  orange), so "Save entry" is the only main action on the screen.

### Added (Phase 6 step 1)
- Design system (`frontend/src/styles/tokens.css`): steel/ice-blue/fire-orange palette in
  OKLCH with one hue per family across all shades, blue-tinted neutrals, semantic colours
  for light and dark, thin layered shadows tinted with the steel hue, radii, motion
  durations and easings. The only place for raw values.
- Noto Sans (variable) and Noto Sans Mono bundled with the app (no font requests to the
  internet; never inlined as `data:` so the CSP stays strict). Code and codes use the mono
  font with tabular, clearly marked zeros.
- Shared motion presets (`lib/motion.ts`): ease-out entrances, shorter exits, popovers
  from 0.95, 30 ms list stagger, press scale 0.97, icon crossfade, success pulse, error
  shake, and a reduced-motion helper that keeps only fades.
- Contrast test: every semantic text/background pair meets WCAG AA in light and dark
  mode; scales keep one hue. Browser test: Home has no serious accessibility issues in
  dark mode too.
- Development-only token page (`npm run dev`, then `/#/dev/tokens`); not in the build.

### Changed (Phase 6 step 1)
- All pages use the new palette (old indigo/red/amber/green classes renamed to
  accent/danger/warn/ok). Error and warning text now adapts to dark mode. Charts use the
  chart tokens. Cards use a soft shadow instead of a border (a quiet edge in dark mode).
  Buttons press to 0.97 and their labels don't wrap. Reduced motion keeps fades only.

### Added (Phase 6 step 0)
- Phase 6 spec (`docs/specs/PHASE6_SPEC.md`): real app, design system, insights,
  organizer, guard+; design standards are a toolbox, used only where they fit.
- Browser smoke tests (Playwright): setup, unlock, write an entry, find it with Ctrl+K,
  against the real backend on a throwaway data folder; axe accessibility check (no serious
  WCAG A/AA issues) on the setup screen and Home. New CI job `e2e`; `npm run test:e2e`.
- `MEMORY_ENGINE_EMBEDDER=hash` switch so browser tests never download a model.

### Fixed (Phase 6 step 0)
- Primary button contrast: white on `#5b6ee1` was 4.4:1, now `#5266dc` (4.9:1, WCAG AA).

### Added (Phase 5 step 5)
- Guard alerts: a banner on Home for new alerts and a "Security guard" section in Settings
  (status, history). Each alert says what happened and what to do. "This was me" adds the
  alert to the guard's ignore list so it doesn't come back; "Got it" and "Dismiss" just
  mark it. API: `GET /api/guard/events`, `POST /api/guard/events/{id}`, `GET /api/guard/status`.
- PRIVACY and SECURITY docs cover files, document sensitivity and the guard.

### Added (Phase 5 step 4)
- Guard process (`python -m app.guard`, `make install-guard`: systemd user service, no
  root, low priority). Every minute it checks for: many files changing at once or text
  files turning into random-looking data or ransomware-like names in watched folders
  (high alert); new autostart entries, systemd user units, crontab or changed shell
  start-up files; a changed `~/.ssh/authorized_keys` (high); risky downloads (double
  extensions like `rechnung.pdf.exe`, macro Office files, programs/scripts). The first run
  only records a baseline.
- Alerts are sealed into the Phase 4 inbox (works while the app is locked; the guard never
  opens the database) and land in `guard_events` after unlock (migration 27). The desktop
  notification is generic. The guard reads two plain files: `guard.json` (watched folder
  paths, ignore list, kept in sync by the app) and `guard_state.json` (hashes only).

### Added (Phase 5 step 3)
- Document understanding (`files/understand.py`): document type from keywords tuned for
  life in Germany (contract, payslip, tax, invoice, insurance, ID/residence permit, bank,
  medical, certificate, authority letter, CV). IDs, bank and medical documents are
  `secret` (never to Claude, never in chat context); payslips, tax, contracts and similar
  are `private`.
- Key dates from the wording ("gültig bis", "bis zum", "Kündigungsfrist", "fällig", and
  English cues), only future dates. If the "documents" route allows a model (local by
  default, only when Ollama is ready), it adds a short summary and may find more dates.
- "Coming up" card on Home: confirmed dates with days left; dates found in documents are
  suggested ("Remind you?") until I confirm or dismiss them (migration 26: `doc_dates`).

### Added (Phase 5 step 2)
- File index (migration 25: `files`, `file_chunks`, `file_fts`): watched folders are
  indexed in the background when added and refreshed every 10 minutes while unlocked.
  Incremental: unchanged files (size + mtime) are skipped, touched-but-same files (hash)
  are not re-read, deleted or excluded files leave the index.
- Hybrid file search (word matches + meaning, fused by rank): `/api/files/search` and a
  "Files" group in Ctrl+K; picking a file opens it in the desktop's default app.
- Chat knows *where* matching files are (name, type, folder, date), never their contents
  and never secret files.

### Added (Phase 5 step 1)
- Watched folders (Settings → "Folders your twin may read"): pick folders (Documents,
  Desktop, Downloads are suggested), see how many readable files each holds, choose
  "read contents" and "watch for danger" per folder, remove a folder (its index goes too).
- Hard exclusions that can't be turned on: SSH/GPG keys, password stores and managers,
  browser profiles, `.env`, key files, this app's data. Git internals, dependency folders,
  caches, hidden files, symlinks and files over 50 MB are skipped.
- Text extraction in an isolated, limited process: PDF (text layer, scanned pages via
  `pdftoppm` + Tesseract when installed), DOCX, ODT, TXT/MD/RTF/CSV, EML, JPG/PNG (OCR).
  Broken files give a clean error. New dependency: `pypdf`.

### Added (Phase 5 step 0)
- Model routing (`ai/routing.py`): one table decides which model does which job (chat,
  learning facts, understanding documents): Claude, the local model, or Auto (local when
  Ollama is ready, else Claude). Fact extraction now defaults to Auto, so it's free and
  private when Ollama runs. Editable in Settings ("Which model does what").
- Idle unloading: Whisper, embeddings, Piper and Silero VAD free their RAM after
  `model_idle_minutes` (default 5, 0 = never); Ollama's `keep_alive` follows the same value.

Phase 4, "Capture Everything" (in progress). Training your own model is postponed to
Phase 6, when the dataset is big enough.

### Changed (Phase 4 step 15, UX audit group B: Growth, Dataset, Dataset Versions, Interview, Import, Twin Test, Vault, Settings, Settings Security)

- Dataset: deleting an example can be undone; errors show inline instead of a browser alert; friendly empty states for "no matches" and "nothing to review".
- Vault: undo for delete, a friendly empty state, translated image labels for screen readers.
- Growth and Dataset Versions: empty states with a first action.
- Settings: a colour scheme choice (system, light, dark); avatar shapes and redaction categories fully translated.
- German: example types, topics, generator names and numbers (1.000) now follow the chosen language.
- More `g` shortcuts in the `?` overlay (Data Health, People, Opinions, Practice, Life Story).

### Changed (Phase 4 step 14, UX audit group A: Unlock, Home, Journal, Memory, Goals)
- Navigation grouped into Capture / About me / Dataset menus (17 pages), with a menu button below 768 px; works from 360 px.
- Dark/light mode follows the system and can be overridden (header button, kept as a UI preference).
- Small design system in `components/ui/` (Button, EmptyState, ErrorNote, UndoBar + `useUndo`). Deleting an entry, a fact or a goal now waits a few seconds with Undo instead of a confirm dialog.
- Journal: filters for source, topic, person (role) and mood, a calendar view with entries per day, "On this day" from earlier years, and paging ("Show older entries", `before_id`). New endpoints `/api/entries-calendar`, `/api/entries-on-this-day`.
- Memory: tabs for Facts, a month-by-month fact Timeline and the People map; duplicate facts ("Leipzig" / "Leipzig, Germany") are offered for merge with undo (`/api/facts-duplicates`, `/api/facts-merge`, `/api/facts-merge/undo`). Style card and field labels translated.
- Home: the avatar says "Got it." when something is captured and celebrates 100 / 300 / 1,000 approved examples; its screen-reader label is translated.
- The in-app daily reminder adds which 2-minute activity helps the weakest life area (it names only the activity, never the area or anything written).
- Friendly empty states for Journal, Memory and Goals.

### Added (Phase 4 step 13)
- Onboarding: a 3-minute first session after setup (name, avatar look, language, first voice note or typed note, 5 opinion cards, first Daily Question), every step skippable, ending with "Your twin learned N things about you." (N is what was actually saved). Existing installs with entries skip it (`onboarding_done` setting).
- Home "Today" panel (`/api/daily/today-panel`): today's capture count, streak, one suggested 2-minute activity (practice, review, opinion cards or a Life Story question), with the Daily Question below.
- Global search (`Ctrl+K`, `/api/search/all`): entries and memories by meaning and word (hybrid retriever), examples by meaning (stored vectors) and word, goals and decisions by word. Arrow keys, Enter opens the page, listed in the `?` overlay. Perf budget covers both new endpoints.

### Added (Phase 4 step 12)
- Data Health screen (`/api/data-health`): totals (entries, minutes of voice, photos, approved examples, own-words ratio against the 60% goal), weekly growth for the last 12 weeks by source (journal, voice, photos, life story, opinions, practice, imports, chat) with a table view, coverage by life area, people map summary (roles only), language balance.
- "Ready to train later" meter: progress to 300 (trial) and 1,000 (recommended) approved examples with an estimate from the last 4 weeks' pace; no estimate when there is no pace yet.
- Up to three one-tap suggestions: write more in my own words, a weak area (3 Writing Practice scenarios about it via `POST /api/practice/focus`, or the interview), people without notes.
- Perf budget covers `/api/data-health` and the smart review order.

### Added (Phase 4 step 11)
- Own-words ratio: every example records where its answer came from (`own_words`, `light_edit`, `generated`). Generated answers that paraphrase too much (less than 35% of my words kept) are rejected; my edit turns a generated answer into a light edit. Snapshot manifests report the own-words ratio and gold count; gold examples are weighted ×2.
- Smarter review order (`/api/dataset/examples?order=smart`, used by the Dataset screen): gold practice answers first, then my weakest life areas, similar examples batched together; cards show origin and gold chips.
- Entry tags (migration 23): topic, person (by role, never by name), mood, place, language, time of day, as chips on Journal entries I can confirm, remove or add. Runs as a background job; entries from before are tagged after the next unlock.
- Sensitive suggestions: health, money, relationship text is suggested as private; passwords/PINs, legal matters and confidences as secret. Until I decide, the entry is not used for examples. Very short entries (under 4 words) are kept as mood data only.
- Near-duplicate entries (same text or very similar meaning within a week) are offered for merge with Keep both / Merge, and a merge can be undone.

### Added (Phase 4 step 10)
- Follow-ups: a short interview or Daily Question answer (< 15 words) gets one deeper question quoting it; interview follow-ups come next in the session (`source: followup`), never a follow-up on a follow-up.
- Contradictions: when a new fact clashes with an earlier one (one-value relations like lives_in, or likes/dislikes the same thing), Home asks "In March you said X. Now you said Y. Did something change?". Changed / earlier is right / both / not now; changed and earlier-is-right update the facts and create a `correction` example (my own words if I write some). Secret facts never trigger it. Fixture: `tests/fixtures/alex_contradictions.json`.
- People page: people from facts plus people added by hand, role, local notes, mentions, remove with undo, "Tell me about Mia, your sister." one person at a time. Every name on the map (hidden ones too) is replaced by its role in generated, own-words and imported examples (migration 22).

### Added (Phase 4 step 9)
- Life Story page: 15 chapters × 6 guided questions (EN/DE), text or local dictation (audio not stored), privacy per answer, pause/resume, progress per chapter. Answers become entries and own-words `story` examples (`source_kind: life_story`, secret answers excluded). Chapter summary (optional local draft) becomes an episode ("story" memory), an example tagged own_words / light_edit / generated depending on how much I changed the draft, and an entry for the generator (migration 21).

### Added (Phase 4 step 8)
- Writing Practice page: 3 realistic messages a day (email, WhatsApp, LinkedIn, SMS, note; EN/DE bank of 15 each), filled with my job and city from facts. My reply becomes a gold `style` example (`source_kind: practice`, `origin_quality: own_words`, no generator call). New scenarios from the local model (Ollama only) when the bank runs low (migration 20).

### Added (Phase 4 step 7)
- Daily Question on Home: one a day, never repeats (also not an interview question), rotates across coverage areas (weakest first, no area twice a week), EN/DE bank, then new ones from the local model. Answers are journal entries.
- Opinion Cards (Opinions page): fast statement/choice cards with a 2-minute timer and arrow keys. Taps go only to the values profile; a "why" becomes an entry and an own-words example (`source_kind: opinion`, no generator). Local model (Ollama only) writes new cards for weak areas when the bank runs low.
- Values profile (Opinions → My values): editable, removable with undo, versioned.
- Training examples gain `origin_quality` (own_words / light_edit / generated) and `gold`; source kinds `practice`, `life_story`, `opinion`, `photo`; generator `none` for own-words examples (migration 19).

### Added (Phase 4 step 6)
- Talk walk: Journal → 🚶 Talk walk (up to 30 min) or any voice memo of 5+ minutes. Transcribed locally, then split into one entry per topic (TextTiling on the local embeddings + spoken cue phrases like "anyway" / "übrigens"), each with part number and a first topic tag. No AI call.
- Calendar import (.ics) on the Import page: past events only, once each; title, time, place and notes kept, attendees and organisers never stored; recurring events imported once. The evening reflection asks about today's (or yesterday's) event.
- `calendar_events` table (migration 18).

### Added (Phase 4 step 5)
- Photo journaling: a photo + caption becomes a `photo` entry. The photo is re-encoded from its pixels (turned upright first), so all EXIF/XMP metadata is gone; GPS is kept only if you allow it, and only in the entry. A local vision model via Ollama (default `qwen3-vl:4b`) describes it and asks one question; your answer is added to the entry in your own words. Works from the Journal, the hotkey window, `me photo` and the phone folder.
- Link/quote save: a link and/or quote + what you think → `link` entry (the quote is kept as context). Nothing is fetched.
- Entries gain the Phase 4 kinds (photo, talk_walk, link, life_story, opinion, practice, daily_question) and a `meta` column (migration 17, a safe table rebuild with foreign keys off).
- New dependencies: `pillow`, `pillow-heif` (HEIC photos from iPhones).

### Added (Phase 4 step 4)
- Phone inbox via Syncthing: files in `~/.memory-engine/inbox/phone/` (voice memos, `.txt`/`.md` notes, photos) are sealed into the encrypted inbox every few seconds, also while locked, then deleted. Syncthing temp files, hidden files and files still being written are ignored.
- Settings → "Capture from your phone": step-by-step Syncthing / Möbius Sync guide, the folder to share, and a warning when files wait there for more than 24 hours (also shown under the header).
- `docs/FUTURE_IDEAS.md`: the phone PWA over local Wi-Fi, written down for later.

### Added (Phase 4 step 3)
- Quick-capture window at `/capture` (text, hold-to-talk, photo; Enter saves and closes, Esc closes), works while the app is locked.
- `make install-hotkey` / `uninstall-hotkey`: global hotkey (default `Ctrl+Alt+Space`) on GNOME and KDE; prints what to bind elsewhere. `scripts/capture-window.sh` opens an app-style browser window and falls back to a plain dialog + inbox when the app isn't running.

### Added (Phase 4 step 2)
- Encrypted inbox: quick captures are sealed for an inbox public key, so they can be written while the app is locked and only read after unlock. Waiting captures become entries automatically ("3 new captures processed").
- `POST /api/capture` (no session, write-only, size- and rate-limited) for notes, voice and photos.
- `me` command line tool (`cli/me`): `me note`, `me voice`, `me photo`. Falls back to writing into the inbox folder when the app isn't running.

### Added (Phase 4 step 1)
- Synthetic profile "Alex Beispiel" at full size (`app/dataset/synthetic_profile.py`): 10,000 entries (EN/DE, 3 years, all entry kinds, some private/secret), facts, goals and 5,000 training examples, embedded and keyword-indexed like real data. Seeds in about 10 seconds.
- Performance budget: `make perf` (and a CI step) times 15 key endpoints on that profile; each median must stay under its budget (150-250 ms), so the app keeps opening fast as your data grows.

### Added (Phase 4 step 0)
- `make doctor`: green/amber/red checks for Python/Node versions, keyring, voice/VAD models (checksums), Piper, Ollama + model, disk space, last backup age and the autostart units; every red line has a fix.
- Phase 4 spec saved as `docs/specs/PHASE4_SPEC.md`; new roadmap (4 Capture Everything, 5 Files & Guard, 6 My Own Model, 7 Voice & Face) in README and `docs/ARCHITECTURE.md`.

### Changed
- Autostart units call `scripts/autostart.sh`, which finds `uv` at run time, and use `%h` for paths in your home folder. Re-run `make install-autostart` once to switch.
- `.gitignore` also blocks `inbox/`.
- Docs no longer suggest that training is available now; it is marked "later (Phase 6)".

## [0.3.0] - 2026-12-16

Phase 3, "Future Me": four modes (Companion, Me Now, Future Me, Two Futures), goals, a
decision journal that checks back, a daily and weekly rhythm with local reminders, and a
fully local voice conversation (Piper, live captions, hands-free with Silero VAD). Review
fixes from the Phase 2 review come first (0a-0c). Steps are listed newest first.

### Documentation (Phase 3 step 11)
- ARCHITECTURE, PRIVACY, SECURITY and README updated for Phase 3; version 0.3.0.

### Added (Phase 3 step 10)
- Persona eval set: 30 fixed prompts per mode (Companion, Me Now, Future Me, Two Futures) with simple checks: no "As an AI"/"Great question", first person for Me Now and Future Me, length limits, no invented numbers, help shown for distress prompts, no certainty about the future, Two Futures never picks. It runs in CI with the mocked model. `python -m app.eval.persona --yes` runs it against the real models on a throwaway synthetic profile.
- Twin Test with Me Now: the blind test can compare your real answer with a Me Now draft. That gives its own "sounds like you" score, and the Twin Score stays the twin's own number.

### Fixed
- The local distress check now also catches "killing myself". The persona eval found this gap.

### Added (Phase 3 step 9)
- Avatar expressions: proud, thoughtful, surprised (the chat model can choose them) and sleepy (idle between 23:00 and 05:00).
- Idle life: the eyes follow the mouse pointer, the twin looks curious while you type, and the greeting uses your name.
- Twin Score milestones (25/50/75/100) get a one-time ring pulse and a note. Reduced motion is respected throughout.

### Added (Phase 3 step 8)
- Live captions: while you talk, the recording so far is transcribed locally about once a second (`POST /api/stt/partial`, fast Whisper pass), so your words appear as you speak.
- Hands-free mode (Home chip): Silero VAD (local ONNX, downloaded by `make models` with SHA-256 check) detects when you stop talking, the twin answers, then listens again. Saying "stop"/"stopp"/"halt" interrupts it while it speaks. It turns off after 60 s of silence. No audio is stored or leaves the computer.

### Added (Phase 3 step 7)
- Spoken replies with **Piper** (local, CPU): `en_US-lessac-medium` and `de_DE-thorsten-medium`, served as WAV from the backend (`POST /api/tts`). Voice choice in Settings (Piper or the browser's local voices). The browser voice is only a fallback, still with local voices only.
- Lip sync from the real audio: a Web Audio analyser drives the mouth, with simple visemes (closed, open, wide, round).
- `make models` (also run by `make setup`) downloads the voices into `~/.memory-engine/models/` from a pinned revision and checks them (SHA-256 for the models, git blob hash for the small configs). Bad downloads are discarded. `piper-tts==1.3.0` is in the `ml` extra.

### Added (Phase 3 step 6)
- Local reminders: desktop notifications (browser Notification API) while the app is open, with times for the morning check-in, evening reflection and weekly review (Sundays), quiet days and at most 2 a day. Texts are fixed and generic, never private.
- Optional `make install-autostart` (systemd user services, no root): starts the backend locked at login and shows the same reminders via `notify-send` when the app is closed. `make uninstall-autostart` removes it. The schedule lives in the plain file `~/.memory-engine/reminders.json` (times only), so the helper never needs the database.

### Added (Phase 3 step 5)
- Morning check-in (before noon on Home): today's goal next steps, yesterday's report, "the one thing" saved as a check-in entry.
- Evening reflection (from 17:00 on Home): 2-3 questions built locally from today's intention, a goal and the weakest coverage area; answers saved as reflection entries, then Process today runs and a one-line summary is shown.
- Weekly review on the Growth screen: highlights, goal progress, mood trend, new memories, waiting facts/examples, Twin Test due, and Future Me's question. Saved in `weekly_reports` (migration 14).
- Streak also counts days with a finished Twin Test.

### Added (Phase 3 step 4)
- Two Futures mode: one future self per option (2-3), 5 years after choosing, side-by-side cards with tinted avatars, a summary of values, risks and what to find out first, ending with "What does your gut say?". Never recommends an option (no such field; picking sentences are removed).
- Decision journal: save question, options, choice, reason, feeling, expectation and confidence. Check-backs after 30 days and 6 months (configurable via `decision_followup_days`) appear on Home when due. Patterns appear after 5 checked-back decisions. Decisions and answers become `decision` training examples (pending review).

### Security
- Spoken replies only use voices that run on this computer (`localService`); network
  voices like "Google Deutsch" are never used. Without a local voice, replies stay text and
  Settings explains how to install one.
- A wrong passphrase or recovery code no longer locks the running app; the session is only
  replaced after the keys are checked.
- Every user turn in the chat history is now wrapped as `<user_data>`, not only the newest.

### Changed
- Distress check: the local phrase list now also covers Turkish, Arabic, Urdu, Russian,
  Ukrainian, Polish and Spanish (accent-insensitive), and the chat model returns a
  `distress` flag that works in any language. The help card shows if either fires.
  German "ritzen" only counts with "mich/mir" (it also means to engrave).
- The daily spending cap reserves each call's estimated cost before sending (under the
  store lock) and settles it with the real cost afterwards, so parallel calls can't
  overshoot it. Failed calls release their reservation.
- Chat sends the stable part of its system prompt (persona rules, injection guard, Style
  Card) as a cached block (Anthropic prompt caching); memories come after it. Cache reads
  are priced at 0.1x and cache writes at 1.25x the input price in the cost dashboard.

### Added
- Chat modes (Phase 3 step 1): one system prompt per mode in `ai/prompts.py`, all sharing
  the injection guard and the same rules. Four mode chips on Home with keys 1–4 (Future Me
  and Two Futures arrive in later steps). Switching mode starts a new conversation.
- **Me Now** mode: drafts answers as you, in your style, using only your facts. Shows
  "Sounds like you: N%" (Style Card confidence, averaged with the Twin Score once there is
  one), a Copy button, and "Yes, that's me" / "Not like me". Your own fixed version becomes a
  `correction` training example (pending review). Nothing is ever sent anywhere.
- **Goals** screen (Phase 3 step 2): title, why it matters, life area, target date, status
  (active / paused / done / dropped) and a small next step. The twin suggests goals you
  keep mentioning ("You've mentioned … 4 times. Make it a goal?"), built locally from
  goal facts; nothing is saved until you confirm. New entries are linked to active goals
  as suggestions (local embeddings); you confirm or unlink them. Shortcut `g` `o`.
- **Future Me** mode (Phase 3 step 3): your future self, 1–30 years ahead (slider on
  Home, default in Settings), built only from your active goals, confirmed facts and your
  own words. Labelled "a reflection tool, not a prediction"; never states future events as
  facts; no medical, legal or financial certainty. The avatar gets a Future look (silver
  accent, slower and calmer motion, a soft glow, faint smile lines that grow with the years).
- Healthy-use guardrail, on by default: after 40 messages in a day (configurable) Future Me
  gently suggests stepping away and living a little.
- `docs/specs/PHASE3_SPEC.md` (Phase 3 "Future Me" spec).

## [0.2.0] - 2026-12-15

Phase 2, "The Dataset". The tag `v0.2.0` goes on `main` once all Phase 2 pull requests are merged.

### Added
- Repo hygiene: stricter `.gitignore` (personal data can never be committed), pre-commit
  hooks (ruff, mypy, prettier, eslint, gitleaks, large-file check), GitHub Actions CI
  (lint, types, tests with coverage, dependency audits, gitleaks secret scan),
  issue templates, `docs/` with architecture, security, privacy and dataset notes, and the
  Phase 1 and Phase 2 specs under `docs/specs/`.
- Background worker queue (`app/workers/`, `jobs` table, `/api/jobs`): transcription,
  embeddings and fact extraction run in a worker thread with progress, cancel and
  automatic resume after a lock or crash. Saving an entry returns at once; push-to-talk
  transcription no longer blocks the server.
- Local model client for Ollama (`app/ai/ollama_client.py`): only talks to a server on this
  computer, uses the redaction filter and writes every request to the "what was sent" log.
- Generator settings: `local` (Ollama, recommended), `claude` (needs an explicit opt-in
  after the Anthropic terms note) or `off`; model choice, live Ollama status and a one-line
  install guide in Settings.
- Example generation pipeline (`app/dataset/`): new entries and chat messages become 2-6
  chat-format examples each (nightly in the worker, or `POST /api/dataset/generate`).
  Third-party names become roles, secret-tagged facts are masked before the model sees the
  text, and masked values never come back. Automatic quality score (faithfulness incl. a
  model support check, Style Card voice match, near-duplicate check at 0.92, safety);
  below 0.5 an example is auto-rejected but stays visible.
- PII scanner (`app/dataset/pii.py`): IBAN, card numbers, German tax ID / Steuernummer /
  USt-IdNr., ID-card numbers, passwords, API keys and leftover placeholders.
- Dataset screen: one card at a time (→ approve, ← reject, E edit, S skip, swipe on touch,
  undo), source entry on tap, quality and type/topic chips, batch-approve ≥ 0.85 per source
  entry, "Review 10 today" target (counts in the streak), filters (status, type, topic,
  language, generator, quality, date), rejected list, stats bar with progress to 1,000 and
  topic balance. The PII scanner blocks approving an example with a secret; edited examples
  are marked `edited`.
- Fact corrections on the Memory screen are saved as `correction` training examples.
- Coverage map (Interview screen): approved examples per life area (work, family, values,
  money, health, humor, learning, culture, opinions, decisions, childhood, daily life, …);
  weak areas glow and are labelled "needs stories".
- Interview mode (`app/interview/`, `/api/interview`): 5 questions about the weakest areas.
  With a generator on, the model writes fresh follow-ups from what you already said
  (treated as data, redacted, never a repeat); otherwise a built-in EN/DE question bank is
  used. Answers become journal entries and then `interview` examples, with the question as
  context. Questions never repeat. Secret answers are kept out of the dataset.
- Journal check-in can answer one question from the weakest area.
- Importers (`app/dataset/importers/`, Import screen, `/api/import`): WhatsApp (Android/iOS,
  EN/DE), Telegram JSON, notes folders, sent-mail .mbox and Google Keep. Preview with counts,
  date range, "which one is you", people as roles and kept/dropped; background import job
  with progress and cancel; optional "keep original in vault". Only my own messages become
  entries; other people's messages are kept only as anonymized context. Parsing runs in an
  isolated, resource-limited process.

- Twin Test (`app/eval/`, Twin Test screen, `/api/twin`): 10% of approved examples are held
  out (`split = eval`, never back to train); weekly blind test (pick your real answer
  out of two), automatic score (meaning, style, facts), Twin Score 0-100 with a chart over
  time on the Growth and Twin Test screens.
- Dataset versions and export (`app/dataset/snapshot.py`, Dataset → Versions & export,
  `/api/dataset/snapshots`): "Freeze dataset" makes `ds-YYYY-MM-DD-vN` with a manifest
  (counts, generator mix, date range, hash). Export of `train.jsonl` + `eval.jsonl` +
  `manifest.json` to `~/.memory-engine/exports/`, encrypted by default; plain export needs
  a confirmation. Edited examples count twice in `train.jsonl`. `make open-export` opens an
  encrypted export.
- Phase 1 improvements (spec section 8):
  - Change passphrase (Settings) with a strength meter, also at setup. The keys are now
    wrapped by the passphrase, so a change re-wraps them and no data is re-encrypted.
  - Recovery kit: optional printable recovery code at setup or in Settings; "Forgot your
    passphrase?" on the unlock screen unlocks with it and sets a new passphrase.
  - Weekly backup reminder on Home and "Last backup: X days ago" in Settings.
  - Correct a memory from chat ("that's wrong, I actually…"): the twin proposes the change
    and it is applied only after you confirm.
  - Hybrid retrieval: keyword search (SQLite FTS5) plus vector search, fused by rank, with
    a recency boost. "Memories used" chips show what kind of memory each one is.
  - Cost dashboard (Settings → Costs): euros and tokens per day and month, by feature.
  - Offline mode: if Claude can't be reached, the chat answers with the local Ollama model
    and shows an "offline, lower quality" badge (can be turned off).
  - Accessibility: keyboard shortcuts everywhere ("g" + letter for each screen, "/" for the
    text box, "?" for the list), translated skip link, focusable main area.

### Changed
- The Twin Score replaces the Phase 1 maturity score on the avatar ring, the Growth screen
  and in the daily report.
- The growth report and maturity score count approved examples (not all generated ones).
- `training_examples` rebuilt with the Phase 2 fields (`uid`, `topic`, `language`,
  `generator`, `status`, `edited`, `split`, quality details); Phase 1 rows are migrated.
- `example_generator` now defaults to `local`; existing installs that still had `off`
  are switched to `local` once (owner's decision). Nothing runs until Ollama is installed.
- Frontend linting moved from oxlint to ESLint + Prettier; TypeScript pinned to 6.0
  (ESLint's TypeScript parser does not support TypeScript 7 yet).
- Backend code formatted with ruff; mypy runs clean.

### Fixed
- Review and Twin Test could miss a key pressed right after a new card appeared.
- German text now gets German roles from English facts ("meine Schwester", not "mein sister").
- `.gitignore`'s `dataset/` rule also hid the `backend/app/dataset/` code package; it is now
  excluded from that rule (real dataset files stay ignored).

## [0.1.0] - 2026-12-15

### Added
- Phase 1: encrypted local journal (text + voice with local Whisper), fact memory with
  review, semantic search, avatar chat (Companion mode), "Process today" with Daily Growth
  Report, redaction filter, "what was sent" log, spending cap, encrypted backup, delete
  everything.
