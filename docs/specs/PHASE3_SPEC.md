# MEMORY ENGINE: Phase 3 Spec: "Future Me" (v0.3)

> Instructions for the builder (Claude): Phases 1 and 2 are merged on `main` (v0.2.0).
> Read `docs/specs/MEMORY_ENGINE_SPEC.md`, `docs/specs/PHASE2_SPEC.md` and this file
> completely, and save this file as `docs/specs/PHASE3_SPEC.md` in step 0.
> Do **section 0 (review fixes) first**, in its own pull requests. Then build Phase 3 in the
> order of section 11, one branch and pull request per step, following the Git rules of
> Phase 2 section 10 (unchanged, plus section 10 here). Ask me before adding anything not
> in these specs. When done, explain in plain language what changed.

---

## 0. Fixes from the v0.2.0 code review (do these first)

The codebase is in very good shape: clean structure, strong security (key slots, Argon2id,
SQLCipher, Host/Origin checks, CSRF, CSP, redaction + "what was sent" log, sandboxed
importers), about 150 backend tests, CI green. These are the things to fix:

1. **Spoken replies can leave the computer (privacy bug, high).**
   `frontend/src/lib/tts.ts` picks the first voice that matches the language. In Chrome,
   voices like "Google Deutsch" are *network* voices: the reply text (with private values
   already restored) is sent to Google. That breaks the core promise.
   Fix now: only use voices with `voice.localService === true`; if none exists, don't
   speak, show text only, and explain in Settings how to install a local voice.
   Add a test. (Section 3 replaces browser TTS with fully local Piper.)
2. **A wrong unlock attempt logs me out (medium).**
   `AppState.unlock()` calls `self.lock()` *before* checking the passphrase, so any local
   program can lock the running app by sending a wrong passphrase. Fix: derive and check
   the keys first; only replace the session if they are correct. Same for `recover()`.
   Add a test.
3. **Older chat turns are not marked as data (low).**
   In `ai/chat.py` only the newest user message is wrapped in `<user_data>`; earlier
   turns from history are sent raw. Wrap every user turn the same way. Add a test.
4. **Distress check only knows English and German (medium).**
   `ai/distress.py` is a keyword list. Add Turkish, Arabic, Urdu, Russian, Ukrainian,
   Polish and Spanish phrases (common languages in Germany), and add a second check: the
   chat model also returns a `distress` flag (schema field), so it works in any language.
   The help card shows if *either* fires. Review false positives (e.g. "ritzen" also means
   "to scratch/engrave") with tests.
5. **Release tag missing (housekeeping).** The CHANGELOG says `v0.2.0` but no Git tag
   exists. Ask me to confirm, then tag `v0.2.0` on the merge commit of PR #12 and create
   a GitHub release with the CHANGELOG notes.
6. **Spending cap can be overshot by parallel calls (low).** Reserve the estimated cost
   inside the store lock before the call and settle it afterwards.
7. **Cost (improvement).** Use Anthropic prompt caching for the stable part of the chat
   system prompt (humanizer + guard + style card) so repeated chats are cheaper. Count
   cache reads correctly in the cost dashboard (already partly done).

## 1. Goal of Phase 3
The twin stops being only a companion and becomes **useful for my life**: it speaks as me
now, as me in the future, helps me make decisions, and runs a simple daily and weekly
rhythm that keeps me (and the dataset) growing. Talking to it becomes **hands-free and
fully local**.

At the end of Phase 3:
- 4 modes: Companion, **Me Now**, **Future Me**, **Two Futures**
- goals and a **decision journal** that checks back later ("how did it go?")
- morning check-in, evening reflection, weekly review: all guided by the avatar
- real voice conversation, fully local (speech in and speech out)
- a more expressive avatar

## 2. The modes

**Me Now** ("how would I…")
- Answers *as me*, in my style, using my facts and Style Card.
- Typical uses: "How would I reply to this email?", "What would I say if…", draft a message.
- Shows the confidence ("sounds like you: 72%", from Style Card confidence + Twin Score).
- Has a **"Not like me" / "Yes, that's me"** button. A fix becomes a `correction` example.
- Never sends anything anywhere. It only drafts; I copy it.

**Future Me** (me, 10 years ahead; years configurable 1–30)
- Speaks in first person as my future self, built **only** from my confirmed goals,
  values, habits and current situation. Shown with a soft "future" look on the avatar
  (older, calmer variant, different glow).
- Honest about being imagination: a small label "Future Me is a reflection tool, not a
  prediction". It never claims to know real future events.
- Tone: warm, wise, direct; reminds me of my own values and goals; highlights the gap
  between today's habits and my goals kindly.
- Guardrails: no medical, legal or financial *certainty*; it says "talk to a doctor / a
  lawyer / an advisor" when it matters. It does not encourage dependence: if I've
  chatted a lot in a day, it gently suggests going out and living ("Go call your
  sister. I'll be here.").

**Two Futures** (big decisions)
- I describe a decision and 2 options (max 3). The app creates one future self per
  option, each speaking 5 years after choosing it: what went well, what was hard,
  what they'd tell me now.
- Side-by-side cards, then a short summary: values each option serves, risks, what I'd
  need to find out first. **Never** says which one to pick; ends with "what does your gut say?"
- Saving it creates a **decision journal** entry (section 4).

**Companion** stays as it is.

Mode switch on the Home screen (4 chips) + keyboard shortcuts (1–4).

## 3. Fully local voice conversation
- **Speech out:** replace browser TTS with **Piper** (local, CPU, fast; German and
  English voices, e.g. `de_DE-thorsten-medium`, `en_US-lessac-medium`). Served from the
  backend as audio. Voice choice in Settings. Browser TTS stays only as a fallback and
  only with `localService` voices (section 0.1).
- **Speech in:** keep faster-whisper; add **streaming transcription** (chunks every ~1 s)
  so I see my words appear as I talk.
- **Hands-free mode:** voice activity detection (Silero VAD, local) detects when I stop
  talking → the twin answers → listens again. Toggle on the Home screen; stops after
  60 s silence. "Stop" / "Halt" word interrupts the twin while it speaks.
- **Lip sync:** mouth driven by the real audio volume (Web Audio analyser) instead of
  the timer; simple viseme shapes (open, wide, round, closed).
- Target latency from end of my sentence to first sound: < 2.5 s with Claude, shown
  in a debug overlay (dev only).
- Voice notes in the vault stay as they are (raw audio kept for the Phase 6 voice clone,
  with my consent toggle).

## 4. Goals and decision journal
**Goals**
- Goals screen: title, why it matters (my words), target date, life area, status
  (active / paused / done / dropped), small next step.
- Goals are created by me, or suggested by the twin from my entries ("You've mentioned
  learning German for B2 four times. Make it a goal?") → only saved when I confirm.
- Progress comes from check-ins and entries (the twin links entries to goals as
  *suggestions*; I can unlink).
- Future Me and Two Futures always use active goals.

**Decision journal**
- Each decision: question, options, what I chose, why, how I felt, what I expect to
  happen, confidence (0–100%), date.
- The twin **checks back** after 30 days and 6 months (configurable): "You chose X.
  How did it turn out? Was it what you expected?" My answer is stored next to the
  original expectation.
- Over time this shows my **decision patterns** (e.g. "you're usually too pessimistic
  about money decisions"). Shown only after at least 5 checked-back decisions.
- Decisions and follow-ups become training examples of type `decision` (review as usual).

## 5. Daily and weekly rhythm
**Morning check-in** (1 minute, optional)
- Avatar greets me, shows today's 1–2 goal next steps, asks: "What's the one thing you
  want to get done today?" Answer saved as a check-in entry.
- Shows yesterday's Growth Report (exists) in a compact card.

**Evening reflection** (3–5 minutes)
- 2–3 questions built from today: my morning intention, entries, goal progress, and the
  weakest coverage area. Answers saved as reflection entries.
- Ends with "Process today" automatically (consolidation) and a one-line summary.

**Weekly review** (Sunday, ~5 minutes)
- Summary of the week: highlights, goals progress, mood trend, top new memories,
  facts waiting for confirmation, examples waiting for review, Twin Test due.
- One question from Future Me: "What do you want next week to look like?"
- Saved as a weekly report; viewable on the Growth screen.

**Reminders (local only)**
- Desktop notifications via the browser Notification API while the app is open, plus
  an optional small tray/autostart helper (`make install-autostart`, systemd user
  service) that starts the backend locked and shows a notification at my chosen
  times. No cloud push, no email.
- Times configurable; "quiet days" (e.g. weekends off); never more than 2 reminders a day.

**Streak and score:** streak counts any of check-in, reflection, review of 10 examples,
or Twin Test. The Twin Score (Phase 2) stays the main number.

## 6. Avatar upgrades
- New expressions: proud, thoughtful, sleepy (late at night), surprised.
- **Future Me look:** same character, older/calmer variant (slower motion, silver
  accent), selectable "years ahead" slider shows subtle change.
- Two Futures: two small avatars side by side, each tinted by its option.
- Idle life: looks toward the cursor, small reactions when I type, greets me by name.
- Maturity ring now based on Twin Score; milestone animation at 25/50/75/100.
- Keep: reduced-motion support, captions for everything spoken, keyboard use.

## 7. Prompts and quality
- One system prompt per mode in `ai/prompts.py`, all using the same injection guard and
  humanizer rules. Future Me and Two Futures get extra rules: no fake facts, no
  certainty about the future, values-first, no "you should choose X".
- **Persona eval set** (tests, mocked model + real-model script for me to run locally):
  30 fixed prompts per mode with checks: stays in first person, never invents facts not in
  the given memories, no forbidden phrases ("As an AI", "Great question"), length rules,
  points to help for distress prompts, refuses to pick for Two Futures.
- Extend the **Twin Test** with Me Now answers (blind test now compares my real answer
  with the Me Now answer).

## 8. Security and privacy additions
- Piper and Silero run locally; no audio leaves the computer. CSP stays strict (audio
  served from `self`).
- Notification text never contains private content (just "Time for your evening
  reflection").
- The autostart helper starts the backend **locked**; it can't read anything until I
  unlock.
- Decision journal and goals are covered by redaction, the "what was sent" log, backup,
  export and delete-everything.
- Healthy-use guardrails (section 2) are configurable but on by default.

## 9. Data model changes
New tables: `goals` (id, title, why, area, target_date, status, next_step, created_at,
updated_at), `goal_links` (goal_id, entry_id, status suggested|confirmed),
`decisions` (id, question, options_json, chosen, reason, feeling, expectation,
confidence, created_at, follow_up_dates_json), `decision_followups` (decision_id,
due_at, answered_at, outcome, matched_expectation 0-1), `weekly_reports`,
`reminder_settings` (or in `settings`), `voice_settings`.
`messages.mode` gains `me_now | future_me | two_futures`; `conversations` gain
`future_years` and `decision_id`.

## 10. Git additions for Phase 3
- Branches `phase3/NN-short-name`; version `v0.3.0` at the end.
- Large model files (Piper voices `.onnx`, VAD models) are **downloaded at setup** into
  `~/.memory-engine/models/`, never committed (`*.onnx` added to `.gitignore`).
  `make setup` downloads them with SHA-256 checks.
- CI: Piper, VAD and Whisper are mocked; add the persona eval set (mocked) to CI.
- Each UI PR includes screenshots or a short GIF.
- I review and merge; no direct commits to `main`, no force-push.

## 11. Build order (one PR each)
0a. Review fixes 0.1 + 0.2 + 0.3 (privacy and security).
0b. Review fixes 0.4 (multilingual distress + model flag).
0c. Review fixes 0.6 + 0.7 (spending cap reservation, prompt caching).
0d. Tag `v0.2.0` + GitHub release (after my OK).
1. Mode framework: mode-specific prompts, mode chips, Me Now mode + "that's me / not me".
2. Goals: table, screen, suggestions from entries, links.
3. Future Me mode + avatar Future look + healthy-use guardrails.
4. Two Futures + decision journal + follow-up scheduling.
5. Morning check-in, evening reflection, weekly review.
6. Local reminders (Notification API + optional autostart helper).
7. Piper TTS + audio-driven lip sync.
8. Streaming transcription + VAD hands-free mode.
9. Avatar upgrades (expressions, idle life, milestones).
10. Persona eval set + Twin Test with Me Now.
11. Docs (ARCHITECTURE, PRIVACY, SECURITY updated), CHANGELOG, tag `v0.3.0` after my OK.

## 12. Tests that must exist
- TTS never uses a non-local voice (frontend unit test with mocked voices)
- wrong passphrase while unlocked does not lock the session
- every user turn in chat history is wrapped as data
- distress: fires for each supported language, model flag also fires, known false
  positives don't fire
- Me Now / Future Me / Two Futures prompts never include `secret` facts
- Two Futures never returns a recommendation field; summary has no "you should choose"
- decision follow-ups are created at 30 days / 6 months and appear when due
- goal suggestions are only saved after confirmation
- notifications contain no private text
- Piper/VAD/Whisper calls are local only (no network in tests)
- persona eval set passes with the mocked model

## 13. Definition of done for Phase 3 (v0.3.0)
- All review fixes from section 0 are merged and tested.
- I can switch between 4 modes; Me Now drafts sound like me and I can mark "not like me".
- Future Me talks to me with its own look, grounded only in my real goals and facts.
- Two Futures helps me think through a decision and saves it; 30 days later the twin
  asks me how it went.
- Morning check-in, evening reflection and weekly review work, with local reminders.
- I can have a hands-free voice conversation where nothing (text or audio) leaves my
  computer except the redacted chat call to Claude.
- CI green, docs updated, `v0.3.0` tagged.

## 13b. Looking ahead (not in Phase 3)
- Phase 4, "My own model": the dataset reaches ~1,000 approved examples → LoRA fine-tune
  on a rented GPU (Unsloth/Axolotl), run locally via Ollama, switch Me Now to my own
  model, compare Twin Score Claude vs. my model.
- Phase 5, "Files & guard": document index + activity timeline + suspicious-activity watchdog.
- Phase 6, "Voice & face": voice clone and avatar from my own recordings (consent-gated).
