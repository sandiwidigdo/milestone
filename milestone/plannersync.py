"""Sync a Milestone timeline with a Microsoft Planner plan through Microsoft Graph (standard library only).

Sign-in: device code flow with a Microsoft Entra app registration (tenant ID + client ID, "Allow public client flows"
on, delegated Graph permissions Tasks.ReadWrite and User.ReadBasic.All). One Microsoft account is connected for the
whole Milestone server (admin); its refresh token is kept in the data folder (mode 0600) and never shown.

Mapping (same as the Excel import, milestone/planner.py): bucket = top-level summary task, Planner task = level 1,
checklist item = level-2 sub-task. tasks.ext_id keeps the link: "b:<bucket id>", "t:<task id>", "c:<task id>:<item key>".
Recurring Planner tasks come in as separate tasks, as Graph lists every occurrence.
Sync is by button, never automatic: "pull" brings Planner changes into Milestone, "push" writes Milestone into Planner.
"""
import datetime as dt
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from . import config

LOGIN = "https://login.microsoftonline.com"
GRAPH = "https://graph.microsoft.com/v1.0"
SCOPE = "Tasks.ReadWrite User.ReadBasic.All offline_access"
REFRESH_FILE = os.path.join(config.DATA, "planner_refresh_token")
PRIO_IN = lambda n: "CRITICAL" if n <= 1 else "HIGH" if n <= 4 else "NORMAL" if n <= 7 else "LOW"  # noqa: E731
PRIO_OUT = {"CRITICAL": 1, "HIGH": 3, "NORMAL": 5, "LOW": 9}
_cache = {"token": None, "exp": 0}
_device = {}
_lock = threading.Lock()
http = None  # tests replace this with a fake: http(method, url, body, headers) -> (status, dict, headers)


def _http(method, url, body=None, headers=None):
    if http:
        return http(method, url, body, headers or {})
    data = None
    h = dict(headers or {})
    if body is not None:
        if h.get("Content-Type") == "application/x-www-form-urlencoded":
            data = urllib.parse.urlencode(body).encode()
        else:
            data = json.dumps(body).encode()
            h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=h)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            raw = r.read()
            return r.status, (json.loads(raw) if raw else {}), dict(r.headers)
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            j = json.loads(raw)
        except ValueError:
            j = {"error": {"message": raw.decode("utf-8", "ignore")[:300]}}
        return e.code, j, dict(e.headers or {})


def _err(j):
    e = j.get("error")
    msg = (e.get("message") if isinstance(e, dict) else j.get("error_description") or e) or "Microsoft menolak permintaan"
    return ValueError(str(msg)[:400])


# ---- settings and sign-in ----
def get(c):
    r = c.execute("select value from settings where key='planner'").fetchone()
    s = dict(r["value"]) if r else {}
    return {"tenant": s.get("tenant", ""), "client_id": s.get("client_id", ""), "connected": os.path.exists(REFRESH_FILE),
            "account": s.get("account", "")}


def save(c, b):
    s = {k: str(b.get(k) or "").strip()[:80] for k in ("tenant", "client_id")}
    old = c.execute("select value from settings where key='planner'").fetchone()
    if old:
        s["account"] = old["value"].get("account", "") if (old["value"].get("tenant"), old["value"].get("client_id")) == (s["tenant"], s["client_id"]) else ""
    c.execute("insert into settings(key, value) values ('planner', %s) on conflict (key) do update set value=excluded.value",
              (json.dumps(s),))
    return get(c)


def device_start(s):
    if not s.get("tenant") or not s.get("client_id"):
        raise ValueError("Isi Tenant ID dan Client ID aplikasi Microsoft dulu")
    st, j, _ = _http("POST", f"{LOGIN}/{s['tenant']}/oauth2/v2.0/devicecode", {"client_id": s["client_id"], "scope": SCOPE},
                     {"Content-Type": "application/x-www-form-urlencoded"})
    if st != 200:
        raise _err(j)
    _device.clear()
    _device.update(code=j["device_code"], until=time.time() + int(j.get("expires_in", 900)), tenant=s["tenant"], client_id=s["client_id"])
    return {"user_code": j["user_code"], "verification_uri": j["verification_uri"], "interval": int(j.get("interval", 5))}


def device_poll():
    d = dict(_device)
    if not d:
        raise ValueError("Mulai login Microsoft dulu")
    if time.time() > d["until"]:
        _device.clear()
        raise ValueError("Kode login kedaluwarsa; mulai lagi")
    st, j, _ = _http("POST", f"{LOGIN}/{d['tenant']}/oauth2/v2.0/token", {"grant_type": "urn:ietf:params:oauth:grant-type:device_code",
                     "client_id": d["client_id"], "device_code": d["code"]}, {"Content-Type": "application/x-www-form-urlencoded"})
    if st == 200:
        _device.clear()
        _keep(j)
        return "ok"
    if j.get("error") in ("authorization_pending", "slow_down"):
        return "pending"
    _device.clear()
    raise _err(j)


def _keep(j):
    if j.get("refresh_token"):
        fd = os.open(REFRESH_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(j["refresh_token"])
    _cache.update(token=j["access_token"], exp=time.time() + int(j.get("expires_in", 3600)) - 120)


def disconnect():
    if os.path.exists(REFRESH_FILE):
        os.remove(REFRESH_FILE)
    _cache.update(token=None, exp=0)


def token(s):
    with _lock:
        if _cache["token"] and time.time() < _cache["exp"]:
            return _cache["token"]
        if not os.path.exists(REFRESH_FILE):
            raise ValueError("Planner belum terhubung: admin perlu login Microsoft di Pengaturan > Planner")
        with open(REFRESH_FILE) as f:
            rt = f.read().strip()
        st, j, _ = _http("POST", f"{LOGIN}/{s['tenant']}/oauth2/v2.0/token", {"grant_type": "refresh_token", "client_id": s["client_id"],
                         "refresh_token": rt, "scope": SCOPE}, {"Content-Type": "application/x-www-form-urlencoded"})
        if st != 200:
            raise _err(j)
        _keep(j)
        return _cache["token"]


class Graph:
    def __init__(self, tok):
        self.tok = tok

    def call(self, method, path, body=None, etag=None, prefer=None):
        h = {"Authorization": f"Bearer {self.tok}"}
        if etag:
            h["If-Match"] = etag
        if prefer:
            h["Prefer"] = prefer
        url = path if path.startswith("http") else GRAPH + path
        for attempt in range(4):
            st, j, hd = _http(method, url, body, h)
            if st == 429 or st >= 500:
                time.sleep(min(10, int(hd.get("Retry-After", 2 ** attempt))))
                continue
            if st >= 400:
                raise _err(j)
            return j
        raise ValueError("Microsoft Graph sibuk; coba lagi nanti")

    def all(self, path):
        out, url = [], path
        while url:
            j = self.call("GET", url)
            out += j.get("value", [])
            url = j.get("@odata.nextLink")
        return out


def plan_id(text):
    """Plan ID from a Planner URL or the ID itself."""
    t = (text or "").strip()
    if "/plan/" in t:
        t = t.split("/plan/", 1)[1].split("/")[0].split("?")[0]
    if not t or not all(ch.isalnum() or ch in "-_" for ch in t) or len(t) > 64:
        raise ValueError("Isi link plan Planner atau Plan ID")
    return t


def _day(iso):
    """Planner keeps a date as local midnight in UTC; +12 h gives the local day for any time zone within 12 h."""
    if not iso:
        return None
    return (dt.datetime.fromisoformat(iso.replace("Z", "+00:00")) + dt.timedelta(hours=12)).date().isoformat()


def _iso(day):
    return f"{day}T12:00:00Z" if day else None


def read_plan(g, pid):
    """Planner plan -> backup project dict with ext_id on every task (one Graph batch per 20 task details)."""
    p = g.call("GET", f"/planner/plans/{pid}")
    buckets = g.all(f"/planner/plans/{pid}/buckets")
    tasks = g.all(f"/planner/plans/{pid}/tasks")
    details, users = {}, {}
    for i in range(0, len(tasks), 20):
        reqs = [{"id": t["id"], "method": "GET", "url": f"/planner/tasks/{t['id']}/details"} for t in tasks[i:i + 20]]
        for r in g.call("POST", "/$batch", {"requests": reqs}).get("responses", []):
            if r.get("status") == 200:
                details[r["id"]] = r.get("body") or {}
    for uid_ in {a for t in tasks for a in (t.get("assignments") or {})}:
        try:
            users[uid_] = g.call("GET", f"/users/{uid_}?$select=displayName").get("displayName") or ""
        except ValueError:
            users[uid_] = ""  # former member or no permission
    order = sorted(buckets, key=lambda b: b.get("orderHint") or "", reverse=True)
    out, n = [], 0

    def add(**f):
        nonlocal n
        n += 1
        out.append({"uid": str(n), "preds": [], **f})
    for b in order + [None]:
        known = {x["id"] for x in buckets}
        items = [t for t in tasks if (t.get("bucketId") == b["id"] if b else t.get("bucketId") not in known)]
        if not items:
            continue
        if b:
            add(name=b["name"][:300], level=0, ext_id=f"b:{b['id']}")
        lvl = 1 if b else 0
        for t in sorted(items, key=lambda t: t.get("orderHint") or ""):
            start, due = _day(t.get("startDateTime")), _day(t.get("dueDateTime"))
            pct = int(t.get("percentComplete") or 0)
            d = details.get(t["id"], {})
            who = [users.get(a, "") for a in (t.get("assignments") or {})]
            add(name=(t.get("title") or "(tanpa nama)")[:300], level=lvl, start=start or due, finish=due or start, pct=pct,
                astart=(start or due) if pct else None, afinish=_day(t.get("completedDateTime")) if pct >= 100 else None,
                priority=PRIO_IN(int(t.get("priority") if t.get("priority") is not None else 5)),
                resource=", ".join(w for w in who if w)[:300], notes=(d.get("description") or "")[:4000], ext_id=f"t:{t['id']}")
            for key, it in sorted((d.get("checklist") or {}).items(), key=lambda kv: kv[1].get("orderHint") or "", reverse=True):
                add(name=(it.get("title") or "")[:300] or "(item)", level=lvl + 1, start=start or due, finish=due or start,
                    pct=100 if it.get("isChecked") else 0, ext_id=f"c:{t['id']}:{key}")
    return {"name": (p.get("title") or "Planner")[:200], "currency": "Rp", "planner_plan": pid,
            "resources": [{"name": x} for x in sorted({v for v in users.values() if v})], "tasks": out}


FIELDS = ("name", "start", "finish", "pct", "priority", "resource", "notes")


def merge(ts, src):
    """Apply a read_plan() result to the timeline tasks ts (list of dicts, in order) by ext_id.
    Returns (patches {task id: fields}, new [(index to insert after, task dict)], gone [ids no longer in Planner])."""
    by = {t.get("ext_id"): t for t in ts if t.get("ext_id")}
    patches, new = {}, []
    seen = set()
    last = {}  # ext_id of a bucket/task -> index in ts of its last descendant (for inserting new items)
    for i, t in enumerate(ts):
        for a in range(i, -1, -1):  # each ancestor's last descendant moves to i
            if ts[a]["level"] < t["level"] or a == i:
                if ts[a].get("ext_id"):
                    last[ts[a]["ext_id"]] = i
                if ts[a]["level"] == 0:
                    break
    parent_ext = []
    for s in src["tasks"]:
        parent_ext = parent_ext[:s["level"]] + [s["ext_id"]]
        seen.add(s["ext_id"])
        cur = by.get(s["ext_id"])
        if cur:
            f = {k: s.get(k) for k in FIELDS if k in s and s.get(k) != cur.get(k) and not (k in ("start", "finish") and cur.get("parent"))}
            if f:
                patches[cur["id"]] = f
        else:
            anchor = next((last[e] for e in reversed(parent_ext[:-1]) if e in last), len(ts) - 1)
            new.append((anchor, s))
    gone = [t["id"] for t in ts if t.get("ext_id") and t["ext_id"] not in seen]
    return patches, new, gone


def push(g, pid, ts):
    """Write the timeline tasks into the plan. Returns ({task id: new ext_id}, counts)."""
    plan_tasks = {t["id"]: t for t in g.all(f"/planner/plans/{pid}/tasks")}
    buckets = {b["id"]: b for b in g.all(f"/planner/plans/{pid}/buckets")}
    links, n = {}, {"bucket": 0, "new": 0, "updated": 0, "checklist": 0}
    bucket = None
    default_bucket = None
    i = 0
    while i < len(ts):
        t = ts[i]
        kids = []
        j = i + 1
        while j < len(ts) and ts[j]["level"] > t["level"]:
            kids.append(ts[j])
            j += 1
        if t["level"] == 0 and kids:  # bucket
            bid = (t.get("ext_id") or "")[2:] if (t.get("ext_id") or "").startswith("b:") else ""
            if bid not in buckets:
                b = g.call("POST", "/planner/buckets", {"name": t["name"][:255], "planId": pid, "orderHint": " !"})
                buckets[b["id"]] = b
                bid = b["id"]
                links[t["id"]] = f"b:{bid}"
                n["bucket"] += 1
            elif buckets[bid]["name"] != t["name"][:255]:
                g.call("PATCH", f"/planner/buckets/{bid}", {"name": t["name"][:255]}, etag=buckets[bid].get("@odata.etag"))
            bucket = bid
            i += 1
            continue
        if t["level"] >= 2:
            i += 1
            continue
        if t["level"] == 0:
            if not default_bucket:
                default_bucket = next((b["id"] for b in buckets.values() if b["name"] == "Milestone"), None) or \
                    g.call("POST", "/planner/buckets", {"name": "Milestone", "planId": pid, "orderHint": " !"})["id"]
            bid = default_bucket
        else:
            bid = bucket or default_bucket
        body = {"title": t["name"][:255], "startDateTime": _iso(t.get("start")), "dueDateTime": _iso(t.get("finish")),
                "percentComplete": 100 if (t.get("pct") or 0) >= 100 else 50 if (t.get("pct") or 0) > 0 else 0,
                "priority": PRIO_OUT.get(t.get("priority") or "NORMAL", 5)}
        tid = (t.get("ext_id") or "")[2:] if (t.get("ext_id") or "").startswith("t:") else ""
        if tid not in plan_tasks:
            made = g.call("POST", "/planner/tasks", {"planId": pid, "bucketId": bid, **body})
            tid = made["id"]
            links[t["id"]] = f"t:{tid}"
            n["new"] += 1
        else:
            cur = plan_tasks[tid]
            diff = {k: v for k, v in body.items() if (_day(cur.get(k)) if k.endswith("DateTime") else cur.get(k)) != (_day(v) if k.endswith("DateTime") else v)}
            if cur.get("bucketId") != bid and bid:
                diff["bucketId"] = bid
            if diff:
                g.call("PATCH", f"/planner/tasks/{tid}", diff, etag=cur.get("@odata.etag"))
                n["updated"] += 1
        # description and checklist (level-2 children)
        d = g.call("GET", f"/planner/tasks/{tid}/details")
        cl = dict(d.get("checklist") or {})
        want, patch = {}, {}
        for k in [k for k in kids if k["level"] == t["level"] + 1][:20]:  # Planner allows 20 checklist items
            ext = k.get("ext_id") or ""
            key = ext.split(":", 2)[2] if ext.startswith(f"c:{tid}:") else str(uuid.uuid4())
            if not ext.startswith(f"c:{tid}:"):
                links[k["id"]] = f"c:{tid}:{key}"
            want[key] = True
            item = {"@odata.type": "#microsoft.graph.plannerChecklistItem", "title": k["name"][:100], "isChecked": (k.get("pct") or 0) >= 100}
            old = cl.get(key)
            if not old or old.get("title") != item["title"] or bool(old.get("isChecked")) != item["isChecked"]:
                patch[key] = item
        for key in cl:
            if key not in want:
                patch[key] = None
        body_d = {}
        if patch:
            body_d["checklist"] = patch
            n["checklist"] += 1
        if (t.get("notes") or "") != (d.get("description") or ""):
            body_d["description"] = t.get("notes") or ""
        if body_d:
            g.call("PATCH", f"/planner/tasks/{tid}/details", body_d, etag=d.get("@odata.etag"))
        i = j if t["level"] == 1 else i + 1
    return links, n
