# Milestone

<img src="docs/img/icon.png" width="96" alt="Milestone icon">

**Shared project timelines (Gantt) that many people edit together, live.**
Self-hosted, Python + PostgreSQL, Apache-2.0.

![Gantt view](docs/img/gantt.jpg)

## Features
- **Timelines shared between accounts** with roles per timeline: owner (members, settings), editor (tasks), viewer (read).
- **Edit together, live:** every change appears on everyone's screen within a second (WebSocket). You see who has the
  timeline open and who is editing a task. If two people change the same task, the second one is told and sees the
  latest version instead of silently overwriting it.
- **Scheduling engine:** dependencies FS / SS / FF / SF with lag, constraints (start no earlier than, must start on),
  working days and holidays per timeline, durations in working days; parent tasks span their subtasks and roll up % done.
- **Gantt grid like a spreadsheet with frozen panes:** task columns on the left and the date header stay put while you
  scroll; PLAN and ACTUAL rows per task; day / week / month / quarter / year scales; bar labels inside, outside or off;
  today line; late bars outlined; dependency arrows; fold phases; search and status filter.
- **Task form** with predecessor picker, costs (baseline, estimate, actual) and notes; done tick per row; move and
  indent buttons. KPIs: total, done, progress, time left, estimated and actual cost.
- **Email reminders** (like Microsoft Planner): one email a day per person with their tasks that are late, due today or
  due within N days; recipients come from the PIC field (username, name or email), otherwise the timeline owners.
  SMTP settings (Microsoft 365 / Outlook `smtp.office365.com:587` STARTTLS, or any SMTP server) and a test button in
  **Pengaturan email** (admins); everyone sets their own address under **Email saya**.
- **History:** every change is logged (who, what, when); deleted tasks and archived timelines stay in the database.
- **One-click desktop panel** (`Milestone Panel.app` / `.bat`): start / stop / restart the server, open Milestone, manage
  accounts, change the admin password, port, trust the certificate, view the log, Indonesian / English. A browser version
  (`python -m milestone panel-web`, 127.0.0.1 only) is kept as a backup.
- **Import** of a LabtechDashboard Project Monitoring backup, and a read-only summary API for dashboards.

| Timelines | Task form |
|---|---|
| ![Timelines](docs/img/timelines.jpg) | ![Task form](docs/img/task-form.jpg) |
| **Sharing** | **Browser panel (backup)** |
| ![Sharing](docs/img/share.jpg) | ![Control panel](docs/img/panel.jpg) |
| **Sign-in** | |
| ![Sign-in](docs/img/login.jpg) | |

## Install (macOS, native — no Docker)
```bash
brew install postgresql@16 && brew services start postgresql@16
/opt/homebrew/opt/postgresql@16/bin/createdb milestone
git clone https://github.com/sandiwidigdo/milestone && cd milestone
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m milestone create-admin admin     # asks for the password
```
Then double-click **`Milestone Panel.app`** (macOS) or **`Milestone Panel.bat`** (Windows), or run
`.venv/bin/python -m milestone desktop`. The panel window opens: press **Start server**. Users open `https://<this-computer>:8444`; the certificate is self-signed,
so browsers warn once. On Linux the same commands work with the distribution's PostgreSQL package.

| Setting (environment) | Default | Meaning |
|---|---|---|
| `MILESTONE_DB` | `postgresql:///milestone` | PostgreSQL connection |
| `MILESTONE_PORT` / `MILESTONE_HOST` | `8444` / `0.0.0.0` | where the server listens |
| `MILESTONE_DATA` | `~/Developer/Milestone-Data` | secret key, TLS certificate, logs (never in git) |
| `MILESTONE_WORKERS` | `1` | server processes; use 4 for hundreds of editors |
| `MILESTONE_POOL_MAX` | `20` | database connections per process |

## How editing together works
1. A browser sends one small change for one task, with the task's version number.
2. The server takes a short lock for that timeline in PostgreSQL (`pg_advisory_xact_lock`), checks the version
   (HTTP 409 with the current task when someone else was first), reschedules and writes only the rows that changed.
3. PostgreSQL `NOTIFY` tells every server process; each pushes the changed rows to the browsers of that timeline over
   WebSockets. Larger changes are announced by revision and fetched with `GET /api/timelines/<id>/changes?since=<rev>`.

## Load test
`tools/loadtest.py` creates test accounts and timelines on a **test database** and lets every account edit while
following the changes live. Result on an Apple-silicon Mac, 4 server processes, PostgreSQL 16 on the same machine,
500 accounts (50 per timeline, each changing a task every ~5 s, all with an open WebSocket), 60 s:

| | Result |
|---|---|
| WebSockets open | 500 / 500 |
| Edits | 4 293 (69 per second), 42 conflicts (two people on the same task), 1 network error |
| Edit response time | median 15 ms · p95 107 ms · p99 739 ms |
| Live updates delivered | 194 601 |
| Login when all 500 sign in in the same second | median 8 s (password hashing is deliberately slow); normal logins are spread out |

```bash
.venv/bin/python tools/loadtest.py --url http://127.0.0.1:8549 --password <admin password> --users 500 --seconds 60
```

## Development
```bash
/opt/homebrew/opt/postgresql@16/bin/createdb milestone_test
.venv/bin/python -m pytest -q          # rebuilds milestone_test
```
Code: `milestone/main.py` (API, realtime), `milestone/plan.py` (task logic), `milestone/schedule.py` (scheduling),
`milestone/desktop.py` (desktop panel), `milestone/panel.py` (browser panel), `static/` (browser app, no build step). Contributions welcome via pull request.

## License
Apache License 2.0 — see [LICENSE](LICENSE) and [NOTICE](NOTICE). Copyright 2026 Sandi Widigdo.
