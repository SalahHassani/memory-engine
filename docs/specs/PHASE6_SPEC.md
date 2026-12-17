# Phase 6 Spec: "Real App, Look & Insights" (lean, v0.6)

Start after Phase 5 is merged and tagged `v0.5.0`. Read `CLAUDE.md` and `docs/CONTEXT.md`,
then only the section for your step. One step = one PR. **No training in this phase.**

## 1. Goal
Memory Engine should look and feel like a finished, carefully designed product. That means
a real desktop app with a tray icon, one calm design system used everywhere, and motion
that helps instead of decorating. It also adds a timeline and a weekly "what changed" view,
a file organizer that asks before it does anything, cheaper background AI, and a stronger
guard. Everything stays local, private and reversible.

Out of scope: training (Phase 7), voice and face (Phase 8), and anything that needs a
server, an account or the internet.

## 2. Decisions for you (approve or change)
| # | Question | My pick | Why | Alternative |
|---|---|---|---|---|
| D1 | Colours | **Steel gray + ice blue + one fire-orange accent** | Calm and technical, fits "private and safe". Blue-tinted grays come naturally. Orange marks the one most important action. Red only for errors and high guard alerts. | Burgundy + blush pink (warmer, more like a diary) |
| D2 | Desktop app | **Tauri 2 window + tray** around the existing backend (backend stays the systemd service) | Small download (~10 MB), safe by default, gives a tray, start on login and a single window. No Python packaging problems. | Installable web app (PWA): no tray, but no Rust needed |
| D3 | UI libraries | **Stay with Tailwind + Framer Motion**, own components | One consistent foundation, no CDN, no bloat. Recipes from Transitions/Bento are copied as ideas, not as packages. | Add one kit (e.g. Aceternity) for showy effects |
| D4 | Fonts | **Noto Sans + Noto Sans Mono, bundled** (npm `@fontsource`) | Good German characters, slashed zero in the mono font, no Google Fonts request (privacy, CSP). | System fonts only |

## 3. Design standards (a toolbox, not a checklist)
**Rule zero:** use a standard only where it fits and makes this app clearer, calmer or
safer. Don't force any rule, effect or principle onto a screen just to tick it off. When
a rule doesn't fit, skip it and say why in the PR. Working features and readability always
beat decoration.

**Tokens** (`frontend/src/styles/tokens.css`, the only place for raw values): colour scales
with the same hue across all shades (50–950), blue-tinted neutrals (no pure gray), text
tinted on coloured backgrounds, brand colours softer in dark mode; spacing scale (4 px
base); type scale with tighter line height for headings than body; radii; shadows in 2–3
thin layers (thinner on coloured backgrounds); motion durations and easings. Contrast
checked (WCAG AA) for every text/background pair, light and dark.

**Layout and type:** fewer borders and lines (group by spacing and soft background areas
instead), more space above headings than below, more horizontal than vertical padding,
baseline-aligned mixed sizes, sentence case everywhere, short left-aligned paragraphs,
labels above fields (never placeholder-only), numbers right-aligned in tables, no
horizontal overflow at 360 px to 1920 px, visible focus ring on every control.

**UX rules:** one primary action per screen (orange); destructive actions away from save or
confirm and always confirmed; button labels say what happens ("Save entry", not "Submit");
empty states with one clear next step; skeletons instead of spinners for lists; progressive
disclosure (Settings split into sections with a search, advanced options folded away);
recognition over recall (recent items, suggestions); defaults are the safe choice.

**Motion** (`frontend/src/lib/motion.ts`, shared presets only):
- entrances use ease-out; movement on screen uses ease-in-out; exits about 20% shorter than entrances
- dropdowns and popovers take 150–250 ms, start at scale 0.95, grow from their trigger and shrink back to it
- list rows stagger by about 30 ms; pressed buttons scale to 0.97
- icons swap with a crossfade plus a little scale and blur; successful actions get a soft pulse
- the next state comes in while the old one leaves (no blank frames); shared elements reuse their layout id
- no spring bounce on ordinary UI; nothing animates while you drag or type
- `prefers-reduced-motion` turns movement into simple fades; everything stays smooth (60 fps target, never below 24)

Effects that fit this app (optional, each in one place at most): number count-up (Insights), skeleton-to-content
reveal, success check animation, toast in/out, error shake on a wrong passphrase, light
sweep on the avatar when it learns something new, confetti only for real milestones (for
example the first 100 entries). Not used: glitch, particles, parallax, gooey.

**Ethical behaviour design.** Use only where it really helps me. Possible: endowed progress ("your twin knows 34% of you"),
fresh start (new week or month prompts), Zeigarnik (an unfinished interview is gently shown
again), peak-end (a session ends on something warm), identity habits ("you're someone who
reflects"), Tamagotchi effect (the avatar visibly grows). **Never:** fake urgency, scarcity,
FOMO, guilt about streaks, sunk-cost pressure or loss-framed nagging. A test checks the
copy for these patterns.

**Doesn't apply to this app** (local, one user, no server): domain, HTTPS, sitemap and
Search Console, SEO and Open Graph, analytics, payments and coupons, admin roles, email
verification, webhooks, the client video and maintenance plan. The window still gets a
title, favicon and app icons.

## 4. Steps (one PR each)
**Step 0: housekeeping.** Update the Phase 5 status in CONTEXT.md, tag `v0.5.0` (after your OK).
Add Playwright with 3 smoke tests (unlock, add entry, search) and an axe accessibility check.

**Step 1: design system.** Tokens (D1, D4), dark mode, focus rings, base styles, `motion.ts`.
Replace hard-coded colours (for example `#5b6ee1` in `index.css`) with tokens. A token
page for development only (`/dev/tokens`, not in the build).

**Step 2: components.** Button, Input/Field (label above, error text), Select/Dropdown,
Popover, Dialog/Confirm, Toast, Skeleton, EmptyState, Tabs, Card. All keyboard-usable and
tested. Old `.btn`/`.card` classes moved over.

**Step 3: app shell and pages.** New navigation (sidebar on wide screens, bottom bar when
narrow), Ctrl+K stays. Pass over Home, Journal, Memory, Goals, Vault, Import and Settings
with the rules in section 3. Settings gets sections and a search. Checked with screenshots
at 360, 768 and 1440 px, light and dark.

**Step 4: desktop app (D2).** `desktop/` Tauri shell that opens `127.0.0.1:8765`, with a
tray (open, quick capture, lock now, guard status), start on login, one instance only, app
icons, and `.deb`/AppImage built in CI. It talks only to localhost; the CSP is unchanged.

**Step 5: insights.** A timeline page that shows entries, files, key dates and guard
alerts on one scrollable line, with filters. A weekly "what changed" card: new facts, mood
trend, finished goals, files added, upcoming dates. Count-up numbers. The local model writes
the summary by default; Claude only if routing says so; secret items never.

**Step 6: file organizer.** Suggestions such as "move 12 payslips to Finance/Payslips/2026"
or "rename scan_001.pdf to 2026-03 Mietvertrag.pdf". You see a preview list, choose what
to apply, and every change goes into an undo log ("Undo last organize"). It never deletes,
never touches excluded or secret folders, and never overwrites files.

**Step 7: cheaper and lighter.** Use the Batch API for background jobs that aren't urgent
(about 50% cheaper), with the result arriving within 24 h. Battery mode: on battery,
heavy jobs (OCR, embeddings, batch) wait. The Cost page shows money saved.

**Step 8: guard+.** Alert when a new program starts listening on a network port (user's
own processes, `/proc/net`). A "Quarantine" button on risky downloads moves the file into
a locked folder (no permissions) and can restore it. Alerts are grouped so 20 files make
one alert.

**Step 9: security review and release.** Run the claude-security scan on the whole repo
and check this list against the real code: CSRF and Origin/Host checks; session cookie
(HttpOnly, SameSite=Strict, expiry, lock = revoke); rate limiting on unlock/recover; no
secrets in the frontend bundle or in logs; parameterized SQL everywhere; path traversal in
file open/organize; XSS through imported chats, file names and summaries; malicious files
(sandbox, size and type checks by content); prompt injection hidden in documents or
imports (text stays inside `<user_data>`, tools can't act on it); Tauri permissions
minimal; dependency audit (`pip-audit`, `npm audit`). Fix everything found, then update the
docs and CHANGELOG, and tag `v0.6.0` after your OK.

## 5. Tests (keep them small)
Tokens give AA contrast (script); components work with the keyboard; motion presets respect
reduced motion; organizer undo restores files exactly and refuses excluded paths; batch
jobs fall back if a batch fails; port check finds a test listener; quarantine and restore;
the copy check finds no dark patterns; Playwright smoke and axe run in CI.

## 6. Done when
Every page follows the parts of section 3 that fit it, light and dark, from 360 px up; the desktop app installs
from a `.deb`; the timeline and weekly card work with synthetic data; the organizer can
undo everything; the security review has no open high findings; all tests pass.
