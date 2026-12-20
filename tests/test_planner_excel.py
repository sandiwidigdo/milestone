"""Microsoft Planner Excel export: import -> export keeps buckets, tasks, checklist, labels; bad files refused."""
import pytest

from milestone import planner

P = {"name": "Plan Uji", "tasks": [
    {"name": "Bucket A", "level": 0},
    {"name": "Tugas 1", "level": 1, "start": "2026-03-02", "finish": "2026-03-06", "pct": 50, "priority": "CRITICAL", "resource": "Ana, Budi",
     "notes": "catatan\nLabels: Merah;Biru"},
    {"name": "Cek 1", "level": 2, "start": "2026-03-02", "finish": "2026-03-06", "pct": 100},
    {"name": "Cek 2", "level": 2, "start": "2026-03-02", "finish": "2026-03-06", "pct": 100},
    {"name": "Tugas 2", "level": 1, "start": "2026-03-09", "finish": "2026-03-09", "pct": 100, "priority": "LOW", "afinish": "2026-03-09"},
    {"name": "Bucket B", "level": 0},
    {"name": "Tugas 3", "level": 1, "start": None, "finish": None, "pct": 0},
]}


def test_round_trip():
    back = planner.from_xlsx(planner.to_xlsx(P, "2026-03-10"))
    assert back["name"] == "Plan Uji" and {r["name"] for r in back["resources"]} == {"Ana", "Budi"}
    got = [(t["name"], t["level"], t.get("pct"), t.get("priority"), t.get("start"), t.get("finish")) for t in back["tasks"]]
    assert got == [("Bucket A", 0, None, None, None, None), ("Tugas 1", 1, 50, "CRITICAL", "2026-03-02", "2026-03-06"),
                   ("Cek 1", 2, 100, None, "2026-03-02", "2026-03-06"), ("Cek 2", 2, 100, None, "2026-03-02", "2026-03-06"),
                   ("Tugas 2", 1, 100, "LOW", "2026-03-09", "2026-03-09"), ("Bucket B", 0, None, None, None, None),
                   ("Tugas 3", 1, 0, "NORMAL", None, None)]
    t1 = back["tasks"][1]
    assert t1["resource"] == "Ana, Budi" and t1["notes"] == "catatan\nLabels: Merah;Biru"
    rows, buckets = planner.to_rows(back, "2026-03-10")
    r = dict(zip(rows[0], rows[1]))
    assert buckets == ["Bucket A", "Bucket B"] and (r["Status"], r["Priority"], r["Assigned To"], r["Completed Checklist Items"], r["Checklist Items"], r["Labels"], r["Notes"]) == \
        ("In progress", "Urgent", "Ana;Budi", "2/2", "Cek 1;Cek 2", "Merah;Biru", "catatan")


def test_rejects_other_files():
    for bad in (b"not a zip", planner.to_xlsx({"name": "x", "tasks": []}, "2026-01-01")):
        with pytest.raises(ValueError):
            planner.from_xlsx(bad)
