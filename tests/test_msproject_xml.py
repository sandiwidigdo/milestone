"""MS Project XML: export -> import round trip keeps tasks, outline, links, constraints, baseline and calendar."""
from milestone import msproject

P = {"name": "Proyek Uji", "currency": "Rp", "lead": "Lead A", "workhours": {"start": "08:00", "end": "17:00"},
     "calendar": {"days": [0, 1, 2, 3, 4, 5], "holidays": ["2026-03-20"]}, "resources": [{"name": "Teknisi A", "rate": 50000, "dept": "Lab"}],
     "tasks": [
         {"uid": 10, "name": "Induk", "level": 0, "wbs": "1", "start": "2026-03-02", "finish": "2026-03-06", "duration": 5, "pct": 40, "preds": []},
         {"uid": 11, "name": "Anak 1", "level": 1, "wbs": "1.1", "start": "2026-03-02", "finish": "2026-03-03", "duration": 2, "pct": 100,
          "astart": "2026-03-02", "afinish": "2026-03-03", "resource": "Teknisi A", "priority": "HIGH", "fcost": 1000, "bstart": "2026-03-02",
          "bfinish": "2026-03-03", "bcost": 900, "notes": "cat", "preds": []},
         {"uid": 12, "name": "Anak 2", "level": 1, "wbs": "1.2", "start": "2026-03-04", "finish": "2026-03-06", "duration": 3, "pct": 0,
          "constraint": "SNET", "cdate": "2026-03-04", "resource": "Teknisi B", "preds": [{"uid": 11, "type": "SS", "lag": 2}]},
         {"uid": 13, "name": "Selesai", "level": 0, "wbs": "2", "start": "2026-03-06", "finish": "2026-03-06", "milestone": True, "preds": [{"uid": 12, "type": "FS", "lag": 0}]},
     ]}


def test_round_trip():
    xml = msproject.to_xml(P)
    assert xml.startswith(b"<?xml") and b"schemas.microsoft.com/project" in xml
    back = msproject.from_xml(xml)
    assert back["name"] == "Proyek Uji" and back["lead"] == "Lead A" and back["calendar"] == P["calendar"]
    t = {x["name"]: x for x in back["tasks"]}
    assert [x["level"] for x in back["tasks"]] == [0, 1, 1, 0]
    a1, a2 = t["Anak 1"], t["Anak 2"]
    assert (a1["start"], a1["finish"], a1["astart"], a1["afinish"], a1["pct"]) == ("2026-03-02", "2026-03-03", "2026-03-02", "2026-03-03", 100)
    assert (a1["priority"], a1["fcost"], a1["bcost"], a1["bstart"], a1["notes"], a1["resource"]) == ("HIGH", 1000, 900, "2026-03-02", "cat", "Teknisi A")
    assert a2["constraint"] == "SNET" and a2["cdate"] == "2026-03-04" and a2["resource"] == "Teknisi B"
    assert a2["preds"] == [{"uid": a1["uid"], "type": "SS", "lag": 2}]
    assert t["Selesai"]["milestone"] and {r["name"] for r in back["resources"]} == {"Teknisi A", "Teknisi B"}


def test_rejects_bad_files():
    import pytest
    for bad in (b"<x/>", b"not xml", b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY b "c">]><Project/>'):
        with pytest.raises(ValueError):
            msproject.from_xml(bad)


def test_manual_task_keeps_its_dates():
    """MS Project 'Manually Scheduled' tasks keep their dates; a stale constraint date must not move them."""
    xml = (b'<?xml version="1.0"?><Project xmlns="http://schemas.microsoft.com/project"><Name>M</Name><Tasks>'
           b'<Task><UID>1</UID><Name>Manual</Name><OutlineLevel>1</OutlineLevel><Manual>1</Manual><Start>2026-03-25T08:00:00</Start>'
           b'<Finish>2026-03-26T17:00:00</Finish><ManualStart>2026-03-25T08:00:00</ManualStart><ConstraintType>4</ConstraintType>'
           b'<ConstraintDate>2026-03-27T08:00:00</ConstraintDate></Task></Tasks></Project>')
    t = msproject.from_xml(xml)["tasks"][0]
    assert (t["constraint"], t["cdate"], t["start"], t["finish"]) == ("MSO", "2026-03-25", "2026-03-25", "2026-03-26")
