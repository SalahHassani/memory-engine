# Privacy

> Skeleton (Phase 2 step 0). Completed in step 10.

## What is stored, and where
Everything lives in `~/.memory-engine/` on your computer (override with
`MEMORY_ENGINE_HOME`): the encrypted database (entries, facts, chats, training examples,
logs), the encrypted vault (voice notes, videos), and `keyfile.json` (salt only). The
Anthropic API key is in your OS keyring. Nothing is stored in the repository.

## What is sent to an AI service
Only when a feature needs it, and only the minimum: the current entry or message plus a
few relevant non-secret memories, after the redaction filter has masked IBANs, card
numbers, passwords, tax IDs, phone numbers, emails and addresses. Each request is shown in
Settings → "What was sent". With the local generator (Ollama, the default) nothing leaves
the computer: the app refuses an Ollama address that is not 127.0.0.1/localhost, and local
requests are logged too (cost €0). Claude as the generator needs an explicit opt-in.

## Other people
Only your own data. Other people's names are turned into roles in training examples, and
their messages from imports are never stored as raw text.
