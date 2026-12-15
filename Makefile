# Memory Engine — one-command workflows. Everything binds to 127.0.0.1 only.
SHELL := /bin/bash
BACKEND := backend
FRONTEND := frontend

.PHONY: help setup setup-lite dev run build test test-backend test-frontend audit clean

help:
	@echo "make setup      install everything (incl. local AI models: Whisper, embeddings)"
	@echo "make setup-lite install without the large local-model packages"
	@echo "make dev        backend (127.0.0.1:8765) + frontend dev server (127.0.0.1:5173)"
	@echo "make run        build the UI and serve everything from 127.0.0.1:8765"
	@echo "make test       backend + frontend tests and dependency audits"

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
	cd $(BACKEND) && uv run pytest

test-frontend:
	cd $(FRONTEND) && npm test

audit:
	cd $(BACKEND) && uv run pip-audit --progress-spinner off
	cd $(FRONTEND) && npm audit --audit-level=high

test: test-backend test-frontend audit

clean:
	rm -rf $(FRONTEND)/dist $(BACKEND)/.pytest_cache
	find $(BACKEND) -name __pycache__ -type d -prune -exec rm -rf {} +
