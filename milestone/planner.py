"""Microsoft Planner Excel (Plan options > Export as Excel) <-> Milestone backup project dict.

Planner has no file import, so the export side writes the same workbook layout Planner exports (sheets Plan,
Consolidated Data, Buckets) for comparison and for people who keep Planner data in Excel.
Mapping: bucket -> top-level summary task, Planner task -> level 1, checklist item -> level 2 sub-task.
Stdlib only (zipfile + ElementTree); no formulas, no macros are read.
"""
import io
import re
import zipfile
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape

MAX_BYTES = 20 * 1024 * 1024
NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
COLS = ["Task ID", "Task Name", "Bucket", "Goal", "Status", "Priority", "Assigned To", "Created By", "Created Date", "Due date",
        "Start date", "Finish date", "Is Recurring", "Late", "Completed Date", "Completed By", "Completed Checklist Items",
        "Checklist Items", "Labels", "Notes"]
PRIO = {"Urgent": "CRITICAL", "Important": "HIGH", "Medium": "NORMAL", "Low": "LOW"}
PRIO_BACK = {v: k for k, v in PRIO.items()}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
LABELS = "Labels: "


def _col(ref):
    n = 0
    for ch in re.match(r"[A-Z]+", ref).group():
        n = n * 26 + ord(ch) - 64
    return n - 1


def _sheets(data):
    """{sheet name: [[cell text, ...], ...]} for a .xlsx file (inline and shared strings)."""
    if len(data) > MAX_BYTES:
        raise ValueError("File terlalu besar (maks. 20 MB)")
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ValueError("Bukan file Excel (.xlsx)")
    names = set(z.namelist())
    if "xl/workbook.xml" not in names:
        raise ValueError("Bukan file Excel (.xlsx)")
    for n in names:
        if z.getinfo(n).file_size > 50 * MAX_BYTES:
            raise ValueError("Isi file terlalu besar")
    read = lambda n: ET.fromstring(z.read(n))  # noqa: E731
    shared = [''.join(t.text or '' for t in si.iter(NS + "t")) for si in read("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in names else []
    rels = {r.get("Id"): r.get("Target") for r in read("xl/_rels/workbook.xml.rels")}
    out = {}
    for s in read("xl/workbook.xml").iter(NS + "sheet"):
        target = rels.get(s.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"), "")
        path = "xl/" + target.lstrip("/").removeprefix("xl/")
        if path not in names:
            continue
        rows = []
        for r in read(path).iter(NS + "row"):
            cells = {}
            for c in r.iter(NS + "c"):
                v = c.find(NS + "v")
                if c.get("t") == "inlineStr":
                    txt = ''.join(t.text or '' for t in c.iter(NS + "t"))
                elif v is None:
                    txt = ""
                elif c.get("t") == "s":
                    txt = shared[int(v.text)]
                else:
                    txt = v.text or ""
                cells[_col(c.get("r"))] = txt
            rows.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
        out[s.get("name")] = rows
    return out


def _d(v):
    return v if v and DATE.match(v) else None


def from_xlsx(data):
    """Planner Excel export bytes -> backup project dict (raises ValueError when it is not a Planner export)."""
    sh = _sheets(data)
    rows = sh.get("Consolidated Data") or []
    if not rows or rows[0][:3] != COLS[:3]:
        raise ValueError("Bukan ekspor Excel dari Microsoft Planner (sheet 'Consolidated Data' tidak ada)")
    head = rows[0]
    recs = [dict(zip(head, r + [""] * (len(head) - len(r)))) for r in rows[1:] if any(r)]
    plan = (sh.get("Plan") or [[], []])
    name = (plan[1][1] if len(plan) > 1 and len(plan[1]) > 1 else "") or "Planner"
    order = [r[1] for r in (sh.get("Buckets") or [])[1:] if len(r) > 1 and r[1]]
    for r in recs:
        if r["Bucket"] and r["Bucket"] not in order:
            order.append(r["Bucket"])
    tasks, uid = [], 0

    def add(**f):
        nonlocal uid
        uid += 1
        tasks.append({"uid": str(uid), "preds": [], **f})
    people = set()
    for b in order + [""]:
        items = [r for r in recs if r["Bucket"] == b]
        if not items:
            continue
        if b:
            add(name=b[:300], level=0)
        lvl = 1 if b else 0
        for r in items:
            start, due = _d(r["Start date"]), _d(r["Due date"])
            done = r["Status"] == "Completed"
            pct = 100 if done else 50 if r["Status"] == "In progress" else 0
            notes = r["Notes"]
            labels = ", ".join(x.strip() for x in r["Labels"].split(";") if x.strip())[:500]  # Planner labels -> Milestone Labels (U408)
            who = [p.strip() for p in r["Assigned To"].split(";") if p.strip()]
            people.update(who)
            add(name=r["Task Name"][:300] or "(tanpa nama)", level=lvl, start=start or due, finish=due or start, pct=pct,
                astart=(start or due) if pct else None, afinish=_d(r["Completed Date"]) if done else None,
                priority=PRIO.get(r["Priority"], "NORMAL"), resource=", ".join(who)[:300], notes=notes[:4000],
                custom={k: v for k, v in (("_labels", labels), ("_cby", (r.get("Created By") or "").strip()[:120]),
                                          ("_cdate", _d(r.get("Created Date")))) if v})  # Planner "Created by … on …"
            items_ = [x.strip() for x in r["Checklist Items"].split(";") if x.strip()]
            m = re.match(r"(\d+)/(\d+)", r["Completed Checklist Items"] or "")
            all_done = done or (m and m.group(1) == m.group(2) and m.group(2) != "0")
            for it in items_:
                add(name=it[:300], level=lvl + 1, start=start or due, finish=due or start, pct=100 if all_done else 0)
            if m and 0 < int(m.group(1)) < int(m.group(2)):
                tasks[-len(items_) - 1]["notes"] = (tasks[-len(items_) - 1]["notes"] + "\n" if tasks[-len(items_) - 1]["notes"] else "") + \
                    f"Checklist selesai {m.group(1)}/{m.group(2)} (Excel Planner tidak menyebut item mana)"
    if not tasks:
        raise ValueError("Tidak ada tugas di file")
    return {"name": name[:200], "currency": "Rp", "resources": [{"name": p} for p in sorted(people)][:500], "tasks": tasks}


def _state(t):
    p = t.get("pct") or 0
    return "Completed" if p >= 100 else "In progress" if p > 0 else "Not started"


def to_rows(p, today):
    """Backup project dict -> Planner 'Consolidated Data' rows (header first)."""
    ts = p["tasks"]
    out, buckets = [COLS], []
    for i, t in enumerate(ts):
        lvl = t.get("level", 0)
        nxt = ts[i + 1]["level"] if i + 1 < len(ts) else -1
        if lvl == 0 and nxt > 0:
            buckets.append(t["name"])
            continue
        if lvl >= 2:
            continue  # exported as checklist items of their level-1 task
        bucket = buckets[-1] if lvl == 1 and buckets else ""
        kids = []
        for k in ts[i + 1:]:
            if k.get("level", 0) <= lvl:
                break
            if k.get("level") == lvl + 1:
                kids.append(k)
        notes, labels = t.get("notes") or "", ""
        lines = notes.split("\n")
        lines = [x for x in lines if not x.startswith("Checklist selesai ")]
        if lines and lines[-1].startswith(LABELS):
            labels = lines.pop()[len(LABELS):]
        cl = (t.get("custom") or {}).get("_labels")
        if cl:
            labels = ";".join(x.strip() for x in cl.split(",") if x.strip())
        st = _state(t)
        due = t.get("finish") or ""
        out.append(["", t["name"], bucket, "", st, PRIO_BACK.get(t.get("priority") or "NORMAL", "Medium"),
                    ";".join(x.strip() for x in (t.get("resource") or "").split(",") if x.strip()), "", "", due, t.get("start") or "", "",
                    "", "true" if due and due < today and st != "Completed" else "false", t.get("afinish") or "" if st == "Completed" else "", "",
                    f"{sum(1 for k in kids if (k.get('pct') or 0) >= 100)}/{len(kids)}" if kids else "", ";".join(k["name"] for k in kids), labels,
                    "\n".join(lines)])
    return out, buckets


def _sheet_xml(rows):
    def cell(ci, ri, v):
        ref = ""
        n = ci + 1
        while n:
            n, rem = divmod(n - 1, 26)
            ref = chr(65 + rem) + ref
        return f'<c r="{ref}{ri}" t="inlineStr"><is><t xml:space="preserve">{escape(str(v))}</t></is></c>'
    body = "".join(f'<row r="{ri}">' + "".join(cell(ci, ri, v) for ci, v in enumerate(r)) + "</row>" for ri, r in enumerate(rows, 1))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f'<sheetData>{body}</sheetData></worksheet>')


def to_xlsx(p, today):
    """Backup project dict -> .xlsx bytes in Planner's export layout."""
    rows, buckets = to_rows(p, today)
    sheets = [("Plan", [["Plan ID", "Plan name", "Date of export"], ["", p["name"], today]]), ("Consolidated Data", rows),
              ("Buckets", [["Bucket ID", "Bucket Name"]] + [["", b] for b in buckets])]
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", '<?xml version="1.0" encoding="UTF-8"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in range(1, len(sheets) + 1))
                   + "</Types>")
        z.writestr("_rels/.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", '<?xml version="1.0" encoding="UTF-8"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
                   'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets>'
                   + "".join(f'<sheet name="{escape(n)}" sheetId="{i}" r:id="rId{i}"/>' for i, (n, _) in enumerate(sheets, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", '<?xml version="1.0" encoding="UTF-8"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
                             for i in range(1, len(sheets) + 1)) + "</Relationships>")
        for i, (_, rows_) in enumerate(sheets, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sheet_xml(rows_))
    return buf.getvalue()
