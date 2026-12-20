# Milestone vs Microsoft Project — feature gap

Scan of 21 Dec 2026 (owner's request U386). Terms: see `docs/GLOSSARY.md`. Status: **ada** = in Milestone,
**baru** = added in this round, **belum** = not built (with a short reason or plan).

## Tasks and outline
| MS Project | Milestone | Status |
|---|---|---|
| Task, milestone, summary task, outline (WBS) | Tugas, Milestone, Tugas induk, WBS otomatis | ada |
| Indent / Outdent, Move Up / Down | Menu ⋮ per tugas | ada |
| Insert, copy (duplicate), delete task | + Tugas, Duplikasi, Hapus | ada |
| Expand / collapse outline | Perluas / Ciutkan, ▼ per induk | ada |
| Task Information dialog (double-click) | Form tugas (klik ganda bar / klik nama) | ada |
| Notes, custom fields (Text1..), priority | Catatan, kolom kustom (20), prioritas | ada |
| Inactive task | — | belum (tugas dibatalkan tanpa dihapus) |
| Recurring task | — | belum |
| Split task (interruption) | — | belum |
| Manually vs Auto Scheduled mode | Tugas tanpa link = manual, dengan link/constraint = otomatis | sebagian |

## Scheduling
| MS Project | Milestone | Status |
|---|---|---|
| Links FS / SS / FF / SF with lag | Predecessor (form dan geser bar ke bar = FS) | ada |
| Constraints ASAP, SNET, MSO | ada | ada |
| Constraints FNET, MFO, SNLT, FNLT | form tugas, ⚠ bila SNLT/FNLT tidak terpenuhi | **baru** |
| ALAP (As Late As Possible) | — | belum |
| Deadline (marker) | Deadline di form, panah hijau, ⚠ bila lewat | **baru** (U388) |
| Project calendar, working days, holidays, working hours | Pengaturan > Umum | ada |
| Resource calendars | — | belum |
| Critical path, Total Slack | Filter "Tugas kritis", kolom Total Slack / Kritis, warna bar kritis | **baru** |
| Free Slack | — | belum |
| Resource leveling, over-allocation | — | belum |
| Effort-driven / task types (fixed work, units) | — | belum |

## Tracking
| MS Project | Milestone | Status |
|---|---|---|
| Actual Start / Finish, % Complete | ada (form, geser tepi kiri bar, menu ⋮) | ada |
| Set Baseline (all / selected tasks) | Tombol Set Baseline, menu ⋮ "Set Baseline tugas ini" | **baru** |
| Baseline 1–10, Interim plans | — | belum (1 baseline) |
| Variance columns (Start Var., Finish Var., Cost Var.) | Kolom baru di tab Kolom | **baru** (varians dalam hari kalender) |
| Update Tasks 0/25/50/75/100% | Menu ⋮ | **baru** |
| Mark on Track | Menu ⋮ | **baru** |
| Status date, progress lines | Pengaturan > Umum (status date), Tampilan (progress line) | **baru** (U388) |
| Tracking Gantt view | Tampilan Actual: Tracking Gantt / Satu baris | ada |

## Views, tables, filters
| MS Project | Milestone | Status |
|---|---|---|
| Gantt Chart, timescale zoom (hours..years) | Skala per jam..tahunan, lebar kolom | ada |
| Drag bars (move, finish, % complete, link) | ada | ada |
| Tables: show/hide/reorder columns | Pengaturan > Kolom | ada |
| Filters, highlight, search | Status, kritis, prioritas, resource, cari | ada |
| Group by (resource, priority, status, critical) | Pilihan "Grup" di toolbar | **baru** (U388) |
| Sort by column (keep outline) | Klik judul kolom | **baru** (U388) |
| Timeline view (summary strip) | — | belum |
| Network Diagram, Calendar view, Resource Sheet / Usage | — | belum |
| Bar styles / Gantt chart styles | Pengaturan > Tampilan (warna, teks bar) | ada |
| Dashboards / reports | Dashboard Ringkasan | ada |

## Costs and resources
| MS Project | Milestone | Status |
|---|---|---|
| Fixed cost, resource standard rate, work, cost | Biaya tetap, tarif per jam, Work, Est. biaya | ada |
| Baseline cost, actual cost, budget | ada | ada |
| Resource assignments with units % | PIC teks bebas | belum |

## File and collaboration
| MS Project | Milestone | Status |
|---|---|---|
| Save / open, export Excel (CSV), print / PDF | Backup JSON, CSV, Cetak / PDF | ada |
| Import / export MS Project XML (MSPDI) | Ekspor / Impor > MS Project (XML) | **baru** (U387); file .mpp langsung belum: simpan sebagai XML di MS Project |
| Undo / Redo (Ctrl+Z / Ctrl+Y) | Tombol dan shortcut; hanya perubahan sendiri, hapus tidak bisa di-undo | **baru** (U388) |
| Keyboard shortcuts (Alt+Shift+→ indent, Insert, Del) | Lihat GLOSSARY.md | **baru** (U388) |
| Multi-user editing, history | Real-time, Riwayat | ada (lebih dari MS Project desktop) |

## Next candidates (owner decides)
1. ~~MS Project XML import/export~~ (selesai U387).
2. Undo / Redo dan shortcut keyboard.
3. Sort dan Group by kolom.
4. Deadline marker + peringatan konflik SNLT/FNLT.
5. Status date dan progress line.

## Import check with a real MS Project file (U391)

Tested with Microsoft's "Product Development" template (MS Project 16.0, saved as XML): 24 of 24 tasks have the same
Start and Finish, WBS, names, milestones and % complete. Notes:
- **Manually Scheduled** tasks (Manual = 1) keep their dates in MS Project and ignore links; Milestone has no manual
  mode, so they come in with a **Must Start On** constraint at their start date. Remove it to let links move the task.
- **% complete of summary tasks** can differ by a few points: MS Project weights by duration in hours, Milestone by
  working days.
- A **.mpp** file cannot be read directly; save it as XML in MS Project (File > Save As > XML Format).

## Microsoft Planner (U395)

Planner has **no file import** (only Plan options > Export as Excel), and no XML. Milestone reads that Excel export
(Ekspor / Impor > Impor dari Planner, or the list-page import) and writes the same layout (Ekspor format Planner).
Mapping: bucket = top-level summary task, task = level 1, checklist item = level-2 sub-task, Urgent/Important/Medium/Low =
CRITICAL/HIGH/NORMAL/LOW, Labels kept as the last note line. Round trip on a real plan export (155 tasks, 10 buckets):
bucket, status, priority, assigned, checklist, labels and notes all equal. Known differences: a task with only a start
or only a due date gets the other date filled (Milestone needs both for the bar); the Excel export does not say which
checklist items are done when only some are (a note says "Checklist selesai x/y"). To move tasks back into Planner,
Planner itself would need Microsoft Graph sync (not built).

## Planner sync through Microsoft Graph (U397)

Ekspor / Impor > Sinkron Microsoft Planner: import a plan as a new timeline, pull Planner changes into a timeline, push a
timeline into a plan. Buttons only, no automatic sync. The link is kept per task (`ext_id`) and per timeline
(`planner_plan`). Pull never deletes in Milestone (tasks gone from Planner are counted); push never deletes Planner tasks
but does remove checklist items that are no longer sub-tasks. Summary-task % in Milestone is the roll-up of its sub-tasks,
so a Planner task with a checklist gets its % from the checklist.

Setup (admin, once): a Microsoft Entra app registration with delegated Microsoft Graph permissions Tasks.ReadWrite and
User.ReadBasic.All and "Allow public client flows" on; enter its tenant ID and client ID, then "Hubungkan akun Microsoft"
and sign in with the code. Tested with a fake Graph only until the app registration exists.

Why a Planner "Duplicate plan" differs from the original (checked on a real plan, 187 vs 155 tasks): a recurring task
series is copied once (the 32 missing rows were extra occurrences of 4 recurring series), and the copy has no
assignments and every task Not started.
