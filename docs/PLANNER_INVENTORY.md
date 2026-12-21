# Microsoft Planner feature inventory vs Milestone (U406)

Observed on 21 Dec 2026 in the Planner web app (planner.cloud.microsoft) with the user's own sign-in. Method: the REA
skill (`reverse-engineer-anything`) evidence rules. Each item was observed in the live UI by opening the page, menu or
dropdown. Menus were opened on the duplicate plan only and closed without choosing anything; nothing was changed.
The REA MCP tools were not connected (that needs `npx rea-agents setup`), so there is no Evidence ID. The UI was read
through the accessibility tree and screenshots. Items behind a click that was not taken (for example Share > Share,
Publish as a template, Create a portfolio, Settings > Notifications) are listed as **seen, not opened**.

Status: ✅ in Milestone · 🟡 partly · ❌ missing · ➖ not applicable (needs Microsoft 365).

## Shell and navigation

| Planner | Milestone |
|---|---|
| Left navigation pane, collapsible | ✅ (U404) |
| Create a plan · Create other items > Create a portfolio (seen, not opened) | ✅ Buat timeline · ❌ portfolio (group of timelines) |
| My day, My tasks, My plans, Pinned list | ✅ (U404, U405) |
| Top bar: App launcher, Feedback, Settings, Help, Account | 🟡 settings, account; no help or feedback |
| Settings panel: License, Notifications, Themes (11 backgrounds + View all), Language and time zone, Password, Contact preferences | 🟡 language (U399), password, themes for the Gantt only; ❌ notification settings per user, time zone |
| More (…): About Planner, Explore features, Feedback, Copy session ID, Refresh app | ❌ (about / help page) |

## My day

| Planner | Milestone |
|---|---|
| Greeting with date ("Good evening, wrap up and plan for tomorrow", n tasks planned for today) | ❌ |
| Grid and Board views | 🟡 list only |
| Tasks due today that are assigned to me appear; Add to My day from a task's menu; Add new task (personal) | 🟡 due / late / running are shown; ❌ Add to My day, personal tasks |
| Filter by keyword | ❌ |

## My tasks

| Planner | Milestone |
|---|---|
| Grid and Board views | 🟡 list only |
| Categories: Assigned to me, All, Private tasks, Flagged emails | 🟡 Assigned to me; ❌ private tasks; ➖ flagged emails (Outlook) |
| Columns: complete checkbox, Task name, Source (plan) and more | ✅ (U405) |
| Completed tasks struck through in the list | ✅ (U405) |
| Filter by keyword, Available filters, Add new task | ❌ |

## My plans

| Planner | Milestone |
|---|---|
| Recent, Shared, Personal, Pinned, Recommended, search | ✅ (U404) |
| Columns Name, Accessed by you, Privacy, Shared with | ✅ (U404) |

## A plan

| Planner | Milestone |
|---|---|
| Breadcrumb My plans > plan, Pin | ✅ pin; 🟡 breadcrumb |
| Plan options: Plan details, Duplicate plan, Export as Excel, Delete this plan | ✅ duplicate, Excel export, archive; 🟡 details = settings |
| Plan details: rename, Suggested backgrounds, Delete this plan | ✅ rename; ❌ background image |
| Privacy badge (Private to you) | ✅ in My plans |
| Share: Share, Copy link to plan, Publish as a template (seen, not opened) | ✅ share with members; ❌ copy link button, ❌ templates |
| Views Grid, Board, Calendar, Charts | ✅ |
| Filter by keyword | ✅ search |
| Filters: Assignment, Labels, Priority, Bucket, Goals, Status, Start date, Due date, Finish date, Clear all | 🟡 status, priority, PIC, labels, bucket, due date (U409); ❌ goals, start/finish ranges, clear all |
| Group by: Assigned to, Bucket, Labels, Start date, Due date, Finish date, Priority, Status, Goal | 🟡 bucket, status, priority, PIC, labels (U407); ❌ dates, goal |

### Grid

| Planner | Milestone |
|---|---|
| Columns: Task name, Assigned to, Start, Finish, Due, Bucket, Status, Priority, Labels, Goals, Quick look | ✅ most; ❌ Labels, Goals, Quick look (preview); "Due" = Milestone Finish / Deadline |
| Add new task row at the bottom | 🟡 + Tugas button |
| Edit in the cell | ✅ (U400) |

### Board

| Planner | Milestone |
|---|---|
| Columns per group with count, Add task per bucket, Add a new bucket | ✅ (U399) |
| Card: complete circle, title, checklist items, n/m checklist, priority icon, due date (red when late), assignee, More options | ✅ |
| Card notes preview ("Show in board view" in task notes) | ❌ |
| Card menu: Add to My day, Label, Copy Options (copy task), Copy link to task, Move task (to another plan), Delete | 🟡 duplicate, delete; ❌ label, copy link, move to another timeline, add to My day |
| Each bucket column scrolls on its own (missed in the U406 scan, reported by the owner) | ❌ |
| Drag cards between columns | ✅ status / priority; 🟡 bucket |

### Calendar

| Planner | Milestone |
|---|---|
| Today, previous / next, month title, Week / Month toggle | 🟡 month only |
| Multi-day bars, "+n more" per day | ✅ |
| Unscheduled tasks side panel with Add task | ❌ |

### Charts

| Planner | Milestone |
|---|---|
| Status donut (tasks left), Priority bars, Bucket bars (paged), Members bars, each split by Not started / In progress / Late / Completed | ✅ (U394) |

### Task details (dialog)

| Planner | Milestone |
|---|---|
| Plan name, complete circle, title, "Created … by …" | 🟡 no created-by line (history has it) |
| Add label, Assign to (people picker) | ✅ labels (U407); 🟡 PIC text with member suggestions (U405) |
| Tabs: Task details, Attachments | 🟡 attachments as links (U409); ❌ file upload |
| Status, Priority, Start date, Due date, Bucket | ✅ |
| Repeat: Does not repeat, Daily, Weekdays, Weekly, Monthly, Yearly, Custom | ✅ all but Custom (U407) |
| Checklist (add steps, mark done) | ✅ as subtasks |
| Notes with rich text (bold, italic, underline, strike, lists, highlight, colour, size, quote, link, code) and "Show in board view" | 🟡 plain text |
| Task chat with @mentions and reactions | 🟡 chat with @mention highlight (U409); ❌ reactions, mention notifications |
| Header: More (Add to My day, Copy Options, Copy link to task, Move task, Delete), open full screen, chat toggle, close | 🟡 duplicate, delete |

## Biggest gaps (proposal, not built)

1. Labels (with colours) on tasks: filter, group, card and grid column.
2. Recurring tasks (Repeat) — Planner's own export showed 4 recurring series in the original plan (U397).
3. Task comments (chat) with @mentions, plus attachments (links first; files would need storage).
4. Filters and Group by for dates, bucket and labels; Calendar week view and the unscheduled panel.
5. Copy link to task / plan, move a task to another timeline, Add to My day, personal (private) tasks.
6. Goals, portfolio, templates, backgrounds, notification settings: lower priority.

## Scan limits (U409)

The U406 scan read menus, dialogs and the accessibility tree. It did not test behaviour such as scrolling, drag and drop or keyboard use, so the owner found a gap it missed: each bucket column scrolls on its own. A rescan with the REA tools comes next, before more gaps are built.

## REA rescan (U411, 21 Dec 2026)

Tools: REA `list_browser_targets` and `capture_browser_scenario` connected to the owner's Chrome (CDP on 127.0.0.1:9222),
duplicate plan only; no text was typed and nothing was saved. Evidence IDs (REA session, not exported):
board/grid/calendar/charts `ev_1356c454…`, calendar options `ev_2915e85d…`, bucket title click `ev_e1d5059e…`,
bucket menu `ev_f88be19e…`. Clicks on Grid column headers timed out (`ev_61b4b3ac…`): header sorting stays **unknown**.

| Planner (observed unless marked) | Milestone before U411 |
|---|---|
| Board: each bucket is its own list; columns to the right render their cards only when reached (inferred: each column scrolls and loads on its own) | ❌ |
| Board keyboard: Enter moves into a column; Up/Down between tasks, Left/Right through the card's fields, Enter/Space opens the task, Ctrl+Up/Down moves the task; Ctrl+Alt+Comma/Period moves the column | ❌ |
| Clicking the bucket title edits it in place ("Column title") | ❌ |
| Bucket menu: Rename, Delete, Move left / Move right | ❌ |
| Card title is an in-place text box | ❌ |
| Complete circle and checklist items can be ticked on the card | ❌ |
| Card shows the notes preview | ❌ |
| Recurring indicator on the due date ("Recurring task: due …") | ✅ 🔁 (U408) |
| Calendar: view options dialog with "Show future recurring tasks"; Today, previous/next month, month picker; Week/Month; Unscheduled tasks column "No date" with Add task; "+n more" | 🟡 month, +n more |
| Grid: column headers are buttons (sort, inferred) | unknown |
| Charts: Bucket chart pages ("Show next page") | ✅ |

## Gap status after U411 (21 Dec 2026)

Closed, each in its own PR (tests + check in the demo browser):

| Gap | Where it lives |
|---|---|
| Board: column scrolls on its own, in-place rename of card and bucket, bucket menu (Rename, Delete, Move left/right), tick complete and checklist on the card, notes preview, keyboard (arrows, Enter/Space, Ctrl+Up/Down) | `board()`, `card()`, `boardRename`, `bucketMenu` in `static/app.js` |
| Calendar: Month / Week, "No date" panel with Add task, "Show future recurring tasks" | `calendar()`, `occurrences()` in `static/app.js` |
| Repeat > Custom (every N days/weeks/months/years), with no date drift | `plan.parse_repeat`, `plan.step_date`, `plan.occurrences` |
| My day: Add / Remove to My day (that day only), greeting, keyword filter; also in My tasks | table `myday`, `/api/myday/{task}`, `openMy()` |
| Move a task (with subtasks) to another plan | `POST /tasks/{id}/moveto` |
| Group by due date, Clear all filters | `BGROUP.due`, `#fclear` |
| Planner import keeps labels as Labels; parent % without dated checklist items | `planner.from_xlsx`, `plan.derive` |
| Grid header sort | already there (`.sorth`) |

MS Project gaps closed together with these (same code paths, no second engine):

| Gap | Where it lives |
|---|---|
| Recurring Task (summary + N occurrences, SNET) | `POST /tasks/{id}/recur`, the same `plan.occurrences` as Planner Repeat |
| Resource calendars (working weekdays, days off) and task calendar "24 Hours" | `schedule.merge_cal`, `plan.task_sched_extra` |
| Level Resource / Clear Leveling, overallocation warning | `plan.level`, `plan.clear_leveling`, `plan.overallocated`, `/level`, `/overallocated` |
| Split Task | `plan.split_parts`, `plan.split_gaps`, `POST /tasks/{id}/split` |
| Network Diagram | `network()` view mode |

Closed after U415 (same shared code):

| Gap | Where it lives |
|---|---|
| Private tasks (My tasks > Private tasks) | `POST /api/private`, a hidden per-user timeline (`opts.private`), `/api/mytasks` flag `private` |
| Board view in My day / My tasks, category Assigned / Private / All | `openMy()`, `#my-cat`, `#my-board` |
| Reactions on chat messages | table `reactions`, `POST /comments/{cid}/react` |
| @mention by mail | `main.mentioned`, `main.mention_mail` (uses the e-mail settings; best effort, background) |
| Rich-text notes (bold, italic, underline, bullets, numbers, links) | `richText()`, toolbar `#t-notes-bar`; stored as plain text |
| "Created by … on …" | columns `tasks.created_by`, `created_at`; Planner import keeps `_cby` / `_cdate` |
| MS Project Night Shift calendar | `schedule.NIGHT_DAYS` (Tue–Sat at day granularity), `merge_cal(night=True)` |
| Leveling with assignment units and Max. Units | `plan.res_units`, resource field `max`, `plan.overallocated` |
| Plan templates (publish, create from template with a new start date) | `timelines.template`, `GET /api/templates`, `POST /api/templates/{id}/use`, dialog `#d-new` |
| Plan backgrounds | `timelines.theme` (colour themes), `#g-theme`, `#v-tl[data-theme]` |
| Settings > Notifications (assigned to me, @mention, daily digest) | `users.prefs`, `/api/me/prefs`, `main.assign_mail`, `mailer.collect` |
| Help / About | dialog `#d-help` (account menu) |
| Goals (status, target date, linked tasks, progress) | table `goals`, `/api/timelines/{tid}/goals`, view mode `goals` |
| Portfolios (group of timelines with roll-up) | table `portfolios`, `/api/portfolios`, page `#/p/{id}`, sidebar "Portofolio" |
| File upload on tasks (10 MB each, downloads only) | table `files`, files under `<data>/files/`, `/tasks/{id}/files` |

Every Planner and MS Project gap in this inventory is now built. Left out on purpose: Outlook "Flagged emails" and the
Premium-only Loop / Copilot features, which depend on Microsoft 365 services.

## Planner plans compared with their Milestone import (U411)

The 12 basic plans in "My plans" were exported with Planner's own "Export as Excel" (read only) and imported with the
Milestone Planner importer into private timelines of the admin. Three Premium plans have no Excel export and were skipped;
one plan had no tasks. For the 11 others, task count, bucket count and label count match the Excel file exactly.
"Completed" counts match for plans with buckets; in plans with tasks outside a bucket, checklist items land on the same
outline level and are counted with the tasks. The Excel export has no recurrence, no goals and no finish date filled,
so those could not be compared. The first import showed two importer gaps (labels went into notes; parent % lost
without dated checklist items); both were fixed and the plans re-imported (the first imports are archived, not deleted).
