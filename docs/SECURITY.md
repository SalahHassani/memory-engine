# Security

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
- **Prompt injection:** your text is always wrapped in `<user_data>` and marked as data,
  in chat, example generation, quality checks, interview questions and the Twin Test.
  Imported files are treated the same way. A model reply can at most *propose* a memory
  correction, and only when your own message asks for one; nothing changes until you confirm.
  Tests cover "ignore previous instructions…" entries in generation, review and chat.
- **Secrets in training data:** the local generator runs with masked values that stay
  masked in its output; the PII scanner (IBAN, card, tax/ID numbers, passwords, API keys)
  runs before approval, before freezing a version and before every export, and blocks them.
  Secret-tagged entries and facts never become examples.
- **Local model:** Ollama must be on 127.0.0.1/localhost (any other address is refused),
  so "local" really means nothing leaves the computer.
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

- **Model downloads (Phase 3):** Piper voices and the Silero VAD model are downloaded by
  `make models` from pinned revisions over HTTPS and checked against pinned hashes (SHA-256
  for the models, the git blob hash for the small JSON configs); a mismatch deletes the file.
  They live in `~/.memory-engine/models/`, never in the repo (`*.onnx` is git-ignored).
- **Encrypted inbox (Phase 4):** quick captures are sealed boxes (fresh X25519 key per item,
  HKDF-SHA256, ChaCha20-Poly1305) for the inbox public key in `inbox.pub`. The private key is
  derived from the media key with HKDF, so it exists only in memory while unlocked and
  needs no extra key slot. `POST /api/capture` needs no session but can only write: it
  answers with an id, never with content, is limited to 50 MB per item, 30 per minute and
  300 per hour, refuses non-local Host/Origin headers, and stops at 500 waiting items or
  2 GB. After unlock, items move into the encrypted database and the sealed files are
  deleted; the sealed copy in the database is dropped once the item became an entry.
  Unreadable files are renamed to `.bad`, never processed.
- **Phone inbox (Phase 4):** Memory Engine never opens a network port for the phone;
  Syncthing does the transfer (encrypted between devices). Files in the phone folder are
  plain until the app seals them (every 5 s, also while locked, needing only the public
  key) and then overwritten and deleted. Files it can't take stay, and the app warns after
  24 h. Nothing is deleted before the sealed copy is on disk.
- **Photos (Phase 4):** every photo is decoded and re-encoded from pixels before it is
  stored, so no EXIF/XMP/IPTC metadata survives (tested). Location is kept only with the
  setting on, and only as coordinates in the encrypted entry. Photos go only to the local
  Ollama vision model; the "what was sent" log shows a placeholder, not the image. Links
  are stored as text and never fetched. Pictures larger than 60 megapixels are refused.
- **Calendar import (Phase 4):** parsed locally from the uploaded file; ATTENDEE and
  ORGANIZER lines (other people's names and e-mail addresses) are dropped while parsing.
  Events stay in the encrypted database, are not entries, and never go to an AI.
- **Hotkey window (Phase 4):** opens `http://127.0.0.1:<port>/capture` only; the page uses
  the write-only capture endpoint and can't read anything. Photo file names are replaced
  by "photo" before upload.
- **Autostart helper (Phase 3):** `make install-autostart` installs systemd *user* units (no
  root). The backend starts **locked**: nothing is readable until you unlock in the browser.
  The reminder timer reads only the plain schedule file and shows generic texts.
  The units call `scripts/autostart.sh`, which finds `uv` at run time (no fixed path);
  `make doctor` checks that the units still point at valid paths.
- **`make doctor` (Phase 4):** runs without unlocking and never opens the database. Backup
  age comes from `~/.memory-engine/last_backup`, which holds only a timestamp.
- **Two Futures never decides for you:** no recommendation field in the schema, and any
  "you should choose…" sentence is removed before display; tested.

- **Guard process (Phase 5):** runs as you (no root) as a separate systemd user service.
  It never opens the database and needs no passphrase. Alerts are sealed with the inbox
  public key (X25519 sealed box), so the guard can write them but can't read them back.
  It reads only `guard.json` (watched folder paths and the ignore list) and keeps
  `guard_state.json` (hashes and timestamps, no file names or contents). Desktop
  notifications are generic. A test checks that guard code imports no DB or key modules.
  It is an early warning, not an antivirus: malware running as you could stop it.
- **Documents (Phase 5):** IDs, residence permits, bank and medical documents are marked
  `secret`: never sent to Claude, never used as chat context; tested.

- **Guard+ (Phase 6):** port alerts read `/proc/net/tcp*` for your own processes only.
  Quarantine moves risky downloads (regular files directly in `~/Downloads`, no links) into
  `~/.memory-engine/quarantine` (folder `0700`, files `000`, random names without extension);
  Restore never overwrites. Opening a program or script from search shows its folder instead.
- **Security review (Phase 6 step 9, by hand):** checked CSRF and Host/Origin checks, the
  session cookie (HttpOnly, SameSite=Strict, lock revokes it), unlock/recover backoff,
  parameterized SQL, organize/open/quarantine paths, XSS (React escaping, no raw HTML),
  file parsing (separate process with memory/CPU/time limits), prompt injection (user text in
  guarded tags, no AI tools), Tauri permissions (none for the page), `pip-audit` and
  `npm audit` (clean). Fixed: query strings (search text) no longer reach the server log;
  programs open as their folder; photo captions and decision options sit in guarded tags.
  The automated claude-security scan still has to run before v0.6.0.

## What this does not protect against
- Malware or another person using your computer **while the app is unlocked** (it can read
  what you can read). Auto-lock (default 15 minutes) narrows this.
- Someone who has both your recovery printout and your computer.
- Memory forensics on a running machine (Python can't reliably wipe all key copies).
- Plain (unencrypted) exports you chose to make, once they're copied elsewhere.

## Repository settings to enable (owner)
GitHub → Settings → Code security: **Secret scanning** and **Push protection**.

## Offline repository checks

Run `make security` from the repository root with Git and Python 3.12. CI runs
the same command in the Gitleaks job. Synthetic tests use temporary Git repositories.

The check examines tracked paths (including newly staged files) for restricted
names, checks direct Anthropic imports in backend application code, and checks
for expected lines in the CI workflow. It reads working copies of tracked source
files. Stage new code before running it. Diagnostics include paths, not file contents.

The line checks do not evaluate workflow conditions. Dynamic imports and direct
HTTP calls are outside the import check. CI runs Gitleaks and dependency audits
separately. These checks do not replace a full security review.
