# Memory Engine — one-command workflows. Everything binds to 127.0.0.1 only.
SHELL := /bin/bash
BACKEND := backend
FRONTEND := frontend

.PHONY: help setup setup-lite dev run build test test-backend test-frontend audit lint format hooks clean open-export

help:
	@echo "make setup      install everything (incl. local AI models: Whisper, embeddings)"
	@echo "make setup-lite install without the large local-model packages"
	@echo "make dev        backend (127.0.0.1:8765) + frontend dev server (127.0.0.1:5173)"
	@echo "make run        build the UI and serve everything from 127.0.0.1:8765"
	@echo "make test       backend + frontend tests and dependency audits"
	@echo "make lint       ruff, mypy, eslint, prettier check, typecheck (what CI runs)"
	@echo "make format     auto-format backend (ruff) and frontend (prettier)"
	@echo "make hooks      install the pre-commit hooks (incl. gitleaks secret scan)"
	@echo "make open-export FILE=...  decrypt a dataset export (.meexport) next to the file"

setup:
	cd $(BACKEND) && uv sync --extra ml
	cd $(FRONTEND) && npm ci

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
