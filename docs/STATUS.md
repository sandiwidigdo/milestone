# Status — Milestone (19 Dec 2026, v0.2)
- v0.1 built: accounts, sharing with roles, per-task versioned edits, scheduling engine, real-time WebSocket via
  PostgreSQL NOTIFY, presence, audit, import of the LabtechDashboard backup, plugin summary API, browser UI
  (timeline list, Gantt with frozen task columns and date header, PLAN/ACTUAL rows, task form, share, settings, history, accounts).
- Runs natively: `.venv` + Homebrew PostgreSQL 16 on the owner's Mac (installed 19 Dec 2026 with the owner's yes).
- Tests: 6 API tests incl. 20 concurrent adds on one timeline and WebSocket.
- v0.2: colours of the Gantt Studio captures (navy header, sky-blue PLAN, emerald ACTUAL, beige parents, amber milestones); changed rows travel inside the WebSocket message; load test 500 accounts (README); desktop panel `Milestone Panel.app` / `.bat` (tkinter, like LabtechDashboard Panel) plus browser panel `panel-web`; Apache-2.0, public repository, README with images.

## Open
- Owner: create the admin (`python -m milestone create-admin <name>`), open `Milestone Panel.app`, start the server, browser check, create accounts.
- Login burst: 500 logins in one second take ~8 s (scrypt); fine for normal use.
- Autostart with the dashboard (`app.launch` in LabtechDashboard) and the dashboard plugin card (separate PR there).
- Excel import (Gantt Excel / project26 readers) and Excel/CSV export, dashboard-style summary page across timelines.

- v0.3: email reminders (daily digest: late, due today, due within N days; PIC or owners), admin email settings with test and send-now buttons; SMTP password in the data folder. Owner: fill the sender and SMTP password, press Kirim email tes. Microsoft 365 needs SMTP AUTH allowed for the sender mailbox (IT).
- v0.4: Gantt Studio / Gantt Excel parity: Dashboard Ringkasan, CSV and JSON backup/restore, lead, budget, resources with hourly rate, work, custom columns, dependents, priority/resource filters, display options (themes, row height, bars, holidays, week numbers, date format, extra columns), hourly scale, print.
- v0.3.2: SMTP provider presets in Pengaturan email (fill host, port, security, sign-in method and username, with a hint per provider).
- v0.3.1: OAuth 2.0 sign-in for Microsoft 365 SMTP (XOAUTH2): device-code sign-in as the sender (refresh token renewed and rotated) or client credentials (client secret); tokens and secret in the data folder (0600). Owner: IT registers the app in Entra ID (README, Email with OAuth).
