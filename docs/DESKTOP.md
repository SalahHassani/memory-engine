# Desktop app (window + tray)

A small Tauri 2 shell around the app you already run. The backend stays the systemd user
service on `127.0.0.1:8765` (`make install-autostart`); the desktop app only shows it.

## Install

From a CI run: download the `memory-engine-desktop` artifact, then
`sudo apt install ./Memory\ Engine_*_amd64.deb` (or make the `.AppImage` executable and run it).

Build it yourself (needs Rust and these libraries once):

    sudo apt install libwebkit2gtk-4.1-dev libayatana-appindicator3-dev librsvg2-dev libxdo-dev libssl-dev file
    curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
    make desktop-build      # packages in desktop/src-tauri/target/release/bundle/
    make desktop            # or run it straight from the source

## What it does

- One window. If the backend isn't running yet, it shows how to start it and opens the
  app as soon as it answers.
- Closing the window keeps it in the tray. Tray menu: Open, Quick capture, Guard status,
  Lock now, Start on login, Quit.
- Only one copy runs: starting it again brings the window forward.
- Start on login starts it hidden in the tray (`--hidden`).
- `MEMORY_ENGINE_PORT` changes the port, like for the backend.

## Security

- The window may only go to `127.0.0.1:<port>` and the bundled start page. Other
  `https` links open in your browser; everything else is blocked.
- No window gets Tauri IPC (no capabilities): the pages can't call into the shell.
  The tray talks to the page with plain DOM events ("Lock now"), so the page locks with
  its own session; the shell never sees your passphrase, session or data.
- The app's CSP is unchanged (the backend sends it). The start page has its own strict CSP.
