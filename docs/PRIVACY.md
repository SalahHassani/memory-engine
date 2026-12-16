# Privacy

## What is stored, and where
Everything lives in `~/.memory-engine/` on your computer (override with
`MEMORY_ENGINE_HOME`): the encrypted database (entries, facts, chats, training examples,
logs), the encrypted vault (voice notes, videos), and `keyfile.json` (your keys, encrypted with your passphrase and, if you made one, your recovery code). The
Anthropic API key is in your OS keyring. Nothing is stored in the repository.

## What is sent to an AI service
Only when a feature needs it, and only the minimum: the current entry or message plus a
few relevant non-secret memories, after the redaction filter has masked IBANs, card
numbers, passwords, tax IDs, phone numbers, emails and addresses. Each request is shown in
Settings → "What was sent". With the local generator (Ollama, the default) nothing leaves
the computer: the app refuses an Ollama address that is not 127.0.0.1/localhost, and local
requests are logged too (cost €0). Claude as the generator needs an explicit opt-in.
In offline mode (Claude unreachable) the chat uses the local model, so nothing leaves the
computer; you can turn this fallback off in Settings. Settings → Costs shows tokens and euros
per day, month and feature.
Chat uses Anthropic prompt caching for the stable part of its instructions (persona rules
and your Style Card, already redacted): Anthropic keeps that part in a short-lived cache
(about 5 minutes) so the next message is cheaper. Nothing extra is sent; your memories and
messages are not part of the cached block.

Future Me and Two Futures also send your **active goals** (title, why, next step) and only
**confirmed**, non-secret facts, redacted like everything else and logged in "What was sent".
Two Futures sends the decision and its options; the decision journal itself, your check-back
answers and the weekly review never leave the computer (they are built locally).

## Voice (Phase 3)
Speech in (Whisper, incl. live captions), voice activity detection (Silero VAD) and speech
out (Piper) all run on your computer. Audio goes only from the browser to the local backend
(`connect-src 'self'`), is processed in memory and is not stored (voice notes in the
journal are the exception: they stay encrypted in the vault as before). Only the
transcribed text of a chat turn goes to Claude, redacted. Browser voices are used only as a
fallback and only if they are local (`localService`), never a network voice.

## Reminders (Phase 3)
Off by default. Notification texts are fixed ("Time for your evening reflection") and never
contain anything from your data. The schedule is a small plain file,
`~/.memory-engine/reminders.json`, holding only the reminder times, quiet days, the on/off
switch and the UI language, so the optional autostart helper can remind you while the
database is locked. No cloud push, no email.

## Files and the guard (Phase 5)
Only folders you add in Settings are read. Some places are always skipped (`.ssh`,
`.gnupg`, password stores, browser profiles, key files, `.env`). Extracted text,
summaries and key dates are stored in the encrypted database; the files stay where they
are. Document text is summarized by the local model by default; secret documents (IDs,
bank, medical) never go to Claude. Dates found in documents are only suggestions until
you confirm them.

The guard writes two plain files next to the database: `guard.json` (watched folder paths,
"This was me" fingerprints) and `guard_state.json` (hashes, timestamps). Its alerts are
encrypted until you unlock the app.

## Other people
Only your own data. Other people's names are turned into roles in training examples.

Imports (WhatsApp, Telegram, emails): only your own messages are kept as entries. A
message from someone else is kept only as the *question* to your next reply, and only
after anonymizing it: names become roles ("my sister", "someone I know") and phone
numbers, emails, IBANs, addresses etc. are removed. Their other messages are dropped.
Names shown in the import preview (so you can pick yourself) are never stored. The parsed
upload lives only in memory until the import finishes (or the app locks), and the original
file is stored, encrypted in the vault, only if you tick "keep original in vault".

## Your control
- Every fact, example and entry can be viewed, edited or deleted; examples are only used
  after you approve them, and the held-out Twin Test set never goes into training.
- Settings → "What was sent" lists every AI request (cloud and local); Settings → Costs
  sums them per day, month and feature.
- Exports are yours: encrypted by default, written only to `~/.memory-engine/exports/`.
- "Delete everything" (Settings) overwrites and removes the database, vault, exports and
  keyring entry after a typed confirmation, and with them goals, decisions, check-backs,
  weekly reviews, the reminder schedule and the downloaded voice models.
- Goals and the decision journal are in the encrypted database, so backups (`.mebackup`)
  include them; decisions only reach a dataset export as `decision` examples you approved.
- Healthy use: after many messages in a day, Future Me suggests stepping away (on by
  default, configurable). The app is a reflection tool, not therapy and not a prediction.
