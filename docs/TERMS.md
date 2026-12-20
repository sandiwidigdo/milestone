# Terms: Indonesian and English UI (benchmark Microsoft Project and Microsoft Planner)

Rule (owner, 21 Dec 2026): every UI term in either language follows Microsoft Project or Microsoft Planner. The
language switch is in Pengaturan > Umum > Bahasa / Language and is saved per browser. It changes only Milestone's own
text; data (task, bucket, people, timeline and file names, notes, values) is never translated. English lives in
`static/i18n.js`; a new UI label must get its English there in the same change.

Indonesian keeps the words the team already uses (Tugas, Tugas induk, PIC, HK). Where Microsoft's own Indonesian
version uses another word, it is listed for reference; it has not been checked against a live Indonesian install.

| Milestone (Indonesian) | English (Milestone) | Microsoft source | Microsoft Indonesian (reference) |
|---|---|---|---|
| Tugas | Task | Project, Planner | Tugas |
| Tugas induk | Summary task | Project | Tugas ringkasan |
| Tugas induk (bucket) on the Board | Bucket | Planner | Wadah (Planner) |
| Sub-tugas | Subtask | Project | Subtugas |
| Checklist | Checklist | Planner | Daftar periksa |
| Milestone (◆) | Milestone | Project | Tonggak |
| Start / End | Start / Finish | Project | Mulai / Selesai |
| HK (hari kerja) | Duration | Project | Durasi |
| % | % Complete | Project | % Selesai |
| PIC / resource | Resource Names; Assigned to (Planner) | Project, Planner | Nama Sumber Daya; Ditugaskan ke |
| Prioritas | Priority | Project, Planner | Prioritas |
| Status: Belum mulai / Berjalan / Terlambat / Selesai | Not started / In progress / Late / Completed | Planner | Belum dimulai / Sedang berlangsung / Terlambat / Selesai |
| Predecessor / Penerus | Predecessors / Successors | Project | Pendahulu / Penerus |
| Jeda | Lag | Project | Jeda |
| Constraint, Tanggal constraint | Constraint Type, Constraint Date | Project | Tipe Batasan, Tanggal Batasan |
| Deadline | Deadline | Project | Tenggat |
| Baseline start / end, Biaya baseline | Baseline Start / Finish, Baseline Cost | Project | Garis Dasar |
| Actual Start / Actual Finish, Aktual biaya | Actual Start / Actual Finish, Actual Cost | Project | Mulai Aktual / Selesai Aktual |
| Work (jam) | Work | Project | Kerja |
| Total Slack, Kritis | Total Slack, Critical | Project | Slack Total, Penting |
| Peringatan (⚠) | Indicators | Project | Indikator |
| Status date | Status date | Project | Tanggal status |
| Progress line | Progress Lines | Project | Garis Kemajuan |
| Set Baseline, Mark on Track | Set Baseline, Mark on Track | Project | Atur Garis Dasar, Tandai Sesuai Jadwal |
| Skala waktu | Timescale | Project | Skala waktu |
| Grid / Gantt, Board, Kalender, Grafik | Grid / Gantt, Board, Calendar, Charts | Planner | Kisi, Papan, Kalender, Bagan |
| Tambah tugas, Tambah bucket baru | Add task, Add a new bucket | Planner | Tambahkan tugas, Tambahkan wadah baru |
| Tugas selesai (folded list) | Completed tasks | Planner | Tugas yang selesai |
| Grup / Urutkan | Group by / Sort | Project, Planner | Kelompokkan menurut / Urutkan |
| Lead proyek | Project manager | Project | Manajer proyek |
| Tarik perubahan dari Planner / Kirim ke Planner | Get changes from Planner / Send to Planner | — (Milestone) | — |

## Task Information dialog (U400)

Double-click a row opens Task Information. It has the same tabs and fields as MS Project: General, Predecessors,
Resources, Advanced, Notes and Custom Fields. Name and Duration are shown on every tab. A field Milestone does not
schedule with is saved on the task (in `custom`, key starting with `_`); the column "Effect" below says which ones do
something. Sources are Microsoft Support pages, checked on 21 Dec 2026.

| Field | MS Project meaning (source) | Effect in Milestone |
|---|---|---|
| Duration, % Complete, Start, Finish | task duration, 0–100 %, dates | scheduled as before |
| Estimated | duration shown as an estimate (no official page found) | saved only |
| Priority | MS Project: 0–1000, default 500, used only by resource leveling ([Priority fields](https://support.microsoft.com/en-us/project/priority-fields)) | Milestone keeps the Planner scale (Low/Medium/Important/Urgent = LOW/NORMAL/HIGH/CRITICAL); the MS Project XML export maps it to a number |
| Schedule Mode | Manually Scheduled / Auto Scheduled ([How Project schedules tasks](https://support.microsoft.com/en-us/project/how-project-schedules-tasks-behind-the-scenes)) | Manual pins the start with Must Start On (same as the XML import), and the constraint fields are greyed out as in MS Project |
| Inactive | stays in the plan but no longer affects schedule, resources or other tasks ([Inactivate a task](https://support.microsoft.com/en-US/project/inactivate-a-task)) | shown grey and struck through; links from it are ignored, the summary task spans and rolls up only active subtasks, not in slack / critical path or the timeline KPI cards and costs (U402). Also left out of the timeline list and the Summary dashboard (U403) |
| Display on Timeline | adds the task to the Timeline view | saved only (Milestone has no Timeline view) |
| Hide Bar | hides the Gantt bar ([Hide Bar](https://support.microsoft.com/en-us/office/hide-bar-task-field-e8a6dbf1-6254-4eb6-9edb-cba2b487e35d)) | the Gantt bar is hidden |
| Rollup | shows the task on its summary bar (no official page found) | saved only |
| Predecessors: Type, Lag | FS, SS, FF, SF; lag in time units, negative = lead, a percentage is also allowed ([Lead and lag](https://support.microsoft.com/en-us/project/add-lead-or-lag-time-to-a-task)) | scheduled; lag in working days, negative works, percentage not supported |
| Resource Name, Units, Cost | assigned resource, assignment units (%), cost | name scheduled into cost as before; Units saved only; Cost = the estimated cost |
| Assignment Owner | person who reports status in Project Web App; enterprise resources only ([Assignment Owner](https://support.microsoft.com/en-us/office/assignment-owner-assignment-field-3b8d9117-91e5-4f83-9043-7270b3672184)) | saved only |
| Deadline | target date that does not constrain the schedule ([Set a deadline](https://support.microsoft.com/en-gb/project/set-a-deadline-for-a-task)) | ⚠ indicator when missed |
| Constraint type, date | 8 types ([Constraint Type](https://support.microsoft.com/en-us/office/constraint-type-task-field-0cb70e9a-ea3f-475e-b7ed-e75c5ab033f4)) | all 8 scheduled. As Late As Possible (U402): the task takes its late dates (early start + total slack), so it does not delay the project finish; without predecessors its early start is the project start. Round trip in MS Project XML (ConstraintType 1) |
| Task type, Effort driven | Fixed Units / Fixed Duration / Fixed Work ([Type fields](https://support.microsoft.com/en-us/office/type-fields-b5412731-fc01-4e12-b099-999421123a64/)) | saved only |
| Calendar | task calendar | saved only (the project calendar is used) |
| WBS code | outline code | read only, from the outline |
| Earned value method | % Complete or Physical % Complete ([Earned value method](https://support.microsoft.com/en-us/project/earned-value-method-task-field)) | saved only |
| Mark task as milestone | Yes/No | as before (◆) |
| Notes | task note ([Notes fields](https://support.microsoft.com/en-us/project/notes-fields)) | plain text |
| Custom Fields | custom task fields | the timeline's custom columns (Settings > Columns) |

In-cell editing (as in the MS Project Gantt Chart table): click a cell, type, then Enter (saves, moves down), Tab /
Shift+Tab (saves, moves right / left) or Esc (cancels). Click the task name to rename it. Predecessors are typed as in MS
Project: `3`, `3SS`, `3FS+2`, `3FF-1`, separated by spaces. Computed columns (Status, Slack, Critical, variances,
Successors, Est. cost) and summary-task dates, duration and % stay read only.

## Navigation pane (U404, Microsoft Planner)

| Milestone (Indonesian) | English | What it shows |
|---|---|---|
| Buat timeline | Create a plan | new timeline |
| Hari saya | My day | my tasks that are in progress, due today or late |
| Tugas saya | My tasks > Assigned to me | every active task whose PIC names me (username, name, email or the part before @), across the timelines I can open; completed ones struck through at the bottom, with the Source timeline; a click opens the task. PIC suggests timeline members and resources (U405) |
| Timeline saya | My plans | table: Name, Progress, Accessed by you, Privacy, Shared with; filters Recent, Shared, Personal, Pinned, Recommended |
| Disematkan | Pinned | pinned timelines (📌 in the table or next to the view tabs) |

Milestone rules where Planner's own are not published: Privacy is "Only you" for a timeline with one member,
otherwise "Shared" with the member names. Recommended = timelines with my unfinished tasks that I have not pinned. Pins
and "Accessed by you" are saved in this browser. The pane collapses with its top button, and the state is remembered;
below 800 px wide it is hidden. The role chip ("Owner") is gone from the timeline bar; the view tabs sit there now (the
role still decides what can be edited).

## Labels and Repeat (U407, Microsoft Planner)

| Milestone (Indonesian) | English | Behaviour |
|---|---|---|
| Label | Labels | free text, comma separated, saved in `custom._labels`; coloured chips on the Board card (colour comes from the name); Board "per: label" groups by the first label |
| Ulangi: Tidak berulang, Harian, Hari kerja, Mingguan, Bulanan, Tahunan | Repeat: Does not repeat, Daily, Weekdays, Weekly, Monthly, Yearly | saved in `custom._repeat`. Completing the task (100 % or Completed) creates the next occurrence right below it: same name, labels and fields, due date moved by the rule (end of month clamps), same length, 0 %. The series moves to the new task. Planner's "Custom" repeat is not built |
