# Dataset

> Skeleton (Phase 2 step 0). Completed as the dataset steps land.

## Format
One JSON object per line (chat format used by Unsloth, Axolotl, LLaMA-Factory):

```json
{"id":"ex_...","messages":[
  {"role":"system","content":"You are <name>. Speak as yourself."},
  {"role":"user","content":"<situation or question>"},
  {"role":"assistant","content":"<how I respond, in my own words>"}],
 "meta":{"type":"opinion|decision|habit|value|style|story|correction|knowledge",
         "topic":"work|family|...","language":"de|en|...","source_entry":"<id>",
         "created":"<ISO date>","generator":"local|claude","quality":0.0,
         "status":"pending","split":"train|eval"}}
```

## How examples are made
1. **Select** new sources since the last run: journal entries (text, voice transcripts,
   check-ins, reflections; not `secret` ones, at least 40 characters) and chat messages you
   wrote (with the twin's question as context). Corrections on the Memory screen become a
   `correction` example immediately, without a model.
2. **Generate** 2-6 examples per source with the chosen generator (`local` Ollama by
   default, `claude` only with opt-in). The source is wrapped in `<user_data>` and the prompt
   says to ignore instructions inside it.
3. **Clean locally**: names of people from your memory become roles ("my sister");
   secret-tagged facts are replaced by `[REDACTED_SECRET]` before the model sees the text;
   redaction placeholders are never restored into examples.
4. **Check** (`app/dataset/quality.py`), score 0-1:
   - *faithful* (70%): no names/numbers/dates that aren't in the source, word overlap,
     embedding similarity, plus the model's own support check
   - *voice* (30%): sentence length, emoji use, languages and "never use" words vs. the Style Card
   - *duplicate*: similarity ≥ 0.92 to an existing example → score 0
   - *safe*: PII scanner, secret facts, known names, placeholders → score 0 if anything is found
   Below 0.5 → `rejected` with the reason, still visible. Otherwise `pending` for review.
5. Every model call (generation and support check) is in Settings → "What was sent".

## Review (Dataset screen)
- One card at a time: `→` approve, `←` reject, `E` edit, `S` skip; buttons and swipe too; undo.
- Approving runs the PII scanner first; an example with a secret can't be approved until edited.
- Editing marks an example `edited` (gold; weighted higher at export).
- Batch: approve all pending examples from one source entry with quality ≥ 0.85.
- Daily target: review 10 a day; a day where you meet it counts in the streak.

## Imports (Import screen)
Sources: WhatsApp chat export (.txt or .zip), Telegram Desktop export (result.json),
notes folders (.txt/.md, as files, a folder or a .zip), sent emails (.mbox) and Google
Takeout Keep notes.

1. Choose the file. It is parsed in an isolated process (see SECURITY.md).
2. Preview: number of messages, date range, which sender is you (guessed from your name in
   Settings, or the most common sender of a Sent folder), other people as roles, and what
   will be kept or dropped (media, deleted, system messages, too-short messages, other
   people's messages that answer nothing of yours).
3. Import runs as a background job with progress and cancel (cancel removes what it added).
   Your consecutive messages within an hour form one entry; the other person's preceding
   message (within 12 hours) becomes its anonymized context. Long notes are split into
   ≤ 3,000-character parts. Entries keep their original dates, are encrypted like all
   entries, and don't appear in the Journal or the nightly fact extraction.
4. The generator then turns them into `pending` examples (`source_kind = import`) for
   review; batch approve works as usual.

## Coverage map and Interview mode
- The Interview screen shows a grid of 14 life areas with the number of approved examples
  in each (goal ≈ 71 per area, so the first 1,000 are balanced). An area is weak when it has
  fewer than 3 examples or less than half the average; weak areas glow.
- "Start interview" asks 5 questions, weakest areas first. With the local (or opted-in
  Claude) generator, a new question is written from a short summary of your approved
  answers in that area (inside `<user_data>`, redacted) and checked against every question
  already asked. Without a generator, or if the model fails or repeats, the built-in
  question bank is used. Each question is stored, so none is ever asked twice.
- An answer is saved as a `reflection` entry (or `checkin` from the Journal), linked to its
  question. The generator then uses the question as context and marks the examples
  `source_kind = interview`. Secret answers are never used.

## Twin Test (how much is it you?)
- **Held-out eval set:** when an example is approved, it may be put in `split = eval` so
  that exactly 10% of approved examples are eval (older approved examples are topped up at
  random when a test starts). An eval example stays eval for good, even after an edit,
  reset or reject, and is never exported to `train.jsonl`.
- **A test run** (about 2 minutes, weekly) takes up to 10 eval examples, the least-tested
  first. The twin answers each question as you, through the generator's model (local by
  default; Claude chat if the generator is off), with your Style Card and memories, minus
  anything from the entry your real answer came from. It never sees your real answer.
- **Automatic score** per item: meaning (embedding cosine similarity to your answer), style
  (Style Card match) and facts (share of the twin's names/numbers found in your answer or
  your confirmed facts): `0.5·meaning + 0.25·style + 0.25·facts`.
- **Blind test:** your answer and the twin's in random order; which one is yours is only
  revealed after you pick. Fooled rate = share of wrong picks (goal 40%+).
- **Twin Score (0-100)** = `100 × (0.5·auto + 0.5·min(1, fooled / 0.5))`; the automatic
  part alone until the blind part is answered. Shown on the Twin Test and Growth screens
  (with a chart over time) and as the avatar's ring. It replaces the Phase 1 maturity score.

## Versions and export
- **Freeze dataset** (Dataset screen → Versions & export, or `POST /api/dataset/snapshots`)
  copies every approved example into a frozen version named `ds-YYYY-MM-DD-vN`. Later
  changes to examples do not change a frozen version, so training on it can be repeated
  exactly. Freezing is refused when nothing changed since the last version.
- **Manifest** (`manifest.json`): version, counts by type, topic, language and source,
  train/eval/edited counts, generator mix, date range, edited weight, and a SHA-256 hash of
  the train and eval contents.
- **Files:** `train.jsonl` and `eval.jsonl` in the OpenAI / Hugging Face chat format, one
  `{"messages": [system, user, assistant]}` per line (works with Unsloth, Axolotl and
  LLaMA-Factory). Edited examples appear twice in `train.jsonl` (weight 2). Eval examples
  are only in `eval.jsonl`.
- **Export** writes to `~/.memory-engine/exports/`, never into the repo:
  - by default an encrypted archive `ds-….meexport` (zip, AES-256-GCM, key from your
    passphrase with Argon2id). Open it with `make open-export FILE=~/.memory-engine/exports/ds-….meexport`,
    which asks for the passphrase and writes the three files next to it;
  - a plain folder with the three files only after you confirm "this file contains your
    personal data, keep it safe".
  Files are created readable by you only (0600). Every export is in the audit log.
- **PII check:** the scanner runs again before freezing and before every export. An
  unredacted secret (IBAN, card, ID number, password, API key) blocks it.

## Rules
- The assistant side is your own words, traceable to a source entry; nothing invented.
- Third parties become roles ("my sister", "a colleague"); secrets never appear.
- Only approved examples are exported; `eval` examples never appear in `train.jsonl`.
- Exports go to `~/.memory-engine/exports/`, encrypted by default, never into the repo.
