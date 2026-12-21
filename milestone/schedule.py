"""Scheduling engine (from LabtechDashboard tahap 3, same owner): work calendar, holidays, dependencies, constraints.

Calendar: {"days": [0..6] working weekdays (0 = Monday), "holidays": [ISO dates]}; default Monday-Friday.
Durations are working days; a task of n days starting on a working day d ends on the (n-1)th working day after d.
Dependencies on a task: [{"uid", "type": FS|SS|FF|SF, "lag": working days (may be negative)}], as in MS Project
and Gantt Excel:
  FS  start after the predecessor's finish (+ lag)     SS  start on/after the predecessor's start (+ lag)
  FF  finish on/after the predecessor's finish (+ lag) SF  finish on/after the predecessor's start (+ lag)
Constraint: "" = as the dependencies allow (a task without dependencies keeps its entered start),
"SNET" = start no earlier than cdate, "MSO" = must start on cdate (dependencies ignored), "FNET" = finish no earlier
than cdate, "MFO" = must finish on cdate (dependencies ignored), "SNLT" / "FNLT" = start / finish no later than cdate
(scheduled as soon as possible; a miss is reported as a conflict, like MS Project's scheduling warning),
"ALAP" = as late as possible: the task takes its late dates (early start + total slack), so it does not delay the
project finish; without predecessors its early start is the project start.
Inactive tasks (MS Project "Inactive") keep their dates but do not drive anything: links from them are ignored and a
parent spans only its active children (all children when every child is inactive).
A task with dependencies or a constraint is scheduled; its length in working days is kept. A parent always spans its
children, and a dependency on a parent uses that span. A cycle raises ValueError.
"""
import datetime as dt

TYPES = ("FS", "SS", "FF", "SF")
CONSTRAINTS = ("", "SNET", "MSO", "FNET", "MFO", "SNLT", "FNLT", "ALAP")
DEFAULT_CAL = {"days": [0, 1, 2, 3, 4], "holidays": []}


class Cal:
    def __init__(self, cal=None):
        cal = cal or DEFAULT_CAL
        self.days = set(cal.get("days") or DEFAULT_CAL["days"])
        self.hol = set(cal.get("holidays") or [])

    def work(self, d):
        return d.weekday() in self.days and d.isoformat() not in self.hol

    def on_or_after(self, d):
        for _ in range(3700):
            if self.work(d):
                return d
            d += dt.timedelta(days=1)
        raise ValueError("Kalender tanpa hari kerja")

    def shift(self, d, k):
        """The working day k working days from working day d (k may be negative)."""
        step = dt.timedelta(days=1 if k >= 0 else -1)
        d = self.on_or_after(d) if k >= 0 else self._on_or_before(d)
        for _ in range(abs(k)):
            d += step
            while not self.work(d):
                d += step
        return d

    def _on_or_before(self, d):
        for _ in range(3700):
            if self.work(d):
                return d
            d -= dt.timedelta(days=1)
        raise ValueError("Kalender tanpa hari kerja")

    def workdays(self, a, b):
        """Working days from a to b inclusive (0 when b < a)."""
        if b < a:
            return 0
        n, d = 0, a
        while d <= b:
            n += self.work(d)
            d += dt.timedelta(days=1)
        return n


def _d(iso):
    return dt.date.fromisoformat(iso) if iso else None


def parse_preds(text, wbs_to_uid):
    """'1.2FS+2, 3SS-1, 4' (WBS of the predecessor, type, lag in days) -> [{uid, type, lag}]; unknown WBS raise."""
    import re
    out = []
    for part in [p.strip() for p in str(text or "").replace(";", ",").split(",") if p.strip()]:
        m = re.fullmatch(r"([\d.]+?)\s*(FS|SS|FF|SF)?\s*(?:([+-])\s*(\d+)\s*[dDhH]?)?", part.upper())
        if not m or m.group(1).rstrip(".") not in wbs_to_uid:
            raise ValueError(f"Predecessor tidak dikenal: {part}")
        lag = int(m.group(4) or 0) * (-1 if m.group(3) == "-" else 1)
        out.append({"uid": wbs_to_uid[m.group(1).rstrip(".")], "type": m.group(2) or "FS", "lag": lag})
    return out


def _children(tasks):
    kids = {i: [] for i in range(len(tasks))}
    stack = []
    for i, t in enumerate(tasks):
        while stack and tasks[stack[-1]]["level"] >= t["level"]:
            stack.pop()
        if stack:
            kids[stack[-1]].append(i)
        stack.append(i)
    return kids


def schedule(tasks, cal=None):
    """Reschedule in place; returns the number of tasks whose dates changed."""
    alap = [t for t in tasks if t.get("constraint") == "ALAP" and t.get("start")]
    if not alap:
        return _forward(tasks, cal)
    starts = [t["start"] for t in tasks if t.get("start") and not t.get("inactive")]
    for t in alap:
        t["_base"], t["_shift"] = min(starts or [t["start"]]), 0
    before = [(t.get("start"), t.get("finish")) for t in tasks]
    for _ in range(len(alap) + 3):  # move ALAP tasks by their total slack until none has slack left
        _forward(tasks, cal)
        sl = slack([t for t in tasks], cal)
        more = [(t, sl[t["uid"]][0]) for t in alap if t["uid"] in sl and sl[t["uid"]][0] > 0]
        if not more:
            break
        for t, k in more:
            t["_shift"] += k
    for t in alap:
        t.pop("_base", None), t.pop("_shift", None)
    return sum(b != (t.get("start"), t.get("finish")) for b, t in zip(before, tasks))


def _forward(tasks, cal=None):
    c = Cal(cal)
    idx = {t["uid"]: i for i, t in enumerate(tasks)}
    kids = _children(tasks)
    parents = [i for i in range(len(tasks)) if kids[i]]
    anc = {}
    for p in parents:
        stack = list(kids[p])
        while stack:
            k = stack.pop()
            anc.setdefault(k, set()).add(p)
            stack += kids[k]
    _check_cycles(tasks, idx, kids, anc)
    changed = set()
    for _ in range(len(tasks) + 2):
        moved = False
        for p in reversed(parents):  # spans first, so dependencies on parents see current dates
            act = [k for k in kids[p] if not tasks[k].get("inactive")] or kids[p]
            s = [tasks[k]["start"] for k in act if tasks[k]["start"]]
            f = [tasks[k]["finish"] for k in act if tasks[k]["finish"]]
            if s:
                tasks[p]["start"], tasks[p]["finish"] = min(s), max(f)
        for i, t in enumerate(tasks):
            if kids[i] or not (t.get("preds") or t.get("constraint") or t.get("lvl") or t.get("cal")) or not t["start"]:
                continue
            ct = Cal(t["cal"]) if t.get("cal") else c  # task / resource calendar (MS Project)
            if "_n" not in t:  # duration in working days, fixed once so moving the task keeps its length
                t["_n"] = 1 if t.get("milestone") else max(1, c.workdays(_d(t["start"]), _d(t["finish"] or t["start"])))
            n = t["_n"]
            start = _start(t, tasks, idx, ct, n)
            start = ct.on_or_after(start)
            if t.get("lvl"):  # MS Project leveling delay, in working days after the early start
                start = ct.shift(start, int(t["lvl"]))
            s, f = start.isoformat(), (start if t.get("milestone") else ct.shift(start, n - 1)).isoformat()
            if (s, f) != (t["start"], t["finish"]):
                t["start"], t["finish"] = s, f
                changed.add(i)
                moved = True
        if not moved:
            break
    return len(changed)


def _start(t, tasks, idx, c, n):
    if t.get("constraint") == "MSO" and t.get("cdate"):
        return _d(t["cdate"])
    if t.get("constraint") == "MFO" and t.get("cdate"):
        return c.shift(c._on_or_before(_d(t["cdate"])), -(n - 1))
    cands = [_d(t["_base"])] if t.get("constraint") == "ALAP" and "_base" in t else []
    for p in t.get("preds") or []:
        q = tasks[idx[p["uid"]]]
        if not q["start"] or q.get("inactive"):
            continue
        ps, pf, lag = _d(q["start"]), _d(q["finish"] or q["start"]), int(p.get("lag") or 0)
        if p["type"] == "FS":
            cands.append(c.shift(pf, 1 + lag) if not q.get("milestone") else c.shift(c.on_or_after(pf), lag))
        elif p["type"] == "SS":
            cands.append(c.shift(ps, lag))
        else:
            fin = c.shift(pf if p["type"] == "FF" else ps, lag)
            cands.append(c.shift(fin, -(n - 1)))
    if t.get("constraint") == "SNET" and t.get("cdate"):
        cands.append(_d(t["cdate"]))
    if t.get("constraint") == "FNET" and t.get("cdate"):
        cands.append(c.shift(c._on_or_before(_d(t["cdate"])), -(n - 1)))
    if t.get("lvl") and t.get("lvlbase") and not t.get("preds"):
        cands.append(_d(t["lvlbase"]))
    start = max(cands) if cands else _d(t.get("lvlbase") or t["start"])
    return c.shift(c.on_or_after(start), t["_shift"]) if t.get("_shift") else start


def _check_cycles(tasks, idx, kids, anc):
    """No task may depend on itself, its parent or its child, directly or through other tasks."""
    edges = {i: set() for i in range(len(tasks))}
    for i, t in enumerate(tasks):
        for p in t.get("preds") or []:
            if p["uid"] not in idx:
                raise ValueError(f"Task {t['wbs'] or t['name']}: predecessor tidak ada lagi")
            j = idx[p["uid"]]
            if j == i or j in anc.get(i, ()) or i in anc.get(j, ()):
                raise ValueError(f"Task {t['wbs'] or t['name']}: tidak boleh bergantung pada dirinya, induk atau sub-tasknya")
            edges[i].add(j)
    for p, ks in kids.items():  # a parent finishes with its children
        edges[p] |= set(ks)
    state = {}

    def visit(i):
        state[i] = 1
        for j in edges[i]:
            if state.get(j) == 1:
                raise ValueError(f"Dependency melingkar di task {tasks[j]['wbs'] or tasks[j]['name']}")
            if not state.get(j):
                visit(j)
        state[i] = 2

    import sys
    sys.setrecursionlimit(max(sys.getrecursionlimit(), 10000))
    for i in range(len(tasks)):
        if not state.get(i):
            visit(i)


NIGHT_DAYS = [1, 2, 3, 4, 5]  # MS Project Night Shift: 23:00-08:00 from Monday night to Saturday morning; at day
# granularity the shift's 8-hour blocks fall on Tuesday..Saturday (Monday holds only its first hour)


def merge_cal(cal, others=(), all_days=False, night=False):
    """Working time of a task: the project calendar, every day (MS Project '24 Hours') or the Night Shift days, narrowed
    by each assigned resource's calendar (working weekdays and days off). Falls back to the project calendar when
    nothing is left."""
    base = ({"days": list(range(7)), "holidays": []} if all_days else
            {"days": NIGHT_DAYS, "holidays": (cal or DEFAULT_CAL).get("holidays") or []} if night else (cal or DEFAULT_CAL))
    days, hol = set(base.get("days") or DEFAULT_CAL["days"]), set(base.get("holidays") or [])
    for r in others:
        if r.get("days"):
            days &= set(r["days"])
        hol |= set(r.get("off") or [])
    return {"days": sorted(days), "holidays": sorted(hol)} if days else None


def clean_calendar(cal):
    if not isinstance(cal, dict):
        return dict(DEFAULT_CAL)
    days = sorted({int(x) for x in cal.get("days") or [] if str(x).isdigit() and 0 <= int(x) <= 6})
    if not days:
        raise ValueError("Pilih minimal satu hari kerja")
    hol = []
    for h in cal.get("holidays") or []:
        try:
            hol.append(dt.date.fromisoformat(str(h).strip()).isoformat())
        except ValueError:
            raise ValueError(f"Tanggal libur tidak valid: {h}")
    return {"days": days, "holidays": sorted(set(hol))}


def slack(tasks, cal=None):
    """Total slack (working days) and critical flag per leaf task, like MS Project's Total Slack / Critical.
    Backward pass from the project finish over FS/SS/FF/SF links with lag; returns {uid: (slack, critical)}."""
    c = Cal(cal)
    kids = _children(tasks)
    leaves = [i for i, t in enumerate(tasks) if not kids[i] and t.get("start") and t.get("finish") and not t.get("inactive")]
    if not leaves:
        return {}
    idx = {t["uid"]: i for i, t in enumerate(tasks)}
    end = max(_d(tasks[i]["finish"]) for i in leaves)
    n = {i: 1 if tasks[i].get("milestone") else max(1, c.workdays(_d(tasks[i]["start"]), _d(tasks[i]["finish"]))) for i in leaves}
    lf = {i: c._on_or_before(end) for i in leaves}
    succ = {i: [] for i in leaves}
    for j in leaves:
        for p in tasks[j].get("preds") or []:
            i = idx.get(p["uid"])
            if i in succ:
                succ[i].append((j, p["type"], int(p.get("lag") or 0)))
    for _ in range(len(leaves) + 2):
        moved = False
        for i in leaves:
            best = c._on_or_before(end)
            for j, ty, lag in succ[i]:
                ls_j = c.shift(lf[j], -(n[j] - 1))
                if ty == "FS":
                    cand = c.shift(ls_j, -1 - lag) if not tasks[i].get("milestone") else c.shift(ls_j, -lag)
                elif ty == "SS":
                    cand = c.shift(c.shift(ls_j, -lag), n[i] - 1)
                elif ty == "FF":
                    cand = c.shift(lf[j], -lag)
                else:
                    cand = c.shift(c.shift(lf[j], -lag), n[i] - 1)
                best = min(best, cand)
            if best != lf[i]:
                lf[i], moved = best, True
        if not moved:
            break
    out = {}
    for i in leaves:
        f = _d(tasks[i]["finish"])
        sl = c.workdays(f + dt.timedelta(days=1), lf[i]) if lf[i] >= f else -c.workdays(lf[i] + dt.timedelta(days=1), f)
        out[tasks[i]["uid"]] = (sl, sl <= 0)
    return out
