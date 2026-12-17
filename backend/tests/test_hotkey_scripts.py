"""make install-hotkey (Phase 4 spec 2.1): the script sets a GNOME custom shortcut that
opens the capture window, and removes it again. gsettings is faked."""

import os
import subprocess
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
FAKE_GSETTINGS = """#!/bin/sh
echo "$@" >> "$LOG"
case "$1 $2" in
  "list-schemas ") echo org.gnome.settings-daemon.plugins.media-keys ;;
  "get org.gnome.settings-daemon.plugins.media-keys") cat "$STATE" 2>/dev/null || echo "@as []" ;;
esac
case "$1" in
  set) [ "$2" = org.gnome.settings-daemon.plugins.media-keys ] && echo "$4" > "$STATE" ;;
esac
exit 0
"""


def _run(tmp_path, *args):
    bindir = tmp_path / "bin"
    bindir.mkdir(exist_ok=True)
    g = bindir / "gsettings"
    g.write_text(FAKE_GSETTINGS)
    g.chmod(0o755)
    env = {
        "PATH": f"{bindir}:/usr/bin:/bin",
        "HOME": str(tmp_path),
        "XDG_DATA_HOME": str(tmp_path / "share"),
        "LOG": str(tmp_path / "log"),
        "STATE": str(tmp_path / "state"),
    }
    out = subprocess.run(
        ["sh", str(REPO / "scripts/install-hotkey.sh"), *args], env=env, capture_output=True, text=True, check=True
    )
    return out.stdout, (tmp_path / "log").read_text()


def test_gnome_install_and_uninstall(tmp_path):
    out, log = _run(tmp_path, "install", "Ctrl+Alt+Space")
    assert "Ctrl+Alt+Space" in out
    assert "binding <Control><Alt>space" in log
    assert f"command {REPO}/scripts/capture-window.sh" in log
    path = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/memory-engine-capture/"
    assert path in (tmp_path / "state").read_text()
    desktop = tmp_path / "share/applications/memory-engine-capture.desktop"
    assert "capture-window.sh" in desktop.read_text()

    _run(tmp_path, "install", "Ctrl+Alt+Space")  # twice: no duplicate entry
    assert (tmp_path / "state").read_text().count(path) == 1

    _run(tmp_path, "uninstall")
    assert path not in (tmp_path / "state").read_text()
    assert not desktop.exists()


def test_capture_window_opens_local_url(tmp_path):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (bindir / "chromium").write_text('#!/bin/sh\necho "$@" > "$OUT"\n')
    (bindir / "curl").write_text("#!/bin/sh\nexit 0\n")
    for f in bindir.iterdir():
        f.chmod(0o755)
    env = {**os.environ, "PATH": f"{bindir}:/usr/bin:/bin", "OUT": str(tmp_path / "out")}
    subprocess.run(["sh", str(REPO / "scripts/capture-window.sh")], env=env, check=True, timeout=10)
    assert "--app=http://127.0.0.1:8765/capture" in (tmp_path / "out").read_text()
