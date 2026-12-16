# Security

> Skeleton (Phase 2 step 0). The full threat model is completed in step 10.

## Reporting a problem
This repository is private. If you find a security issue, open an issue with the
`security` label **without** any personal data or exploit details, or tell the owner
directly.

## Threat model (summary)
- **Stolen laptop / copied files:** the database is SQLCipher-encrypted with a key derived
  from your passphrase (Argon2id); voice/video files are AES-256-GCM encrypted with random
  file names. Without the passphrase the data is unreadable.
- **Forgotten passphrase / passphrase change:** the database and vault keys are random and
  stored only wrapped (AES-256-GCM) in `keyfile.json`: once by your passphrase (Argon2id) and,
  if you create a recovery kit, once by a 150-bit recovery code. Changing the passphrase
  re-wraps the keys (atomic file write), so nothing is re-encrypted and nothing can be lost.
  A new recovery code replaces the old one. The recovery code is as powerful as the
  passphrase: keep the printout away from the computer. Phase 1 key files are upgraded on
  the next unlock with the same keys.
- **Other websites / DNS rebinding:** the server binds to 127.0.0.1 only and rejects
  non-local `Host`/`Origin` headers; strict CSP; CSRF token on every change.
- **AI provider sees too much:** only the minimum is sent, after the redaction filter;
  secret-tagged items are never sent; every request is logged locally.
- **Prompt injection:** your text is always wrapped and marked as data. Imported files
  are treated the same way.
- **Malicious import files:** uploads are parsed in a separate process (fresh
  interpreter, no keys, no database) with memory and CPU limits and a time-out; parsers use
  only the standard library, never run anything from the file and never open links (HTML
  mails are reduced to text, images are not loaded). Zip archives are read in memory with
  limits on file count and unpacked size; nested archives are ignored. At most 300 MB per
  import.
- **Dataset exports:** written only to `~/.memory-engine/exports/` (outside the repo,
  which also ignores `exports/` and `*.jsonl`), encrypted with your passphrase by default
  (Argon2id + AES-256-GCM, the header is authenticated). A plain export needs an explicit
  confirmation and the files are created 0600.
- **Secrets in git:** `.gitignore` blocks data files; gitleaks runs as a pre-commit hook
  and in CI. Test fixtures under `backend/tests/` are allowlisted in `.gitleaks.toml`
  because they hold deliberately fake secrets (for the PII scanner tests).

## Repository settings to enable (owner)
GitHub → Settings → Code security: **Secret scanning** and **Push protection**.
