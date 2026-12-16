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
  keyring entry after a typed confirmation.
