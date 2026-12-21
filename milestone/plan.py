"""Pure task-list logic, no database: validation, structural operations, WBS, roll-ups and scheduling.

A timeline is an ordered list of task dicts (by `pos`) with an outline `level`; a task with deeper tasks right
under it is a parent. Parents always span their children and carry the duration-weighted % of their leaves.
Dependencies: preds = [{"id": task id, "type": FS|SS|FF|SF, "lag": working days}].
"""
import datetime as dt
import re

from . import schedule

STATUSES = ("", "Planned", "In Progress", "Completed", "On Hold", "Cancelled")
PRIORITIES = ("", "LOW", "NORMAL", "HIGH", "CRITICAL")
DATES = ("start", "finish", "bstart", "bfinish", "astart", "afinish", "cdate", "deadline")
MONEY = ("bcost", "fcost", "acost")
TEXT = ("name", "status", "priority", "resource", "notes", "cons", "ext_id")  # ext_id: link to Microsoft Planner
EDITABLE = TEXT + DATES + MONEY + ("pct", "milestone", "preds", "duration", "work", "custom")
MAX_COLS = 20  # custom columns per timeline
MAX_CUSTOM = 40  # values per task: custom columns plus Task Information extras ("_" keys)


def _date(v, field):
    if v in (None, ""):
        return None
    try:
        return dt.date.fromisoformat(str(v)[:10]).isoformat()
    except ValueError:
        raise ValueError(f"Tanggal tidak valid di {field}: {v}")


REPEATS = ("daily", "weekdays", "weekly", "monthly", "yearly")


def _add_months(d, n):
    import calendar
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return d.replace(year=y, month=m, day=min(d.day, calendar.monthrange(y, m)[1]))


def parse_repeat(rule):
    """'weekly' or 'weekly:2' (every 2 weeks; Planner Repeat > Custom) -> (unit, interval); None when invalid."""
    unit, _, n = (rule or "").partition(":")
    if unit not in REPEATS:
        return None
    try:
        n = int(n or 1)
    except ValueError:
        return None
    return (unit, n) if 1 <= n <= 999 else None


def step_date(f, unit, n=1):
    """One repeat step from date f. Shared by Planner Repeat and MS Project Recurring task."""
    if unit == "daily":
        return f + dt.timedelta(days=n)
    if unit == "weekdays":
        for _ in range(n):
            f += dt.timedelta(days=3 if f.weekday() == 4 else 2 if f.weekday() == 5 else 1)
        return f
    if unit == "weekly":
        return f + dt.timedelta(days=7 * n)
    return _add_months(f, n if unit == "monthly" else 12 * n)


def occurrences(start, finish, rule, count):
    """(start, finish) of the next `count` occurrences after the given one, keeping the task length."""
    r = parse_repeat(rule)
    if not r or not finish:
        return []
    f = dt.date.fromisoformat(finish[:10])
    gap = f - (dt.date.fromisoformat(start[:10]) if start else f)
    out, unit, n = [], *r
    for k in range(1, max(0, min(count, 500)) + 1):  # counted from the first date, so 31 Jan -> 28 Feb -> 31 Mar (no drift)
        nf = step_date(f, unit, n * k)
        out.append(((nf - gap).isoformat(), nf.isoformat()))
    return out


def next_occurrence(t):
    """Planner Repeat: (start, finish) of the next occurrence, the due date moved by the rule; None when not recurring."""
    o = occurrences(t.get("start"), t.get("finish"), (t.get("custom") or {}).get("_repeat"), 1)
    return o[0] if o else None


def is_done(t):
    return (t.get("pct") or 0) >= 100 or t.get("status") == "Completed"


def clean_patch(patch):
    """Validate the editable fields of one task; returns a cleaned dict (unknown keys raise)."""
    out = {}
    for k, v in patch.items():
        if k not in EDITABLE:
            raise ValueError(f"Kolom tidak dikenal: {k}")
        if k in DATES:
            out[k] = _date(v, k)
        elif k in MONEY:
            if v in (None, ""):
                out[k] = None
            else:
                n = float(v)
                if n < 0:
                    raise ValueError("Biaya tidak boleh negatif")
                out[k] = n
        elif k == "pct":
            if v in (None, ""):
                out[k] = None
            else:
                n = float(v)
                if not 0 <= n <= 100:
                    raise ValueError("% selesai harus 0 - 100")
                out[k] = n
        elif k == "duration":
            out[k] = None if v in (None, "") else int(v)
            if out[k] is not None and not 1 <= out[k] <= 3650:
                raise ValueError("Durasi 1 - 3650 hari kerja")
        elif k == "milestone":
            out[k] = bool(v)
        elif k == "work":
            out[k] = None if v in (None, "") else float(v)
            if out[k] is not None and not 0 <= out[k] <= 100000:
                raise ValueError("Work (jam) 0 - 100000")
        elif k == "custom":
            if not isinstance(v, dict) or len(v) > MAX_CUSTOM:
                raise ValueError(f"Kolom kustom harus berupa daftar nama: nilai, paling banyak {MAX_CUSTOM}")
            out[k] = {str(a).strip()[:60]: str(b or "").strip()[:4000 if str(a).strip() == "_links" else 500] for a, b in v.items() if str(a).strip() and str(b or "").strip()}
        elif k == "preds":
            preds = []
            for p in v or []:
                ty = str(p.get("type") or "FS").upper()
                if ty not in schedule.TYPES:
                    raise ValueError(f"Jenis dependency tidak dikenal: {ty}")
                preds.append({"id": int(p["id"]), "type": ty, "lag": int(p.get("lag") or 0)})
            out[k] = preds
        else:
            s = str(v or "").strip()
            if k == "name" and not s:
                raise ValueError("Nama tugas wajib diisi")
            if k == "status" and s not in STATUSES:
                raise ValueError(f"Status tidak dikenal: {s}")
            if k == "priority" and s not in PRIORITIES:
                raise ValueError(f"Prioritas tidak dikenal: {s}")
            if k == "cons" and s not in schedule.CONSTRAINTS:
                raise ValueError(f"Constraint tidak dikenal: {s}")
            out[k] = s[:2000]
    return out


def apply_patch(t, patch, cal):
    """Apply a cleaned patch to task t; a duration sets the finish from the start in working days."""
    dur = patch.pop("duration", None)
    t.update(patch)
    if t.get("milestone"):
        t["finish"] = t["start"]
    elif dur and t.get("start"):
        c = schedule.Cal(cal)
        s = c.on_or_after(dt.date.fromisoformat(t["start"]))
        t["start"], t["finish"] = s.isoformat(), c.shift(s, dur - 1).isoformat()
    if t.get("start") and t.get("finish") and t["finish"] < t["start"]:
        raise ValueError(f"Tanggal selesai sebelum tanggal mulai: {t['name']}")
    if t.get("status") == "Completed" and (t.get("pct") or 0) < 100:
        t["pct"] = 100.0


def block_end(ts, i):
    j = i + 1
    while j < len(ts) and ts[j]["level"] > ts[i]["level"]:
        j += 1
    return j


def clamp_levels(ts):
    for i, t in enumerate(ts):
        t["level"] = max(0, min(t["level"], ts[i - 1]["level"] + 1 if i else 0))


def move(ts, i, kind):
    """Indent / outdent / up / down task i with its subtasks; returns False when not possible."""
    here = ts[i]
    if kind in ("in", "out"):
        d = 1 if kind == "in" else -1
        if (d > 0 and (i == 0 or ts[i - 1]["level"] < here["level"])) or (d < 0 and here["level"] == 0):
            return False
        for k in range(i, block_end(ts, i)):
            ts[k]["level"] += d
    elif kind == "up":
        j = i - 1
        while j >= 0 and ts[j]["level"] > here["level"]:
            j -= 1
        if j < 0 or ts[j]["level"] != here["level"]:
            return False
        b = ts[i:block_end(ts, i)]
        del ts[i:block_end(ts, i)]
        ts[j:j] = b
    elif kind == "down":
        end = block_end(ts, i)
        if end >= len(ts) or ts[end]["level"] != here["level"]:
            return False
        nb = block_end(ts, end) - end
        b = ts[i:end]
        del ts[i:end]
        ts[i + nb:i + nb] = b
    else:
        raise ValueError(f"Operasi tidak dikenal: {kind}")
    clamp_levels(ts)
    return True


def wbs(ts):
    c, out = [], []
    for t in ts:
        del c[t["level"] + 1:]
        while len(c) <= t["level"]:
            c.append(0)
        c[t["level"]] += 1
        out.append(".".join(str(x or 1) for x in c))
    return out


OPTS = {"pct_mode": ("weighted", "simple"), "parent_dur": ("span", "sum"), "costs": (True, False), "auto_cost": (True, False)}


def clean_opts(o):
    """Project options like the General tab of Gantt Excel; unknown values fall back to the default (first)."""
    o = o or {}
    return {k: (o.get(k) if o.get(k) in vals else vals[0]) for k, vals in OPTS.items()}


def res_names(t):
    """Names in a task's Resource field ('Ana, Budi[50%]' -> ['ana', 'budi'])."""
    return [re.sub(r"\[.*?\]", "", x).strip().lower() for x in (t.get("resource") or "").split(",") if x.strip()]


def res_units(t):
    """Assignment units of a task's resources ('Ana, Budi[50%]' -> {'ana': 1.0, 'budi': 0.5}); MS Project Units."""
    out = {}
    for x in (t.get("resource") or "").split(","):
        m = re.match(r"\s*([^\[]+?)\s*(?:\[\s*(\d+(?:[.,]\d+)?)\s*%?\s*\])?\s*$", x)
        if m and m.group(1).strip():
            out[m.group(1).strip().lower()] = float((m.group(2) or "100").replace(",", ".")) / 100
    return out


def task_sched_extra(t, cal, resources):
    """Calendar and leveling delay of one task for the scheduler (MS Project task/resource calendars, Level Resource)."""
    cx, out = t.get("custom") or {}, {}
    rmap = {r["name"].lower(): r for r in resources or []}
    rs = [rmap[n] for n in res_names(t) if n in rmap and (rmap[n].get("days") or rmap[n].get("off"))]
    if rs or cx.get("_cal") in ("24", "night"):
        out["cal"] = schedule.merge_cal(cal, rs, cx.get("_cal") == "24", cx.get("_cal") == "night")
    if cx.get("_lvl"):
        base, _, d = cx["_lvl"].partition("|")
        out["lvl"], out["lvlbase"] = int(d or 0), base or None
    return out


def overallocated(ts, cal, resources=None):
    """{task id: [resource, ...]} for leaf tasks sharing a resource on the same working day with another task, when
    their assignment units add up to more than the resource's maximum units (default 100%)."""
    cap = {r["name"].lower(): float(r.get("max") or 100) / 100 for r in resources or [] if r.get("name")}
    use = {}
    for t in ts:
        if t.get("parent") or t.get("milestone") or not t.get("start") or not t.get("finish") or is_done(t) or (t.get("custom") or {}).get("_inactive"):
            continue
        tc = schedule.Cal(task_sched_extra(t, cal, resources).get("cal") or cal)
        d, f = dt.date.fromisoformat(t["start"]), dt.date.fromisoformat(t["finish"])
        while d <= f:
            if tc.work(d):
                for r, un in res_units(t).items():
                    use.setdefault((r, d), []).append((t["id"], un))
            d += dt.timedelta(days=1)
    out = {}
    for (r, _), got in use.items():
        ids = [i for i, _ in got]
        if len(ids) > 1 and sum(u for _, u in got) > cap.get(r, 1.0) + 1e-9:
            for i in ids:
                out.setdefault(i, set()).add(r)
    return {k: sorted(v) for k, v in out.items()}


def clear_leveling(ts, cal):
    """MS Project Clear Leveling: drop the leveling delay and put each task back on its early start, same length."""
    c, n = schedule.Cal(cal), 0
    for t in ts:
        cx = t.get("custom") or {}
        if "_lvl" not in cx:
            continue
        n += 1
        base = cx["_lvl"].partition("|")[0]
        if base and t.get("start") and t.get("finish"):
            k = max(1, c.workdays(dt.date.fromisoformat(t["start"]), dt.date.fromisoformat(t["finish"])))
            s0 = c.on_or_after(dt.date.fromisoformat(base))
            t["start"], t["finish"] = s0.isoformat(), c.shift(s0, k - 1).isoformat()
        t["custom"] = {k2: v for k2, v in cx.items() if k2 != "_lvl"}
    return n


PRIO_RANK = {"CRITICAL": 4, "HIGH": 3, "NORMAL": 2, "": 2, "LOW": 1}


def level(ts, cal, opts=None, resources=None):
    """MS Project Level Resource (day by day, priority then ID order): give the later, lower-priority task of each
    over-allocation a leveling delay (custom _lvl = 'early start|working days') until no resource is used twice a day.
    Returns the number of tasks delayed. Clear leveling = remove _lvl."""
    clear_leveling(ts, cal)
    base = {}
    for _ in range(2000):
        derive(ts, cal, opts, resources)
        for t in ts:
            base.setdefault(t["id"], t.get("start"))
        over = overallocated(ts, cal, resources)
        if not over:
            break
        rank = {t["id"]: (dt.date.fromisoformat(t["start"]), -PRIO_RANK.get(t.get("priority") or "", 2), t["pos"]) for t in ts if t["id"] in over}
        first = min(rank, key=rank.get)  # the earliest conflict; delay the other party that ranks lower
        t0 = next(t for t in ts if t["id"] == first)
        rs, f0 = set(over[first]), t0["finish"]
        rivals = [t for t in ts if t["id"] in over and t["id"] != first and set(over[t["id"]]) & rs and t["start"] <= f0 and t["finish"] >= t0["start"]]
        if not rivals:
            break
        victim = max(rivals + [t0], key=lambda t: (-PRIO_RANK.get(t.get("priority") or "", 2), dt.date.fromisoformat(t["start"]), t["pos"]))
        cx = dict(victim.get("custom") or {})
        b, _, d = (cx.get("_lvl") or f"{base[victim['id']]}|0").partition("|")
        cx["_lvl"] = f"{b}|{int(d) + 1}"
        victim["custom"] = cx
    return sum(1 for t in ts if (t.get("custom") or {}).get("_lvl"))


def split_parts(t):
    """MS Project Split Task: custom _split = 'k:g,...' = after k working days of work, pause g working days."""
    out = []
    for p in ((t.get("custom") or {}).get("_split") or "").split(","):
        k, _, g = p.partition(":")
        if k.strip().isdigit() and g.strip().isdigit() and int(g) > 0:
            out.append((int(k), int(g)))
    return sorted(out)


def split_gaps(t, cal):
    """Calendar ranges (start, end) of the pauses of a split task, from its start."""
    if not t.get("start"):
        return []
    c, s0, done, out = schedule.Cal(cal), dt.date.fromisoformat(t["start"]), 0, []
    for k, g in split_parts(t):
        a = c.shift(s0, k + done)
        out.append((a.isoformat(), c.shift(a, g - 1).isoformat()))
        done += g
    return out


def derive(ts, cal, opts=None, resources=None):
    """Renumber, schedule, roll up parents; sets wbs, parent, duration (working days) on every task.
    opts: pct_mode weighted (by calendar days) | simple (plain average); parent_dur span (start to finish) | sum (of children)."""
    opts = clean_opts(opts)
    for i, (t, w) in enumerate(zip(ts, wbs(ts))):
        t["pos"], t["wbs"] = float(i), w
        t["parent"] = i + 1 < len(ts) and ts[i + 1]["level"] > t["level"]
    ids = {t["id"] for t in ts}
    for t in ts:  # dependencies on deleted tasks are dropped
        t["preds"] = [p for p in (t.get("preds") or []) if p["id"] in ids]
    sched = [dict(t, uid=t["id"], constraint=t.get("cons") or "", inactive=bool((t.get("custom") or {}).get("_inactive")),
                  preds=[{"uid": p["id"], "type": p["type"], "lag": p["lag"]} for p in t["preds"]], **task_sched_extra(t, cal, resources)) for t in ts]
    schedule.schedule(sched, cal)
    for t, s in zip(ts, sched):
        t["start"], t["finish"] = s["start"], s["finish"]
    c = schedule.Cal(cal)
    for i in range(len(ts) - 1, -1, -1):  # bottom-up roll-up of % (weighted by calendar days)
        t = ts[i]
        if not t["parent"]:
            continue
        kids = [ts[k] for k in range(i + 1, block_end(ts, i)) if ts[k]["level"] == t["level"] + 1]
        kids = [k for k in kids if not (k.get("custom") or {}).get("_inactive")] or kids  # Inactive: not in the roll-up
        w = [(1 if opts["pct_mode"] == "simple" else max(1, _days(k)), k.get("pct") or 0) for k in kids if k.get("start")]
        if not w:  # no dated subtasks (e.g. Planner checklist items without dates): plain average
            w = [(1, k.get("pct") or 0) for k in kids if k.get("pct") is not None]
        t["pct"] = round(sum(a * b for a, b in w) / sum(a for a, _ in w), 1) if w else None
        t["milestone"] = False
    for t in ts:
        t["duration"] = (0 if t.get("milestone") else c.workdays(dt.date.fromisoformat(t["start"]), dt.date.fromisoformat(t["finish"]))) \
            if t.get("start") and t.get("finish") else None
    for t in ts:  # a split task's duration counts work only; its pauses are written for the Gantt (_gaps)
        parts = split_parts(t)
        if parts and t.get("duration") is not None and not t["parent"]:
            t["duration"] = max(1, t["duration"] - sum(g for _, g in parts))
            gaps = ";".join(f"{a}|{b}" for a, b in split_gaps(t, cal))
            if (t.get("custom") or {}).get("_gaps") != gaps:
                t["custom"] = {**t["custom"], "_gaps": gaps}
        elif (t.get("custom") or {}).get("_gaps"):
            t["custom"] = {k: v for k, v in t["custom"].items() if k != "_gaps"}
    if opts["parent_dur"] == "sum":
        for i in range(len(ts) - 1, -1, -1):
            if ts[i]["parent"]:
                ts[i]["duration"] = sum(ts[k]["duration"] or 0 for k in range(i + 1, block_end(ts, i)) if ts[k]["level"] == ts[i]["level"] + 1)
    return ts


def _days(t):
    if not t.get("start") or not t.get("finish"):
        return 0
    return (dt.date.fromisoformat(t["finish"]) - dt.date.fromisoformat(t["start"])).days + 1


def blank(near, milestone, today):
    d = (near or {}).get("start") or today
    return {"name": "Milestone baru" if milestone else "Tugas baru", "level": (near or {}).get("level", 0), "start": d,
            "finish": d if milestone else ((near or {}).get("finish") or d), "pct": 0.0, "status": "", "priority": "",
            "resource": "", "notes": "", "milestone": milestone, "bstart": None, "bfinish": None, "astart": None,
            "afinish": None, "preds": [], "cons": "", "cdate": None, "deadline": None, "ext_id": None, "bcost": None, "fcost": None, "acost": None,
            "work": None, "custom": {}}


def clean_timeline(b):
    """Validate the project fields of a timeline settings patch (lead, budget, resources, custom columns, work hours)."""
    out = {}
    if "lead" in b:
        out["lead"] = str(b["lead"] or "").strip()[:120]
    if "budget" in b:
        out["budget"] = None if b["budget"] in (None, "") else float(b["budget"])
        if out["budget"] is not None and out["budget"] < 0:
            raise ValueError("Anggaran tidak boleh negatif")
    if "resources" in b:
        res, seen = [], set()
        for r in b["resources"] or []:
            name = str(r.get("name") or "").strip()[:120]
            if not name or name.lower() in seen:
                continue
            seen.add(name.lower())
            rate = float(r.get("rate") or 0)
            if rate < 0:
                raise ValueError(f"Tarif {name} tidak boleh negatif")
            days = sorted({int(x) for x in r.get("days") or [] if str(x).isdigit() and 0 <= int(x) <= 6})
            off = []
            for o in r.get("off") or []:  # resource calendar: days off (leave, training)
                try:
                    off.append(dt.date.fromisoformat(str(o).strip()[:10]).isoformat())
                except ValueError:
                    raise ValueError(f"Tanggal libur {name} tidak valid: {o}")
            mx = float(r.get("max") or 100)  # MS Project Max. Units (%)
            if not 1 <= mx <= 10000:
                raise ValueError(f"Unit maksimum {name} harus 1-10000%")
            res.append({"name": name, "rate": rate, "dept": str(r.get("dept") or "").strip()[:120],
                        **({"days": days} if days else {}), **({"max": mx} if mx != 100 else {}), **({"off": sorted(set(off))[:400]} if off else {})})
        out["resources"] = res[:200]
    if "custom_cols" in b:
        cols = []
        for c in b["custom_cols"] or []:
            c = str(c or "").strip()[:60]
            if c and c not in cols:
                cols.append(c)
        if len(cols) > MAX_COLS:
            raise ValueError(f"Paling banyak {MAX_COLS} kolom kustom")
        out["custom_cols"] = cols
    if "workhours" in b:
        w = b["workhours"] or {}
        try:
            a, z = (dt.time.fromisoformat(str(w.get(k) or d).strip().zfill(5)) for k, d in (("start", "09:00"), ("end", "18:00")))
        except ValueError:
            raise ValueError("Jam kerja harus HH:MM")
        if z <= a:
            raise ValueError("Jam kerja selesai harus setelah jam mulai")
        out["workhours"] = {"start": a.strftime("%H:%M"), "end": z.strftime("%H:%M")}
    if "opts" in b:
        out["opts"] = clean_opts(b["opts"])
    if "status_date" in b:  # MS Project Status Date; empty = today
        out["status_date"] = dt.date.fromisoformat(b["status_date"]).isoformat() if b["status_date"] else None
    return out


def day_hours(tl):
    w = (tl or {}).get("workhours") or {}
    a, z = (dt.time.fromisoformat(w.get(k) or d) for k, d in (("start", "09:00"), ("end", "18:00")))
    return max(0.5, (z.hour * 60 + z.minute - a.hour * 60 - a.minute) / 60)


def est_cost(t, tl):
    """Estimated cost = fixed cost + hourly rate of each PIC that is a resource x work hours
    (work empty: duration x working hours per day), like Gantt Excel's resource costs."""
    if not clean_opts((tl or {}).get("opts"))["auto_cost"]:
        return float(t.get("fcost") or 0)
    rates = {r["name"].lower(): float(r.get("rate") or 0) for r in (tl or {}).get("resources") or []}
    names = [p.strip().lower() for p in (t.get("resource") or "").replace(";", ",").split(",") if p.strip()]
    rate = sum(rates.get(n, 0) for n in names)
    hours = t.get("work")
    if hours is None and not t.get("milestone"):
        hours = (t.get("duration") or 0) * day_hours(tl)
    return float(t.get("fcost") or 0) + rate * float(hours or 0)


def summary(ts, today, tl=None):
    """Counts, %, costs and priorities of a timeline for lists, the dashboard and the LabtechDashboard plugin."""
    ts = [t for t in ts if not (t.get("custom") or {}).get("_inactive")]  # MS Project Inactive: left out of every total
    leaves = [t for t in ts if not t.get("parent")]
    state = {"done": 0, "late": 0, "progress": 0, "planned": 0}
    for t in leaves:
        state[task_state(t, today)] += 1
    tops = [t for t in ts if t["level"] == 0 and t.get("start")]
    w = [(max(1, _days(t)), t.get("pct") or 0) for t in tops]
    starts = [t["start"] for t in ts if t.get("start")]
    ends = [t["finish"] for t in ts if t.get("finish")]
    return {"tasks": len(leaves), **state, "pct": round(sum(a * b for a, b in w) / sum(a for a, _ in w), 1) if w else None,
            "start": min(starts) if starts else None, "finish": max(ends) if ends else None,
            "ecost": sum(est_cost(t, tl) for t in leaves), "bcost": sum(float(t.get("bcost") or 0) for t in leaves),
            "acost": sum(float(t.get("acost") or 0) for t in leaves), "budget": (tl or {}).get("budget"), "lead": (tl or {}).get("lead") or "",
            "priority": {p or "-": sum(1 for t in leaves if (t.get("priority") or "") == p) for p in PRIORITIES}}


def task_state(t, today):
    if (t.get("pct") or 0) >= 100 or t.get("status") == "Completed":
        return "done"
    if t.get("finish") and t["finish"] < today:
        return "late"
    if (t.get("pct") or 0) > 0 or (t.get("start") and t["start"] <= today):
        return "progress"
    return "planned"
