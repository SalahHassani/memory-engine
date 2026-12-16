# Phase 5 Spec: "Files & Guard" (lean, v0.5)

Start after Phase 4 is merged and tagged `v0.4.0`. Read `CLAUDE.md` and `docs/CONTEXT.md`,
then only the section for your step. One step = one thread = one PR (section 6).

## 1. Goal
The twin knows where my documents are and what they contain, reminds me of deadlines
in them, and warns me about dangerous activity on my computer. Local, private, never
changes or sends anything without my OK. Also: use less RAM and fewer paid tokens.

Out of scope (moved to Phase 6+): organizer/renaming, activity timeline, Batch API,
battery mode, Opus storage, Engine page, port monitoring, quarantine.

## 2. Efficiency quick wins (step 0)
- `ai/routing.py`: one table task → model. Defaults: chat → Sonnet; fact extraction,
  tagging, short summaries, document understanding → local Ollama model if available,
  else Haiku. Editable in Settings (simple dropdowns).
- Model manager: Whisper, embeddings, Piper, VAD, OCR, vision load on first use and
  unload after 5 idle minutes (setting). Ollama `keep_alive` = same value.
- Tests: routing picks the right model; idle models unload (mocked clock).

## 3. File index (steps 1-3)
**Folders:** I pick folders (suggest Documents, Desktop, Downloads). Hard-excluded, can't
enable: `~/.ssh`, `~/.gnupg`, `~/.password-store`, `*.kdbx`, browser profiles, keyrings,
`~/.memory-engine`, `.env*`. Default-excluded: `.git`, `node_modules`, venvs, caches,
hidden files, files > 50 MB. Settings page lists folders + file counts; removing a folder
deletes its index.

**Extraction** (step 1, reuse the sandboxed importer worker: no network, limits, timeouts):
PDF (text; scanned pages via Tesseract OCR, deu+eng), DOCX/ODT, TXT/MD, EML, JPG/PNG (OCR).
Incremental: re-extract only if mtime/size changed and the hash differs. File watching
with `watchdog`; low priority (`nice`).

**Index + search** (step 2): table `files` (path, size, mtime, hash, mime, title, doc_type,
summary, sensitivity, indexed_at) + `file_chunks` with embeddings and FTS5, same hybrid
search as journal. Global search (`Ctrl+K`) shows files (name, snippet, path; open / show
in folder). Chat answers "where is…" and simple content questions with file citations,
using the **local model by default**; a per-question "Ask Claude (redacted excerpt)"
button, logged as usual.

**Document understanding** (step 3, local model): type from a fixed list (contract, payslip,
tax, invoice, insurance, ID/residence permit, authority letter, certificate, bank, medical,
other). Extract key dates (deadline, expiry, notice period) → *suggested* reminders I
confirm, shown in a "Coming up" card on Home and in the morning check-in.
ID, bank and medical documents are `secret` by default: never sent to Claude.

## 4. Guard (steps 4-5)
Small separate process `memory-engine-guard` (systemd user service, no root). Writes events
to the Phase 4 sealed inbox, so it works while the app is locked and can't read data.
Checks:
- mass changes: > 50 files modified/renamed in 60 s in watched folders, or files turning
  high-entropy → high alert
- new autostart entries: `~/.config/autostart/`, systemd user units, user crontab,
  changes to `~/.bashrc`/`~/.profile`/`~/.zshrc`
- changes to `~/.ssh/authorized_keys`
- risky downloads: executables/scripts/AppImages, double extensions (`x.pdf.exe`), macro
  Office files
Alerts page: severity, plain explanation, what to do, buttons "This was me" (adds to an
ignore list), "Show file", "Dismiss". Notifications are generic when locked. UI and
`SECURITY.md` state honestly: early warning, not an antivirus.

## 5. Tests (only these, keep them small)
hard-excluded paths never read · extraction per format on synthetic fixtures, malformed
files don't crash · unchanged files not re-extracted · secret docs never in a Claude
request · key dates from synthetic Mietvertrag/Aufenthaltstitel/Finanzamt letter ·
guard: mass-rename simulation → high alert, new autostart file → alert, guard can't read
the DB · routing + idle unload.

## 6. Steps (one thread and one PR each)
0. Efficiency: routing table + model idle unload.
1. Watched folders + exclusions + extraction/OCR in sandbox.
2. File index + hybrid search + Ctrl+K + chat "where is".
3. Document types + key dates + suggested reminders + "Coming up" card.
4. Guard process + checks.
5. Guard alerts UI + ignore list; docs (PRIVACY/SECURITY/CONTEXT status), CHANGELOG,
   tag `v0.5.0` after my OK.

Definition of done: I can find documents by meaning and ask about them locally, confirmed
deadlines remind me, the guard alerts on mass changes/autostart/SSH/risky downloads even
when locked, idle models free RAM, CI green.
