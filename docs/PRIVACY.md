# Privacy

> Skeleton (Phase 2 step 0). Completed in step 10.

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

## Other people
Only your own data. Other people's names are turned into roles in training examples.

Imports (WhatsApp, Telegram, emails): only your own messages are kept as entries. A
message from someone else is kept only as the *question* to your next reply, and only
after anonymizing it: names become roles ("my sister", "someone I know") and phone
numbers, emails, IBANs, addresses etc. are removed. Their other messages are dropped.
Names shown in the import preview (so you can pick yourself) are never stored. The parsed
upload lives only in memory until the import finishes (or the app locks), and the original
file is stored, encrypted in the vault, only if you tick "keep original in vault".
