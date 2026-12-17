"""Guard (Phase 5 steps 4-5): a small separate process that watches for dangerous activity.

It runs as the user (no root), never opens the encrypted database, and reports alerts by
sealing them into the Phase 4 inbox (write-only without the passphrase). It is an early
warning helper, not an antivirus."""
