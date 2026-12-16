#!/bin/sh
# Opens the quick-capture window (Phase 4). `make install-hotkey` binds it to a global
# hotkey (default Ctrl+Alt+Space). Talks only to the app on 127.0.0.1.
set -u
REPO="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
PORT="${MEMORY_ENGINE_PORT:-8765}"
URL="http://127.0.0.1:$PORT/capture"
TITLE="Quick capture"

running() {
  command -v curl >/dev/null 2>&1 || return 0  # can't check: just try
  curl -fs -o /dev/null --max-time 1 --noproxy '*' "http://127.0.0.1:$PORT/api/auth/status"
}

if ! running; then
  # The app isn't running: ask with a plain dialog and seal the note into the inbox.
  TEXT=""
  if command -v zenity >/dev/null 2>&1; then
    TEXT=$(zenity --entry --title="$TITLE" --text="What's on your mind?" --width=440 2>/dev/null) || exit 0
  elif command -v kdialog >/dev/null 2>&1; then
    TEXT=$(kdialog --title "$TITLE" --inputbox "What's on your mind?" 2>/dev/null) || exit 0
  else
    command -v notify-send >/dev/null 2>&1 && notify-send "Memory Engine" "Not running. Start it, or use: me note \"...\""
    exit 1
  fi
  [ -n "$TEXT" ] || exit 0
  if "$REPO/cli/me" note "$TEXT" >/dev/null 2>&1; then
    command -v notify-send >/dev/null 2>&1 && notify-send "Memory Engine" "Got it."
  fi
  exit 0
fi

keep_on_top() {
  # X11 only (Wayland doesn't let other programs do this).
  command -v wmctrl >/dev/null 2>&1 || return 0
  for _ in 1 2 3 4 5 6 7 8 9 10; do
    sleep 0.3
    wmctrl -r "$TITLE" -b add,above 2>/dev/null && return 0
  done
}

for b in chromium chromium-browser google-chrome google-chrome-stable brave-browser microsoft-edge vivaldi; do
  if command -v "$b" >/dev/null 2>&1; then
    keep_on_top &
    exec "$b" --app="$URL" --window-size=520,240 --class=memory-engine-capture >/dev/null 2>&1
  fi
done
if command -v firefox >/dev/null 2>&1; then
  keep_on_top &
  exec firefox --new-window "$URL"
fi
exec xdg-open "$URL"
