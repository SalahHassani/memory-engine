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

## Rules
- The assistant side is your own words, traceable to a source entry; nothing invented.
- Third parties become roles ("my sister", "a colleague"); secrets never appear.
- Only approved examples are exported; `eval` examples never appear in `train.jsonl`.
- Exports go to `~/.memory-engine/exports/`, encrypted by default, never into the repo.
