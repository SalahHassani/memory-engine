#!/bin/sh
# Wrapper used by the systemd user units (make install-autostart). It finds `uv` at
# run time instead of hard-coding the path found at install time, so updating or
# moving uv does not break autostart. Usage: autostart.sh main | reminders | guard
set -eu
cd "$(dirname "$0")/../backend"
# systemd user services get a minimal PATH; add the usual per-user install places.
PATH="$HOME/.local/bin:$HOME/.cargo/bin:/usr/local/bin:/usr/bin:/bin:$PATH"
[ -f "$HOME/.config/memory-engine/autostart.env" ] && . "$HOME/.config/memory-engine/autostart.env"
UV="${MEMORY_ENGINE_UV:-$(command -v uv || true)}"
if [ -z "$UV" ] || [ ! -x "$UV" ]; then
  echo "memory-engine: uv not found. Install it (https://docs.astral.sh/uv/) or set MEMORY_ENGINE_UV in ~/.config/memory-engine/autostart.env, then run: make doctor" >&2
  exit 127
fi
case "${1:-main}" in
  main) exec "$UV" run python -m app.main ;;
  reminders) exec "$UV" run python -m app.reminders notify ;;
  guard) exec "$UV" run python -m app.guard ;;
  *) echo "usage: $0 main|reminders|guard" >&2; exit 2 ;;
esac
