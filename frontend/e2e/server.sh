#!/bin/sh
# Starts the real backend for the browser tests: fresh temp data folder, test port,
# no model downloads. The UI must be built first (npm run build).
set -eu
HOME_DIR="$(mktemp -d)"
cd "$(dirname "$0")/../../backend"
MEMORY_ENGINE_HOME="$HOME_DIR" MEMORY_ENGINE_PORT=8799 MEMORY_ENGINE_EMBEDDER=hash \
  exec uv run --no-sync python -m app.main
