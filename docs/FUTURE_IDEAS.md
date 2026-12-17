# Future ideas (not built yet)

Ideas that came up while building and are deliberately left for later. Nothing here is
available in the app.

## Phone app over the local Wi-Fi (PWA)

From the Phase 4 spec (2.2): a small web app on the phone that talks to Memory Engine over
the home Wi-Fi, so capturing from the phone works without Syncthing.

- Pairing with a short code shown on the computer; the phone gets its own capture-only key.
- TLS with a certificate pinned at pairing time (the app is localhost-only today, and must
  stay that way until this exists and has been reviewed).
- The phone could only write into the sealed inbox, exactly like the hotkey window and the
  CLI; reading would still need the unlocked app on the computer.
- Until then, Syncthing (Settings → Capture from your phone) is the way to capture from the phone.
