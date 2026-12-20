# Milestone glossary — benchmark terms

Owner's rule (21 Dec 2026): Milestone uses the terms of top-tier scheduling software, mainly **Microsoft Project**
(with Primavera P6 / Smartsheet where Project has no term). New UI names are checked against this list first;
add a row here when a new term is introduced. Indonesian UI text may add a short explanation after the English term.

| Milestone (UI) | MS Project term | Meaning |
|---|---|---|
| Tracking Gantt — baris Plan dan Actual terpisah | Tracking Gantt (view) | Each task shows its planned bar and its actual bar on separate lines (Plan above, Actual below). Default mode. |
| Satu baris — kolom Actual Start / Actual Finish | Gantt Chart view + Tracking table | One line per task; actual dates are table columns, the actual bar is a thin bar under the plan bar. |
| Start / End (kolom) | Start / Finish | Planned (scheduled) dates. |
| Actual Start / Actual Finish | Actual Start / Actual Finish | Dates the work really started / finished. |
| Baseline start / Baseline end | Baseline Start / Baseline Finish | Saved original plan for comparison. |
| HK | Duration (working days) | Working days between start and finish on the project calendar. |
| % | % Complete | Progress of the task. |
| Work (jam) | Work | Effort in hours. |
| Predecessor / Penerus | Predecessors / Successors | Task links (FS, SS, FF, SF with lag). |
| Outdent — naikkan level (jadi induk) | Outdent Task | Moves a task one level up in the outline. |
| Indent — turunkan level (jadi sub-tugas) | Indent Task | Makes the task a subtask of the row above (that row becomes a summary task). |
| Pindah ke atas / ke bawah | Move Task Up / Down | Reorders a task with its subtasks. |
| Tugas induk | Summary task | Task with subtasks; dates, % and cost roll up. |
| Milestone | Milestone | Zero-duration marker. |
| Est. biaya / Biaya baseline / Aktual biaya | Cost / Baseline Cost / Actual Cost | Estimated, baseline and actual cost. |
| Resource, tarif per jam | Resource, Standard Rate | Person or team and its hourly rate. |
| Kalender, hari kerja, tanggal libur | Project Calendar, working time, exceptions | Working days and holidays used for durations. |

## Dragging bars (same as Microsoft Project)

| Where you drag | Cursor | Result |
|---|---|---|
| Middle of a task bar or a milestone | move | Moves the task: new Start, same Duration (snaps to working days). A task with predecessors gets a **Start No Earlier Than** (SNET) constraint on the new date, as MS Project does. |
| Right edge of a task bar | resize (↔) | Changes Finish, so Duration changes. |
| Left edge of a task bar | pointer | Drag to the right to set **% Complete** (steps of 5%). |
| Middle of a bar, then up or down onto another bar | link (dashed line) | Creates a **Finish-to-Start** link: the dragged task becomes the predecessor of the task you drop on (MS Project: link tasks by dragging). Other types (SS, FF, SF) and lag: edit Predecessor in the task form. |
| Double-click a bar | — | Opens the task form (MS Project: Task Information). |

Summary (parent) bars are not dragged: their dates roll up from subtasks. 
