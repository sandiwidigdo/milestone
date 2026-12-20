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
