#!/bin/sh
# Bind the quick-capture window to a global hotkey (Phase 4).
#   install-hotkey.sh install [Ctrl+Alt+Space] | uninstall
# GNOME: custom keyboard shortcut (gsettings). KDE Plasma: a global shortcut on a desktop
# entry. Anything else: prints what to bind by hand.
set -eu
REPO="$(cd "$(dirname "$(readlink -f "$0")")/.." && pwd)"
CMD="$REPO/scripts/capture-window.sh"
KEY="${2:-Ctrl+Alt+Space}"
APPS="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
DESKTOP="$APPS/memory-engine-capture.desktop"
GPATH="/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/memory-engine-capture/"
GSCHEMA="org.gnome.settings-daemon.plugins.media-keys"
GITEM="org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:$GPATH"

gnome_key() {  # Ctrl+Alt+Space -> <Control><Alt>space
  out=""
  for part in $(echo "$1" | tr '+' ' '); do
    case "$(echo "$part" | tr 'A-Z' 'a-z')" in
      ctrl|control) out="$out<Control>" ;;
      alt) out="$out<Alt>" ;;
      shift) out="$out<Shift>" ;;
      super|meta|win) out="$out<Super>" ;;
      *) out="$out$(echo "$part" | tr 'A-Z' 'a-z')" ;;
    esac
  done
  echo "$out"
}

has_gnome() { command -v gsettings >/dev/null 2>&1 && gsettings list-schemas 2>/dev/null | grep -qx "$GSCHEMA"; }
kwrite() { command -v kwriteconfig6 >/dev/null 2>&1 && echo kwriteconfig6 || { command -v kwriteconfig5 >/dev/null 2>&1 && echo kwriteconfig5; }; }

install() {
  chmod +x "$CMD" "$REPO/cli/me"
  mkdir -p "$APPS"
  printf '%s\n' '[Desktop Entry]' 'Type=Application' 'Name=Memory Engine: Quick capture' \
    'Comment=Capture a thought in seconds' "Exec=$CMD" 'Icon=accessories-text-editor' 'Terminal=false' \
    'Categories=Utility;' "X-KDE-Shortcuts=$KEY" > "$DESKTOP"
  if has_gnome; then
    list=$(gsettings get "$GSCHEMA" custom-keybindings)
    case "$list" in
      *"$GPATH"*) ;;
      "@as []"|"[]") gsettings set "$GSCHEMA" custom-keybindings "['$GPATH']" ;;
      *) gsettings set "$GSCHEMA" custom-keybindings "$(echo "$list" | sed "s|]$|, '$GPATH']|")" ;;
    esac
    gsettings set "$GITEM" name 'Memory Engine quick capture'
    gsettings set "$GITEM" command "$CMD"
    gsettings set "$GITEM" binding "$(gnome_key "$KEY")"
    echo "  Hotkey $KEY set (GNOME custom shortcut)."
  elif [ -n "$(kwrite)" ]; then
    "$(kwrite)" --file kglobalshortcutsrc --group services --group memory-engine-capture.desktop --key _launch "$KEY"
    echo "  Hotkey $KEY set (KDE). Log out and in once if it doesn't react yet."
  else
    echo "  Couldn't set the hotkey automatically on this desktop."
    echo "  Bind $KEY in your desktop's keyboard settings to: $CMD"
  fi
  echo "  Try it: $KEY (or run $CMD). Allow the microphone once for hold-to-talk."
}

uninstall() {
  rm -f "$DESKTOP"
  if has_gnome; then
    list=$(gsettings get "$GSCHEMA" custom-keybindings)
    new=$(echo "$list" | sed "s|, '$GPATH'||; s|'$GPATH', ||; s|'$GPATH'||")
    gsettings set "$GSCHEMA" custom-keybindings "$new"
    gsettings reset-recursively "$GITEM" 2>/dev/null || true
  elif [ -n "$(kwrite)" ]; then
    "$(kwrite)" --file kglobalshortcutsrc --group services --group memory-engine-capture.desktop --key _launch --delete
  fi
  echo "  Hotkey removed."
}

case "${1:-install}" in
  install) install ;;
  uninstall) uninstall ;;
  *) echo "usage: $0 install [Ctrl+Alt+Space] | uninstall" >&2; exit 2 ;;
esac
