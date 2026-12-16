# MEMORY ENGINE: Phase 2 Spec: "The Dataset" (v0.2)

> Instructions for the builder (Claude): Phase 1 (MEMORY_ENGINE_SPEC.md) must be working
> first. Read MEMORY_ENGINE_SPEC.md and this file completely. Check the current repo state
> and list anything from Phase 1 that is missing or broken. Fix that first, in its own
> pull request. Then build Phase 2 in the order of section 12, one pull request per
> step, following the Git rules in section 10. Ask me before adding anything not in
> these specs. When done, explain in plain language what changed.

---

## 1. Goal of Phase 2
Turn my daily entries into a **high-quality, private, reviewable training dataset**, and
**measure how much the twin is really becoming me**. At the end of Phase 2:
- every day adds good training examples automatically
- I can review them in a few minutes (swipe to approve / edit / reject)
- I can import my existing writing to grow the dataset much faster
- a "Twin Test" scores how close the twin is to me
- the dataset exports in the standard format, ready for Phase 4 (my own model)

**Milestone:** 1,000 approved examples = ready for the first fine-tune.

## 2. Example generation pipeline
Runs in the nightly consolidation job (step 5) and on demand.

1. **Select:** new entries since last run (text, voice transcripts, reflections, chat
   messages I wrote, corrections I made).
2. **Generate:** for each entry, create 2–6 examples in chat format:
   ```json
   {"id":"ex_...","messages":[
     {"role":"system","content":"You are <my name>. Speak as yourself."},
     {"role":"user","content":"<situation or question>"},
     {"role":"assistant","content":"<how I respond, in my own words>"}],
    "meta":{"type":"opinion|decision|habit|value|style|story|correction|knowledge",
            "topic":"work|family|health|money|learning|...",
            "language":"de|en|...","source_entry":"<id>","created":"<ISO date>",
            "generator":"local|claude","quality":0.0,"status":"pending",
            "split":"train|eval"}}
   ```
3. **Rules for the generator:**
   - Keep my exact words wherever possible. The assistant side must be traceable to my entry.
   - Never invent facts, opinions, or events that aren't in the source.
   - Questions must be varied and natural: casual, formal, short, long, German/English
     (matching languages I actually use).
   - Third parties are anonymized: names → roles ("my sister", "a colleague"); no other
     person's private details in the assistant text.
   - Secret-tagged facts and redacted items never go into examples.
4. **Quality check (automatic):** every example gets a `quality` score 0–1 from these checks:
   - *faithful:* the answer is supported by the source entry (similarity + a model check)
   - *in my voice:* matches my Style Card (length, tone, words)
   - *not duplicate:* embedding similarity < 0.92 to existing examples
   - *safe:* no secrets, no third-party private info, no redaction placeholders left
   - examples below 0.5 are auto-rejected (kept in a "rejected" list I can see)
5. **Generator choice** (setting `example_generator`):
   - `local` (**recommended default**): open model via **Ollama** (e.g. `qwen2.5:7b-instruct`
     or `llama3.1:8b-instruct`). Runs on CPU with 16 GB RAM, slower but fully private and
     no terms issue.
   - `claude`: better quality. Show the note: "Anthropic's terms restrict using Claude
     outputs to train other AI models. Read anthropic.com/legal before choosing this."
     Needs an explicit opt-in checkbox.
   - `off`
   If Ollama isn't installed, the Settings screen shows a one-line install guide.

## 3. Review screen ("Dataset")
- **Swipe-style review:** one card at a time: question, my answer, source entry (tap to
  open), quality score, type/topic chips.
  Keys: `→` approve, `←` reject, `E` edit, `S` skip. Buttons for touch/mouse.
- **Edit in place:** fixing an answer marks it `edited` (edited examples are gold, weight them higher).
- **Batch actions:** approve all above quality 0.85 from one source entry.
- **Daily target:** "Review 10 today" (≈2 minutes), counted in the streak.
- **Filters:** status, type, topic, language, generator, quality range, date.
- **Stats bar:** pending / approved / rejected, progress to 1,000, topic balance chart.

## 4. Import my existing writing (big speed-up)
Grow the dataset with years of my real writing, not just new entries.
- **Supported in Phase 2:** WhatsApp chat export (.txt), Telegram export (JSON),
  plain text/Markdown notes folders, my own emails (.mbox, sent folder only), Google
  Takeout Keep notes.
- **Rules:**
  - Only **my own messages** become assistant answers. Other people's messages may be
    used only as the *question/context*, anonymized, and are never stored as raw text.
  - Show a preview before import: number of messages, date range, people detected
    (shown as roles), what will be kept/dropped.
  - Everything imported is encrypted like normal entries; originals are not copied
    unless I tick "keep original in vault".
  - Imports produce examples with status `pending`, so I still review them (batch approve allowed).
- Import runs as a background job with progress and cancel.

## 5. Coverage map + Interview mode (fill the gaps)
- **Coverage map:** a grid of life areas (work, family, values, money, health, humor,
  learning, culture, opinions on news/tech, decisions, childhood stories…) showing how many
  approved examples each has. Weak areas glow.
- **Interview mode:** the avatar asks me deep, interesting questions about weak areas
  ("What's a decision you're proud of, and why?"). 5 questions ≈ 5 minutes. My answers
  become entries → examples. Questions never repeat and adapt to what I've already said.
- The morning/evening check-in can pick one question from the weakest area.

## 6. Twin Test (measure "how much is it me?")
- **Held-out eval set:** 10% of approved examples get `split: eval` and are **never** used
  for training (so the score is honest).
- **Blind test (weekly, 2 minutes):** the app shows a question and two answers: one is
  what I really said, one is the twin's answer, in random order. I pick which is mine.
  If I can't tell → the twin is good. Score = % of times I was fooled (target: 40%+).
- **Automatic score:** for eval examples, compare the twin's answer to mine on: meaning
  (embedding similarity), style match (Style Card), and fact accuracy.
- **Twin Score** (0–100) shown on Growth screen and on the avatar's maturity ring, tracked
  over time as a chart. It replaces the rough maturity score from Phase 1.

## 7. Dataset versioning and export
- **Snapshots:** "Freeze dataset" creates a version (`ds-2026-12-20-v3`) with a manifest:
  counts by type/topic/language, generator mix, date range, hash of contents. Phase 4
  trains on a frozen snapshot, so training is reproducible.
- **Export formats:** `train.jsonl` + `eval.jsonl` (OpenAI/HF chat format, works with
  Unsloth, Axolotl, LLaMA-Factory), plus `manifest.json`.
- Export is written to an **encrypted archive** by default; plain export needs a confirm
  ("this file contains your personal data, keep it safe").
- Export location is outside the repo (`~/.memory-engine/exports/`), never inside it.

## 8. Improvements to Phase 1 (do these too)
1. **Change passphrase** + re-encrypt key (no data loss); passphrase strength meter.
2. **Recovery kit:** optional printable recovery code at setup (encrypted key backup),
   because a lost passphrase otherwise means losing everything.
3. **Backup reminder:** weekly prompt to export an encrypted backup; show "last backup: X days ago".
4. **Memory correction from chat:** saying "that's wrong, I actually…" in chat updates the
   fact directly (with confirm), not only on the Memory screen.
5. **Better retrieval:** hybrid search (keyword FTS5 + vector), recency boost, and
   per-reply "memories used" chips.
6. **Cost dashboard:** tokens and € per day/month, by feature.
7. **Offline mode:** if no internet/API, the avatar still works with the local Ollama
   model (lower quality badge shown).
8. **Accessibility pass:** keyboard shortcuts everywhere, focus states, captions.
9. **Performance:** transcription and embeddings run in a background worker queue so
   the UI never freezes.

## 9. Security additions for Phase 2
- Imported files are parsed in a sandboxed worker with size limits (no code execution,
  no external links fetched).
- Prompt-injection test cases: entries that contain "ignore previous instructions…" must
  be treated as data in generation, review, and chat.
- PII scanner runs on every example before approval and before export; blocks export if
  it finds unredacted secrets (IBAN, card, ID numbers, passwords, API keys).
- The `ai_request_log` also covers example generation, so I can see what was sent.

## 10. Git and GitHub rules (the repo is connected)
**Never commit personal data.** This is the most important rule.
- `.gitignore` must include: `.env*`, `*.db`, `*.sqlite*`, `*.mebackup`, `vault/`,
  `exports/`, `dataset/`, `*.jsonl` (except `tests/fixtures/*.jsonl`), `*.wav`, `*.webm`,
  `*.mp3`, `*.mp4`, `models/`, `*.gguf`, `*.safetensors`, `node_modules/`, `.venv/`,
  `__pycache__/`, `dist/`.
- All real data lives in `~/.memory-engine/`, outside the repo. Tests use only
  **synthetic fixture data** (made-up person "Alex Beispiel").
- **Secret scanning:** add `gitleaks` as a pre-commit hook and in CI. Also enable GitHub
  secret scanning and push protection in repo settings (I'll do that if needed).
- **Pre-commit hooks** (`pre-commit` framework): ruff (lint + format), mypy, prettier,
  eslint, gitleaks, check for large files (>5 MB blocked).

**Branches and pull requests**
- `main` is always working. No direct commits to `main`.
- One branch per step: `phase2/01-generation-pipeline`, `phase2/02-review-screen`, …
  Fixes: `fix/<short-name>`.
- Commit messages: Conventional Commits (`feat:`, `fix:`, `test:`, `docs:`, `refactor:`,
  `chore:`), small and focused.
- Each pull request: what changed, why, how to test, screenshots for UI changes, and a
  checklist: tests pass · no personal data · docs updated.
- **I review and merge PRs myself.** Do not merge or force-push to `main`.

**CI (GitHub Actions), on every push and PR:**
- backend: ruff, mypy, pytest (with coverage, target ≥ 80% for `security/`, `memory/`,
  `dataset/`), pip-audit
- frontend: eslint, typecheck, vitest, npm audit (high+ fails)
- gitleaks secret scan
- (no real AI calls in CI: mock the Anthropic and Ollama clients)

**Repo hygiene**
- `CHANGELOG.md` (Keep a Changelog format), version bumps per phase: Phase 2 = `v0.2.0`.
- `docs/` folder: `ARCHITECTURE.md` (diagram of components + data flow),
  `SECURITY.md` (threat model + how to report issues), `PRIVACY.md` (what data is stored,
  where, what is sent to AI), `DATASET.md` (format + rules).
- Issue templates: bug report, feature idea. Labels: `phase-2`, `security`, `ux`, `bug`.
- Tag release `v0.2.0` when the Phase 2 definition of done is met.
- License: keep the repo **private** for now; add a LICENSE later when I decide.

## 11. New/changed code structure
```
backend/app/
  dataset/
    generator.py        # builds examples from entries (local/claude backends)
    quality.py          # faithfulness, style, dedupe, safety scores
    pii.py              # PII/secret scanner
    review.py           # approve/edit/reject logic
    snapshot.py         # freeze, manifest, export (encrypted)
    importers/
      whatsapp.py  telegram.py  notes.py  mbox.py  keep.py
  eval/
    twin_test.py        # blind test + automatic score
  interview/
    coverage.py         # life-area coverage map
    questions.py        # adaptive interview questions
  ai/
    ollama_client.py    # local model client
  workers/
    queue.py            # background jobs (transcribe, embed, import, generate)
frontend/src/pages/
  Dataset.tsx  Import.tsx  Interview.tsx  TwinTest.tsx  (Growth.tsx updated)
docs/  ARCHITECTURE.md  SECURITY.md  PRIVACY.md  DATASET.md
.github/workflows/ci.yml   .github/ISSUE_TEMPLATE/   .pre-commit-config.yaml
```

New tables: `import_jobs`, `dataset_snapshots`, `twin_test_runs`, `twin_test_items`,
`interview_questions`, `jobs` (worker queue). `training_examples` gains `split`,
`generator`, `quality`, `edited`, `topic`, `language`.

## 12. Build order (one PR each)
0. **Repo setup:** .gitignore, pre-commit, CI workflow, docs skeleton, CHANGELOG.
   Plus fixes for anything missing from Phase 1.
1. Background worker queue (move transcription/embeddings there).
2. Ollama client + generator setting + Settings UI (with terms note).
3. Example generation pipeline + quality checks + PII scanner.
4. Dataset review screen + stats + daily review target.
5. Coverage map + Interview mode.
6. Importers (WhatsApp, Telegram, notes first; mbox, Keep after) + preview screen.
7. Twin Test (eval split, blind test, automatic score, Twin Score chart).
8. Snapshots + encrypted export.
9. Phase 1 improvements (section 8) not yet done.
10. Docs complete, CHANGELOG, tag `v0.2.0`.

## 13. Tests that must exist
- generator never outputs facts absent from source (fixture-based, with mocked model)
- third-party names are anonymized; secret facts never appear in examples
- PII scanner catches IBAN, card numbers, German tax ID, passwords, API keys
- dedupe rejects near-duplicates
- eval examples are never included in `train.jsonl`
- importers: only the owner's messages become assistant answers
- prompt-injection fixture is treated as data
- export is encrypted by default; plain export requires confirmation
- CI fails if gitleaks finds a secret

## 14. Definition of done for Phase 2 (v0.2.0)
- Every day's entries produce reviewed-quality examples automatically (local model works offline).
- I can review 10 examples in about 2 minutes with keyboard or mouse.
- I can import a WhatsApp export and see only my own messages turned into examples.
- Coverage map and Interview mode work and fill weak areas.
- The Twin Test runs weekly and the Twin Score shows on the Growth screen.
- I can freeze a dataset snapshot and export encrypted `train.jsonl` + `eval.jsonl`.
- CI is green, no personal data in the repo, docs written, `v0.2.0` tagged.
