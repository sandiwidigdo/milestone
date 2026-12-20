"""Microsoft Project XML (MSPDI, "Save As > XML" in MS Project 2007-365): export a timeline and import a file.

Both directions go through the backup project dict of main.backup_doc / main.import_doc (kind labtech-project-backup),
so an import becomes a new timeline exactly like a JSON restore. Mapped: name, outline level, milestone, start, finish,
% complete, actual start / finish, constraint + date, priority, notes, fixed / actual / baseline cost, baseline start /
finish, predecessor links (type, lag in working days), resources (name, standard rate) and assignments (PIC),
project calendar (working weekdays and day-off exceptions) and currency symbol.
Not mapped: resource units, work contours, split tasks, recurring tasks, extra baselines, timephased data.
"""
import datetime as dt
import xml.etree.ElementTree as ET

NS = "http://schemas.microsoft.com/project"
CONS = {"": 0, "ALAP": 1, "MSO": 2, "MFO": 3, "SNET": 4, "SNLT": 5, "FNET": 6, "FNLT": 7}
CONS_BACK = {v: k for k, v in CONS.items() if k != "ALAP"}
LINK = {"FF": 0, "FS": 1, "SF": 2, "SS": 3}
LINK_BACK = {v: k for k, v in LINK.items()}
PRIO = {"LOW": 300, "NORMAL": 500, "HIGH": 700, "CRITICAL": 900}
MAX_BYTES = 20 * 1024 * 1024


def _prio_back(n):
    n = int(n or 500)
    return "CRITICAL" if n >= 850 else "HIGH" if n >= 650 else "NORMAL" if n >= 400 else "LOW"


def _sub(parent, tag, text=None):
    e = ET.SubElement(parent, tag)
    if text is not None:
        e.text = str(text)
    return e


def _dt(iso, end=False):
    return f"{iso}T{'17:00:00' if end else '08:00:00'}" if iso else None


def _hours(tl):
    try:
        a, b = [dt.time.fromisoformat(x.zfill(5)) for x in ((tl.get("workhours") or {}).get("start", "09:00"), (tl.get("workhours") or {}).get("end", "18:00"))]
        h = (b.hour * 60 + b.minute - a.hour * 60 - a.minute) / 60
        return h if 0 < h <= 24 else 8.0
    except ValueError:
        return 8.0


def to_xml(p):
    """Backup project dict -> MSPDI XML bytes."""
    ET.register_namespace("", NS)
    root = ET.Element(f"{{{NS}}}Project")
    q = lambda tag: f"{{{NS}}}{tag}"  # noqa: E731
    _sub(root, q("SaveVersion"), 14)
    _sub(root, q("Name"), f"{p['name']}.xml")
    _sub(root, q("Title"), p["name"])
    if p.get("lead"):
        _sub(root, q("Manager"), p["lead"])
    _sub(root, q("ScheduleFromStart"), 1)
    _sub(root, q("CurrencySymbol"), p.get("currency") or "Rp")
    _sub(root, q("CalendarUID"), 1)
    if p.get("status_date"):
        _sub(root, q("StatusDate"), _dt(p["status_date"], True))
    hpd = _hours(p)
    _sub(root, q("MinutesPerDay"), int(hpd * 60))
    cal = p.get("calendar") or {"days": [0, 1, 2, 3, 4], "holidays": []}
    cals = _sub(root, q("Calendars"))
    c = _sub(cals, q("Calendar"))
    _sub(c, q("UID"), 1)
    _sub(c, q("Name"), "Standard")
    _sub(c, q("IsBaseCalendar"), 1)
    wds = _sub(c, q("WeekDays"))
    for mon0 in range(7):  # Milestone 0 = Monday; MSPDI DayType 1 = Sunday
        wd = _sub(wds, q("WeekDay"))
        _sub(wd, q("DayType"), (mon0 + 1) % 7 + 1)
        _sub(wd, q("DayWorking"), int(mon0 in cal.get("days", [])))
    if cal.get("holidays"):
        exs = _sub(c, q("Exceptions"))
        for h in sorted(cal["holidays"]):
            ex = _sub(exs, q("Exception"))
            tp = _sub(ex, q("TimePeriod"))
            _sub(tp, q("FromDate"), f"{h}T00:00:00")
            _sub(tp, q("ToDate"), f"{h}T23:59:00")
            _sub(ex, q("Occurrences"), 1)
            _sub(ex, q("Name"), "Libur")
            _sub(ex, q("Type"), 1)
            _sub(ex, q("DayWorking"), 0)
    tasks = p.get("tasks") or []
    uidmap = {t["uid"]: i + 1 for i, t in enumerate(tasks)}
    tx = _sub(root, q("Tasks"))
    for i, t in enumerate(tasks):
        e = _sub(tx, q("Task"))
        nxt = tasks[i + 1] if i + 1 < len(tasks) else None
        summary = bool(nxt and int(nxt.get("level") or 0) > int(t.get("level") or 0))
        _sub(e, q("UID"), uidmap[t["uid"]])
        _sub(e, q("ID"), i + 1)
        _sub(e, q("Name"), t.get("name") or "")
        _sub(e, q("Manual"), 0)
        _sub(e, q("WBS"), t.get("wbs") or "")
        _sub(e, q("OutlineNumber"), t.get("wbs") or "")
        _sub(e, q("OutlineLevel"), int(t.get("level") or 0) + 1)
        _sub(e, q("Priority"), PRIO.get(t.get("priority") or "", 500))
        if t.get("start"):
            _sub(e, q("Start"), _dt(t["start"]))
            _sub(e, q("Finish"), _dt(t.get("finish") or t["start"], not t.get("milestone")))
        _sub(e, q("Duration"), f"PT{int((t.get('duration') or 0) * hpd)}H0M0S")
        _sub(e, q("DurationFormat"), 7)
        if t.get("work") is not None:
            _sub(e, q("Work"), f"PT{int(float(t['work']))}H0M0S")
        _sub(e, q("Milestone"), int(bool(t.get("milestone"))))
        _sub(e, q("Summary"), int(summary))
        _sub(e, q("PercentComplete"), int(round(float(t.get("pct") or 0))))
        if t.get("astart"):
            _sub(e, q("ActualStart"), _dt(t["astart"]))
        if t.get("afinish"):
            _sub(e, q("ActualFinish"), _dt(t["afinish"], True))
        _sub(e, q("ConstraintType"), CONS.get(t.get("constraint") or "", 0))
        if t.get("constraint") and t.get("cdate"):
            _sub(e, q("ConstraintDate"), _dt(t["cdate"]))
        if t.get("deadline"):
            _sub(e, q("Deadline"), _dt(t["deadline"], True))
        if t.get("fcost") is not None:
            _sub(e, q("FixedCost"), t["fcost"])
        if t.get("acost") is not None:
            _sub(e, q("ActualCost"), t["acost"])
        if t.get("notes"):
            _sub(e, q("Notes"), t["notes"])
        for pr in t.get("preds") or []:
            if pr["uid"] in uidmap:
                ln = _sub(e, q("PredecessorLink"))
                _sub(ln, q("PredecessorUID"), uidmap[pr["uid"]])
                _sub(ln, q("Type"), LINK.get(pr.get("type") or "FS", 1))
                _sub(ln, q("CrossProject"), 0)
                _sub(ln, q("LinkLag"), int((pr.get("lag") or 0) * hpd * 600))  # tenths of a minute
                _sub(ln, q("LagFormat"), 7)
        if t.get("bstart") or t.get("bcost") is not None:
            b = _sub(e, q("Baseline"))
            _sub(b, q("Number"), 0)
            if t.get("bstart"):
                _sub(b, q("Start"), _dt(t["bstart"]))
                _sub(b, q("Finish"), _dt(t.get("bfinish") or t["bstart"], True))
            if t.get("bcost") is not None:
                _sub(b, q("Cost"), t["bcost"])
    res = list(p.get("resources") or [])
    known = {r["name"].lower() for r in res}
    for t in tasks:
        for n in [x.strip() for x in (t.get("resource") or "").replace(";", ",").split(",") if x.strip()]:
            if n.lower() not in known:
                known.add(n.lower())
                res.append({"name": n, "rate": 0, "dept": ""})
    rx = _sub(root, q("Resources"))
    rid = {}
    for i, r in enumerate(res):
        e = _sub(rx, q("Resource"))
        _sub(e, q("UID"), i + 1)
        _sub(e, q("ID"), i + 1)
        _sub(e, q("Name"), r["name"])
        _sub(e, q("Type"), 1)
        if r.get("dept"):
            _sub(e, q("Group"), r["dept"])
        _sub(e, q("StandardRate"), r.get("rate") or 0)
        _sub(e, q("StandardRateFormat"), 2)  # per hour
        rid[r["name"].lower()] = i + 1
    ax = _sub(root, q("Assignments"))
    n = 0
    for t in tasks:
        for nm in [x.strip() for x in (t.get("resource") or "").replace(";", ",").split(",") if x.strip()]:
            n += 1
            a = _sub(ax, q("Assignment"))
            _sub(a, q("UID"), n)
            _sub(a, q("TaskUID"), uidmap[t["uid"]])
            _sub(a, q("ResourceUID"), rid[nm.lower()])
            _sub(a, q("Units"), 1)
    ET.indent(root)
    return b'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n' + ET.tostring(root, encoding="utf-8")


def _date(v):
    return v[:10] if v else None


def _num(v):
    try:
        return float(v) if v not in (None, "") else None
    except ValueError:
        return None


def from_xml(data):
    """MSPDI XML bytes -> backup project dict (raises ValueError on anything that is not a Project XML)."""
    if len(data) > MAX_BYTES:
        raise ValueError("File terlalu besar (maks. 20 MB)")
    head = data[:4096].decode("utf-8", "ignore").upper()
    if "<!DOCTYPE" in head or "<!ENTITY" in data.decode("utf-8", "ignore").upper():
        raise ValueError("File XML dengan DOCTYPE/ENTITY ditolak")
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ValueError(f"Bukan file XML yang valid: {e}")
    ns = root.tag[1:].split("}")[0] if root.tag.startswith("{") else ""
    q = (lambda tag: f"{{{ns}}}{tag}") if ns else (lambda tag: tag)
    if root.tag != q("Project"):
        raise ValueError("Bukan file Microsoft Project XML (Project)")
    g = lambda e, tag: (e.findtext(q(tag)) or "").strip()  # noqa: E731
    mpd = _num(g(root, "MinutesPerDay")) or 480
    hpd = mpd / 60
    days, hol = [0, 1, 2, 3, 4], []
    cal_uid = g(root, "CalendarUID")
    for c in root.iter(q("Calendar")):
        if cal_uid and g(c, "UID") != cal_uid:
            continue
        wd = [(int(g(w, "DayType") or 0), g(w, "DayWorking")) for w in c.iter(q("WeekDay")) if g(w, "DayType")]
        if any(d for d, _ in wd if 1 <= d <= 7):
            days = sorted((d + 5) % 7 for d, w in wd if 1 <= d <= 7 and w == "1")
        for ex in c.iter(q("Exception")):
            if g(ex, "DayWorking") == "1":
                continue
            a, b = _date(ex.findtext(f"{q('TimePeriod')}/{q('FromDate')}")), _date(ex.findtext(f"{q('TimePeriod')}/{q('ToDate')}"))
            if a and b:
                d0, d1 = dt.date.fromisoformat(a), dt.date.fromisoformat(b)
                while d0 <= d1 and len(hol) < 3000:
                    hol.append(d0.isoformat())
                    d0 += dt.timedelta(days=1)
        break
    resources, rname = [], {}
    for r in root.iter(q("Resource")):
        nm = g(r, "Name")
        if not nm:
            continue
        rname[g(r, "UID")] = nm
        resources.append({"name": nm[:80], "rate": _num(g(r, "StandardRate")) or 0, "dept": g(r, "Group")[:80]})
    assign = {}
    for a in root.iter(q("Assignment")):
        if g(a, "ResourceUID") in rname:
            assign.setdefault(g(a, "TaskUID"), []).append(rname[g(a, "ResourceUID")])
    tasks = []
    for e in root.iter(q("Task")):
        lvl = int(g(e, "OutlineLevel") or 1)
        if lvl == 0 or g(e, "IsNull") == "1" or not g(e, "Name"):
            continue  # project summary task (level 0) and blank rows
        uid = g(e, "UID")
        cons = CONS_BACK.get(int(g(e, "ConstraintType") or 0), "")
        cdate = _date(g(e, "ConstraintDate")) if cons else None
        if g(e, "Manual") == "1" and g(e, "Summary") != "1":
            # Manually Scheduled: MS Project keeps the dates as typed and ignores links and a stale constraint date;
            # Milestone has no manual mode, so pin the start with Must Start On to keep the same dates
            cons, cdate = "MSO", _date(g(e, "ManualStart") or g(e, "Start"))
        base = next((b for b in e.findall(q("Baseline")) if g(b, "Number") in ("", "0")), None)
        preds = []
        for ln in e.findall(q("PredecessorLink")):
            lag = (_num(g(ln, "LinkLag")) or 0) / 600 / hpd  # tenths of a minute -> working days
            preds.append({"uid": g(ln, "PredecessorUID"), "type": LINK_BACK.get(int(g(ln, "Type") or 1), "FS"), "lag": int(round(lag))})
        work = g(e, "Work")
        tasks.append({"uid": uid, "name": g(e, "Name")[:300], "level": lvl - 1, "milestone": g(e, "Milestone") == "1",
                      "start": _date(g(e, "Start")), "finish": _date(g(e, "Finish")), "pct": _num(g(e, "PercentComplete")) or 0,
                      "astart": _date(g(e, "ActualStart")), "afinish": _date(g(e, "ActualFinish")),
                      "constraint": cons, "cdate": cdate, "deadline": _date(g(e, "Deadline")),
                      "priority": _prio_back(g(e, "Priority")), "notes": g(e, "Notes")[:4000],
                      "fcost": _num(g(e, "FixedCost")) or None, "acost": _num(g(e, "ActualCost")) or None,
                      "bstart": _date(g(base, "Start")) if base is not None else None, "bfinish": _date(g(base, "Finish")) if base is not None else None,
                      "bcost": _num(g(base, "Cost")) if base is not None else None,
                      "work": _parse_hours(work), "resource": ", ".join(assign.get(uid, []))[:300], "preds": preds})
    if not tasks:
        raise ValueError("File Project XML tidak berisi tugas")
    name = g(root, "Title") or g(root, "Name").removesuffix(".xml") or "Proyek MS Project"
    return {"name": name[:120], "currency": (g(root, "CurrencySymbol") or "Rp")[:8], "lead": g(root, "Manager")[:120] or None, "status_date": _date(g(root, "StatusDate")),
            "calendar": {"days": days or [0, 1, 2, 3, 4], "holidays": sorted(set(hol))}, "resources": resources[:200], "tasks": tasks}


def _parse_hours(v):
    """'PT40H0M0S' -> 40.0 (None when empty or zero)."""
    if not v or not v.startswith("PT"):
        return None
    h = m = 0.0
    num = ""
    for ch in v[2:]:
        if ch.isdigit() or ch == ".":
            num += ch
        else:
            if ch == "H":
                h = float(num or 0)
            elif ch == "M":
                m = float(num or 0)
            num = ""
    return round(h + m / 60, 2) or None
