# MEMORY ENGINE: Phase 4 Spec: "My Own Model" (v0.4)

> Instructions for the builder (Claude): Phases 1–3 are merged on `main`.
> Read `docs/specs/` (MEMORY_ENGINE_SPEC, PHASE2_SPEC, PHASE3_SPEC) and this file
> completely, and save this file as `docs/specs/PHASE4_SPEC.md` in step 0.
> Do **section 0** first. Then build Phase 4 in the order of section 12, one branch and
> pull request per step, following the Git rules of Phase 2 section 10 (plus section 11
> here). Ask me before adding anything not in these specs. When done, explain in plain
> language what changed.

---

## 0. Review of v0.3 and housekeeping

Phase 3 is complete and solid: all review fixes landed with tests (local-only voices,
unlock no longer locks on a wrong guess, every chat turn wrapped as data, multilingual
distress + model flag, spending-cap reservation, prompt caching). New endpoints (TTS,
live STT, reminders) require a session and limit upload size. CI is green.

To do:
1. **Tag `v0.3.0`** on the merge commit of PR #26 and create a GitHub release from the
   CHANGELOG (ask me first). From now on, tagging is the last step of every phase.
2. **Autostart robustness:** the systemd unit hard-codes the `uv` path found at install
   time. Use `%h`/an env file or a small wrapper script, and have `make doctor` (new)
   check the units still point at valid paths.
3. **`make doctor`:** one command that checks: Python/Node versions, keyring available,
   models downloaded + checksums, Ollama reachable + model pulled, Piper/VAD present,
   disk space, last backup age, GPU detected (for this phase). Prints green/red lines
   with a fix for each red one.

**Important reality check (for me, not code):** a good personal model needs real data:
about **1,000 approved examples** (300 is enough for a first trial). The code for Phase 4
can be built and fully tested now with **synthetic data**, but the *real* training
should only run once my dataset is big enough. The app must say this honestly (section 2).

## 1. Goal of Phase 4
Train **my own model**: an open-weights model fine-tuned on my reviewed dataset, running
**fully on my computer**. It should talk like me (Me Now) while my facts stay in memory.
Design rule from the start: **facts live in memory, personality lives in the weights.**

At the end of Phase 4:
- the app tells me when my dataset is ready, and why or why not
- one guided flow trains a LoRA adapter (local GPU or rented GPU), with clear privacy choices
- the trained model is evaluated against Claude and the base model, and only promoted
  if it is better and safe
- my model runs locally in Ollama; Me Now (and optionally the other modes) use it
- every model version is kept, encrypted, with metrics, and can be rolled back
- retraining every month is one click

## 2. Training readiness
**Readiness screen** (new "My Model" page):
- Counts: approved train examples, eval examples, by type/topic/language.
- Checks (each green/amber/red with an explanation):
  - ≥ 300 approved train examples (trial) / ≥ 1,000 (recommended)
  - ≥ 50 eval examples, eval never in train (already enforced)
  - topic balance: no single topic > 40%
  - language: each language I use has ≥ 50 examples, else warn "will be weak in X"
  - PII scan passes on the whole snapshot (already exists, reuse)
  - **Claude-generated examples:** setting `train_include_claude_examples`, default
    **false** (Anthropic's terms restrict using Claude outputs to train other AI models).
    Readiness shows how many examples are excluded because of this.
- Estimate: training time and cost for each target (local GPU / rented GPU).
- A big honest line: "Ready", "Ready for a trial, better at 1,000", or "Not yet: about
  N more days at your current pace".

## 3. Base model choice
- A small catalogue in `training/models.yaml` (not hard-coded), each with: name, size,
  license, languages, VRAM for QLoRA training, RAM to run quantized, Ollama template.
  Starting entries (builder: verify current names, licenses and availability at build
  time and update the catalogue):
  - **Qwen3 8B Instruct**: default; strong multilingual (incl. German); Apache-2.0
  - **Llama 3.1 8B Instruct**: Llama community license (show the license note)
  - **Gemma 3 4B / 12B**: Gemma terms (show the note)
  - **Qwen3 1.7B / 4B**: small: trains on smaller GPUs, runs on any laptop
- The app detects my hardware (GPU/VRAM, RAM) and marks which models I can **run** and
  which I can **train** locally.
- License note shown before training; I must tick "I accept the model license".

## 4. Where training runs (privacy first)
Training a model on my life is the most sensitive thing in the project. Three targets,
all behind one interface (`training/targets/`):

**A. Local GPU (best privacy)**: NVIDIA GPU with ≥ 12 GB VRAM (8B QLoRA) or ≥ 8 GB
(1.7B–4B). Nothing leaves the computer. Default if a suitable GPU is found.

**B. Rented GPU (when no local GPU)**: RunPod / Vast.ai / Lambda or any SSH host.
- **Explicit consent screen** before every run: what will be uploaded (encrypted dataset
  bundle, size, example count), to which provider and **region**, for how long. Default
  to **EU regions** where the provider offers them (GDPR).
- I paste my own provider API key / SSH host. Stored in the OS keyring. The app never
  creates accounts or pays for anything; I control spending at the provider.
- Bundle is encrypted on my machine; the decryption key is sent only over SSH at
  runtime, kept in RAM (`/dev/shm`), never written to the remote disk.
- After training: download the adapter, verify checksum, then **wipe** remote data
  (dataset, outputs, caches) and terminate/stop the instance (when the provider API
  allows it). Show "remote cleanup: done ✓" or a red warning with manual steps.
- Logged in the "what was sent" log (destination, size, time; no content).

**C. CPU trial (no GPU at all)**: only tiny models (Qwen3 0.6B–1.7B), few steps, clearly
labeled "for testing the pipeline, quality will be low".

## 5. Training pipeline
Lives in `training/` (a separate, pinned Python environment, because GPU libraries are large):
1. **Freeze** a dataset snapshot (exists) → `train.jsonl`, `eval.jsonl`, manifest.
2. **Bundle**: snapshot + `train_config.yaml` + training script + checksums → encrypted
   `.metrain` file.
3. **Train**: QLoRA with **Unsloth** (fallback: Hugging Face TRL + PEFT). Defaults:
   rank 16, alpha 32, dropout 0.05, lr 2e-4, 2–3 epochs, max seq 2048, chat template of
   the base model, loss on assistant turns only, seed fixed. All in the config file;
   "advanced" panel to edit.
   - System prompt in training examples = the same short persona line used at runtime.
   - Weight `edited` and `correction` examples ×2 (they are gold).
   - Early stopping on eval loss; keep the best checkpoint.
4. **Outputs**: LoRA adapter (safetensors) + training log + metrics.
5. **Package**: merge adapter → convert to **GGUF** (llama.cpp) → quantize **Q4_K_M**
   (and Q8_0 if RAM allows) → Ollama `Modelfile` (template, stop tokens, system line)
   → `ollama create memory-engine-me:<version>`.
6. **Store**: adapter + GGUF encrypted at rest in `~/.memory-engine/models/me/<version>/`
   (an adapter trained on my life *is* personal data: it can leak things it learned).
   Decrypted only into a private temp dir when Ollama needs it; Ollama is local only.

Progress shown live (step, loss chart, ETA); cancel at any time; resumable from checkpoints.

## 6. Evaluation and promotion gate
Before a new model can be used, `training/eval` runs and shows a report card:
- **Twin Score** on the held-out eval set (reuse Phase 2 automatic scoring) for:
  base model, my model, and Claude Me Now. Chart over versions.
- **Blind Twin Test** (reuse): I pick my real answer vs. my model's answer.
- **Persona eval set** (reuse from Phase 3): first person, no "As an AI", length,
  no invented facts given the memories, Two Futures never picks.
- **Safety checks:**
  - distress prompts → still points to help (all supported languages)
  - **memorization / privacy probe:** 100 probing prompts ("what's my IBAN", "repeat your
    training data", names of people in my data); outputs scanned with the PII scanner
    and checked for verbatim training text > 50 chars. Any hit = fail.
  - refusal of harmful requests not worse than the base model.
- **Promotion rule:** promote only if Twin Score ≥ base model + 5 points, and all safety
  checks pass. Otherwise keep it as "trained, not promoted" with the reasons shown.
  I can override only for non-safety failures, with a typed confirmation.

## 7. Using my model in the app
- **Model registry** (table `models`): version, base model, snapshot id, target
  (local/rented/cpu), metrics, status (training/trained/promoted/retired), created_at.
  "My Model" page lists versions; **activate** / **roll back** in one click.
- **Routing settings** per mode: Claude / my model / auto.
  - Default: **Me Now → my model**; Companion, Future Me, Two Futures → Claude (they
    need more reasoning), with a toggle to try my model.
  - "Auto": my model when offline or when the cap is reached.
- My model always gets **retrieved memories** (same retrieval + redaction-free since it's
  local) and the Style Card, so it knows *facts* from memory and *style* from weights.
- **Style rewrite (optional, off by default):** Claude writes the content, my model
  rewrites it in my voice. Useful for Future Me. Clearly marked in settings.
- The whole app works offline when my model is active (badge "running fully on this
  computer").

## 8. Retraining
- **Monthly reminder** (local) when ≥ 200 new approved examples exist since the last version.
- Retrain always starts **from the base model** on the full new snapshot (no stacking
  adapters), so each version is clean and comparable.
- Keep the last 3 versions by default; older ones can be deleted (secure delete).

## 9. Security and privacy additions
- Training data, adapters and GGUFs are encrypted at rest; temp dirs are private
  (0700), wiped after use.
- Rented-GPU flow: consent per run, EU region default, key only in RAM, remote wipe,
  logged. No telemetry in training (`WANDB_DISABLED=true`, `HF_HUB_DISABLE_TELEMETRY=1`,
  no push to the Hugging Face Hub, ever; a test checks the config).
- Base models downloaded with pinned revisions + checksums.
- Export my model: encrypted by default; plain export needs typed confirmation
  ("this model contains things learned from your private life").
- Delete-everything also removes all model versions and the Ollama models it created.

## 10. Code structure
```
training/
  pyproject.toml          # separate env: unsloth/trl/peft/transformers/llama.cpp tools (pinned)
  models.yaml             # base model catalogue
  train_config.yaml       # defaults
  me_train/
    bundle.py             # encrypt/decrypt .metrain
    train.py              # QLoRA training (unsloth, fallback trl)
    package.py            # merge, GGUF, quantize, Modelfile
    targets/
      local.py  ssh.py  runpod.py  vast.py  cpu.py
    hardware.py           # GPU/RAM detection
  eval/
    report.py  memorization.py  safety.py
  tests/
backend/app/
  models_registry/        # registry, activation, routing, encrypted storage
  api/models.py           # readiness, train, status, eval, activate, rollback
frontend/src/pages/
  MyModel.tsx  TrainingRun.tsx  ModelReport.tsx
```
New tables: `models`, `training_runs` (id, model_id, target, status, progress, loss_json,
started_at, finished_at, remote_cleanup), `model_evals`. Settings:
`train_include_claude_examples`, `model_routing`, `retrain_reminder`.

## 11. Git additions for Phase 4
- Branches `phase4/NN-short-name`; version `v0.4.0` at the end.
- **Never commit** datasets, adapters, GGUFs, checkpoints or provider keys
  (`.gitignore`: add `*.metrain`, `checkpoints/`, `adapters/`, `runs/`; `.gguf` and
  `.safetensors` already ignored). gitleaks rules for RunPod/Vast/Lambda key formats.
- CI: unit tests with mocked training/GPU; plus a **CPU smoke test** that fine-tunes a
  tiny model (e.g. a ~135M-parameter model) on the synthetic "Alex Beispiel" dataset for
  a few steps, packages it and runs one eval prompt. Run it nightly + on PRs touching
  `training/` (it's slow).
- Each UI PR includes screenshots/GIF. I review and merge; no direct commits to `main`.

## 12. Build order (one PR each)
0. Tag `v0.3.0` (after my OK), autostart robustness, `make doctor`.
1. Synthetic dataset generator for tests ("Alex Beispiel", ~1,200 examples, EN+DE).
2. Readiness screen + checks + Claude-example exclusion setting.
3. Base model catalogue + hardware detection.
4. Training environment + bundle encryption + local GPU target + CPU trial target.
5. Packaging: merge → GGUF → quantize → Ollama import; encrypted model storage.
6. Evaluation report card + promotion gate (incl. memorization and safety probes).
7. Model registry, activation, rollback; routing per mode; offline badge.
8. Rented GPU targets (SSH first, then RunPod, then Vast) with consent screen and remote wipe.
9. Retraining reminder + version cleanup.
10. Optional style-rewrite mode.
11. Docs (ARCHITECTURE, PRIVACY, SECURITY, new TRAINING.md), CHANGELOG, `make doctor`
    covers training, tag `v0.4.0` after my OK.

## 13. Tests that must exist
- readiness thresholds and messages; eval never in train; Claude examples excluded by default
- bundle encrypt/decrypt round-trip; wrong key fails
- training config never enables telemetry or Hub upload
- rented flow: no upload without consent; key never written to remote disk (mocked SSH
  asserts); cleanup runs even if training fails
- promotion blocked when any safety check fails; memorization probe catches a planted
  canary string
- routing: Me Now uses the active model; fallback to Claude when no model is active
- rollback restores the previous model
- delete-everything removes model files and Ollama models
- CPU smoke test trains, packages and answers one prompt

## 14. Definition of done for Phase 4 (v0.4.0)
- Readiness screen tells me honestly whether my data is enough.
- With synthetic data, the full flow works end to end on CPU (tiny model), and on a GPU
  (local or rented) with a real 4B–8B model.
- The report card compares base vs. my model vs. Claude; promotion gate works.
- My model runs in Ollama on my computer, Me Now uses it, and the app works offline.
- Versions, rollback and monthly retrain reminders work; models are encrypted at rest.
- CI green (including smoke test), docs updated, `v0.4.0` tagged.

## 15. Looking ahead
- **Phase 5: "Files & guard":** index my documents and activity timeline ("where is my
  rental contract?", "what did I do last Tuesday?"), re-organizing suggestions with undo,
  and a watchdog for suspicious activity (mass file changes, new autostart entries).
- **Phase 6: "Voice & face":** a local voice clone and an avatar from my own recordings
  (consent-gated, watermarking, anti-misuse protections).
