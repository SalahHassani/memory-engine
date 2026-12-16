# Memory Engine — one-command workflows. Everything binds to 127.0.0.1 only.
SHELL := /bin/bash
BACKEND := backend
FRONTEND := frontend


.PHONY: install-autostart uninstall-autostart
.PHONY: models doctor training-setup test-training
.PHONY: help setup setup-lite dev run build test test-backend test-frontend audit lint format hooks clean open-export

help:
	@echo "make setup      install everything (incl. local AI models: Whisper, embeddings)"
	@echo "make models     download/verify local voice + VAD models (SHA-256 checked)"
	@echo "make setup-lite install without the large local-model packages"
	@echo "make dev        backend (127.0.0.1:8765) + frontend dev server (127.0.0.1:5173)"
	@echo "make run        build the UI and serve everything from 127.0.0.1:8765"
	@echo "make test       backend + frontend tests and dependency audits"
	@echo "make lint       ruff, mypy, eslint, prettier check, typecheck (what CI runs)"
	@echo "make format     auto-format backend (ruff) and frontend (prettier)"
	@echo "make hooks      install the pre-commit hooks (incl. gitleaks secret scan)"
	@echo "make training-setup  install the separate training environment (training/.venv)"
	@echo "make doctor     check the setup (versions, keyring, models, Ollama, disk, backup, GPU, autostart)"
	@echo "make install-autostart  start the backend (locked) at login + local reminders (systemd user)"
	@echo "make open-export FILE=...  decrypt a dataset export (.meexport) next to the file"

setup:
	cd $(BACKEND) && uv sync --extra ml
	cd $(BACKEND) && uv run python -m app.speech.models download || echo "  (voices not downloaded: replies stay text-only until you run make models)"
	cd $(FRONTEND) && npm ci

models:
	cd $(BACKEND) && uv run python -m app.speech.models download

# Phase 4: the training env is separate (large ML libraries). With an NVIDIA GPU it also
# installs 4-bit loading + Unsloth; without one, real training runs on a rented GPU.
training-setup:
	cd training && uv venv --allow-existing
	@if command -v nvidia-smi >/dev/null 2>&1; then cd training && uv pip install -e ".[train,gpu,dev]"; \
	else echo "  No NVIDIA GPU: installing the small CPU build of PyTorch (for the CPU trial only)."; \
	cd training && uv pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0 && uv pip install -e ".[train,dev]"; fi

test-training:
	cd training && uv run --no-sync pytest

doctor:
	@command -v uv >/dev/null || { echo "  ✗ uv not found. Fix: curl -LsSf https://astral.sh/uv/install.sh | sh"; exit 1; }
	@cd $(BACKEND) && uv run --no-sync python -m app.tools.doctor --repo "$(CURDIR)"

setup-lite:
	cd $(BACKEND) && uv sync
	cd $(FRONTEND) && npm ci

dev:
	@trap 'kill 0' EXIT; \
	(cd $(BACKEND) && uv run uvicorn app.main:create_app --factory --host 127.0.0.1 --port 8765 --reload --reload-dir app) & \
	(cd $(FRONTEND) && npm run dev) & \
	echo ""; echo "  Open http://127.0.0.1:5173"; echo ""; \
	wait

build:
	cd $(FRONTEND) && npm run build

run: build
	@echo "  Open http://127.0.0.1:8765"
	cd $(BACKEND) && uv run python -m app.main

test-backend:
	cd $(BACKEND) && uv run pytest --cov=app --cov-report=term

test-frontend:
	cd $(FRONTEND) && npm test

audit:
	cd $(BACKEND) && uv run pip-audit --progress-spinner off
	cd $(FRONTEND) && npm audit --audit-level=high

lint:
	cd $(BACKEND) && uv run ruff check app tests && uv run ruff format --check app tests && uv run mypy app
	cd $(FRONTEND) && npm run lint && npm run format:check && npm run typecheck

format:
	cd $(BACKEND) && uv run ruff check --fix app tests && uv run ruff format app tests
	cd $(FRONTEND) && npm run format

hooks:
	uv tool install pre-commit
	pre-commit install

open-export:
	@test -n "$(FILE)" || (echo "usage: make open-export FILE=~/.memory-engine/exports/ds-....meexport"; exit 2)
	cd $(BACKEND) && uv run python -m app.tools.open_export "$(abspath $(FILE))"

test: test-backend test-frontend audit

clean:
	rm -rf $(FRONTEND)/dist $(BACKEND)/.pytest_cache
	find $(BACKEND) -name __pycache__ -type d -prune -exec rm -rf {} +

# ---- optional autostart helper (Phase 3): systemd user services, no root ----------
# The backend starts LOCKED (nothing is readable until you unlock in the browser).
# A timer runs `python -m app.reminders notify` every 5 minutes: it reads only the
# plain schedule file (~/.memory-engine/reminders.json) and shows a generic text.
UNIT_DIR := $(HOME)/.config/systemd/user
# Units call scripts/autostart.sh, which finds uv at run time (no hard-coded uv path).
# Paths under your home folder are written with systemd's %h. `make doctor` checks them.
UNIT_REPO := $(subst $(HOME),%h,$(CURDIR))
install-autostart:
	@command -v systemctl >/dev/null || { echo "systemd not found"; exit 1; }
	mkdir -p $(UNIT_DIR)
	printf '%s\n' '[Unit]' 'Description=Memory Engine backend (starts locked)' '' '[Service]' 'ExecStart=$(UNIT_REPO)/scripts/autostart.sh main' 'Restart=on-failure' '' '[Install]' 'WantedBy=default.target' > $(UNIT_DIR)/memory-engine.service
	printf '%s\n' '[Unit]' 'Description=Memory Engine local reminder' '' '[Service]' 'Type=oneshot' 'ExecStart=$(UNIT_REPO)/scripts/autostart.sh reminders' > $(UNIT_DIR)/memory-engine-reminders.service
	printf '%s\n' '[Unit]' 'Description=Memory Engine reminders every 5 minutes' '' '[Timer]' 'OnCalendar=*:0/5' 'Persistent=false' '' '[Install]' 'WantedBy=timers.target' > $(UNIT_DIR)/memory-engine-reminders.timer
	systemctl --user daemon-reload
	systemctl --user enable --now memory-engine.service memory-engine-reminders.timer
	@echo "  Installed. Open http://127.0.0.1:8765 and unlock. Turn reminders on in Settings."

uninstall-autostart:
	-systemctl --user disable --now memory-engine.service memory-engine-reminders.timer
	rm -f $(UNIT_DIR)/memory-engine.service $(UNIT_DIR)/memory-engine-reminders.service $(UNIT_DIR)/memory-engine-reminders.timer
	systemctl --user daemon-reload
