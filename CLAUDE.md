# CLAUDE.md: rules for every thread (read this, then docs/CONTEXT.md)

Memory Engine: private, local-first digital twin. Python/FastAPI backend + React frontend.
Start with `docs/CONTEXT.md` (the project map). Do NOT read all of `docs/specs/`:
open only the section of the current phase spec that your step needs.

## Token-saving rules (strict)
- **One build step per thread** (at most 2-3 small PRs). When the PR is open and CI is
  green: write a 3-line summary and stop. Do not start the next step.
- Read only what the step needs. Search (`grep -rn`, `rg`) before opening files; read
  file sections (line ranges), not whole files. Never re-read an unchanged file.
- Never open: `package-lock.json`, `uv.lock`, `dist/`, `node_modules/`, coverage reports,
  test fixtures bigger than needed, old specs.
- Keep tool output small: `pytest -q -x <paths>` for the tests you touched,
  `| tail -30` on long output, `git diff --stat` before full diffs.
- Full test suite (`make test`) only once, right before opening the PR.
- Batch shell commands into one call where possible.
- CI: check once after pushing. If it fails, fix once; if it fails again, stop and report.
  Never poll CI in a loop.
- No screenshots/GIFs unless I ask. PR description ≤ 10 lines: what, why, how to test, checklist.
- Short replies. No re-explaining the spec, no long plans: just do the step.
- No extra features, refactors or docs beyond the step.
- Blocked or unsure: stop and ask in 2 lines instead of exploring.
- If the conversation gets long, finish the current PR and stop rather than continue.

## Hard rules (never break)
- Never commit personal data, real documents, datasets, models, `.env`, keys.
- Tests use only the synthetic profile "Alex Beispiel".
- Branch per step (`phaseN/NN-short-name`), Conventional Commits, PR to `main`.
- Never merge, force-push or commit to `main`. I review and merge.
- Privacy rules from `docs/CONTEXT.md` section "Rules" apply to every change.

## Commands
`make dev` run app · `cd backend && uv run pytest -q -x tests/<file>` one test file ·
`cd frontend && npx vitest run <file>` one frontend test · `make lint` · `make test` full
suite (once, before PR) · `make doctor` environment check.
