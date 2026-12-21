"""Milestone: shared project timelines that many accounts edit together.

Every change is one small request on one task (or one move), checked against the task's version, applied under a
short per-timeline database lock, rescheduled, and announced to every open browser through PostgreSQL NOTIFY and
WebSockets. Browsers then fetch only the rows changed since their last revision.
Roles per timeline: owner (members, settings), editor (tasks), viewer (read). Admins manage accounts.
"""
import asyncio
import datetime as dt
import decimal
import html
import json
import os
import re
import threading
import time
from contextlib import asynccontextmanager

import psycopg
from fastapi import Depends, FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from psycopg.types.json import Jsonb

from . import auth, config, db, mailer, msproject, oauth, plan, planner, plannersync, schedule

STATIC = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
COOKIE = "ms_session"
COLS = ("pos", "level", "name", "start", "finish", "pct", "status", "priority", "resource", "notes", "milestone", "bstart",
        "bfinish", "astart", "afinish", "preds", "cons", "cdate", "bcost", "fcost", "acost", "wbs", "parent", "duration", "work", "custom", "deadline", "ext_id")
JSONCOLS = ("preds", "custom")
ROLES = ("owner", "editor", "viewer")
THEMES = ("", "blue", "teal", "green", "amber", "rose", "purple", "slate")  # Planner plan backgrounds (colour themes)
PREFS = {"digest": True, "mention": True, "assign": True}  # Planner Settings > Notifications
GOAL_STATUS = ("", "On track", "At risk", "Behind", "Done")  # Planner Goals status
MAX_FILE = 10 * 1024 * 1024  # task attachments: 10 MB each
FILES = os.path.join(config.DATA, "files")
REACTIONS = ("👍", "❤️", "😆", "😮", "😢", "😡")
limiter = auth.RateLimit()


class Conflict(Exception):
    def __init__(self, task):
        self.task = task


# ---- realtime hub: browsers per timeline in this worker; NOTIFY reaches every worker ------------------------------
class Hub:
    def __init__(self):
        self.rooms, self.lock = {}, threading.Lock()

    def join(self, tid, ws):
        with self.lock:
            self.rooms.setdefault(tid, {})[ws] = asyncio.get_running_loop()

    def leave(self, tid, ws):
        with self.lock:
            self.rooms.get(tid, {}).pop(ws, None)

    async def send(self, tid, msg):
        """Each socket is written on its own event loop (one loop in production; tests may run several)."""
        with self.lock:
            targets = list(self.rooms.get(tid, {}).items())
        here = asyncio.get_running_loop()
        for ws, loop in targets:
            try:
                if loop is here:
                    await ws.send_text(msg)
                else:
                    asyncio.run_coroutine_threadsafe(ws.send_text(msg), loop)
            except Exception:  # a closed socket is cleaned up by its own handler
                pass


hub = Hub()


async def listen(url):
    """LISTEN milestone; payload "tid|json" is relayed to the browsers of that timeline."""
    while True:
        try:
            conn = await psycopg.AsyncConnection.connect(url, autocommit=True)
            async with conn:
                await conn.execute("LISTEN milestone")
                async for n in conn.notifies():
                    tid, _, body = n.payload.partition("|")
                    await hub.send(int(tid), body)
        except asyncio.CancelledError:
            raise
        except Exception:
            await asyncio.sleep(2)


def notify(c, tid, msg):
    c.execute("select pg_notify('milestone', %s)", (f"{tid}|{json.dumps(msg)}",))


async def mail_loop():
    """Every 10 minutes: send today's reminder digests when it is past the set hour (once per person per day)."""
    while True:
        await asyncio.sleep(600)
        try:
            await asyncio.to_thread(mailer.run, db.pool)
        except Exception as e:  # SMTP down or wrong settings: try again later
            print("reminder email:", e, flush=True)


@asynccontextmanager
async def lifespan(app):
    db.open_pool(app.state.db_url)
    task = asyncio.create_task(listen(app.state.db_url))
    mail = asyncio.create_task(mail_loop())
    yield
    task.cancel()
    mail.cancel()
    db.close_pool()


def mentioned(c, tid, body):
    """Members of the timeline named in a chat message as @username or @first-name (case-insensitive)."""
    tags = {m.lower() for m in re.findall(r"(?:^|\s)@([\w.-]+)", body)}
    if not tags:
        return []
    rows = c.execute("select u.id, u.username, u.name, u.email, u.prefs from members m join users u on u.id=m.user_id where m.timeline_id=%s and u.active",
                     (tid,)).fetchall()
    return [r for r in rows if r["username"].lower() in tags or (r["name"] and r["name"].split()[0].lower() in tags)]


def mention_mail(c, tid, task_id, u, body):
    """Planner @mention: e-mail every mentioned member who has an address, when outgoing e-mail is set up. Best effort:
    the chat message is saved even when sending fails; mail goes out on a background thread. Returns the number queued."""
    people = [p for p in mentioned(c, tid, body) if p["email"] and p["id"] != u["id"] and (p["prefs"] or {}).get("mention", True)]
    s = mailer.get(c) if people else {}
    if not people or not s.get("host") or not s.get("sender"):
        return 0
    t = c.execute("select t.name, l.name tl from tasks t join timelines l on l.id=t.timeline_id where t.id=%s", (task_id,)).fetchone()
    who, link = u.get("name") or u["username"], (s.get("base_url") or "").rstrip("/") + f"/#/t/{tid}"
    text = f"{who} menyebut Anda di tugas \"{t['name']}\" ({t['tl']}):\n\n{body}\n\n{link}"
    html_body = f"<p>{html.escape(who)} menyebut Anda di tugas <b>{html.escape(t['name'])}</b> ({html.escape(t['tl'])}):</p><blockquote>{html.escape(body)}</blockquote><p><a href=\"{html.escape(link)}\">{html.escape(link)}</a></p>"
    def go():
        for p in people:
            try:
                mailer.send(s, p["email"], f"{who} menyebut Anda: {t['name']}", text, html_body)
            except Exception:  # noqa: BLE001 - mail is a courtesy; the comment is already saved
                pass
    threading.Thread(target=go, daemon=True).start()
    return len(people)


def assign_mail(c, tid, task_id, before, u):
    """Planner "someone assigns a task to me": e-mail members newly named in the task's PIC field (pref "assign")."""
    t = c.execute("select t.name, t.resource, l.name tl from tasks t join timelines l on l.id=t.timeline_id where t.id=%s", (task_id,)).fetchone()
    now = {x.strip().lower() for x in re.sub(r"\[.*?\]", "", t["resource"] or "").replace(";", ",").split(",") if x.strip()}
    new = now - {x.strip().lower() for x in re.sub(r"\[.*?\]", "", before or "").replace(";", ",").split(",") if x.strip()}
    if not new:
        return 0
    s = mailer.get(c)
    if not s.get("host") or not s.get("sender"):
        return 0
    rows = c.execute("select u.id, u.username, u.name, u.email, u.prefs from members m join users u on u.id=m.user_id where m.timeline_id=%s and u.active", (tid,)).fetchall()
    people = [r for r in rows if r["email"] and r["id"] != u["id"] and (r["prefs"] or {}).get("assign", True)
              and {r["username"].lower(), (r["name"] or "").lower(), r["email"].lower(), r["email"].split("@")[0].lower()} & new]
    who, link = u.get("name") or u["username"], (s.get("base_url") or "").rstrip("/") + f"/#/t/{tid}"
    text = f"{who} menugaskan tugas \"{t['name']}\" ({t['tl']}) kepada Anda.\n\n{link}"
    body = f"<p>{html.escape(who)} menugaskan tugas <b>{html.escape(t['name'])}</b> ({html.escape(t['tl'])}) kepada Anda.</p><p><a href=\"{html.escape(link)}\">{html.escape(link)}</a></p>"

    def go():
        for p in people:
            try:
                mailer.send(s, p["email"], f"Tugas baru untuk Anda: {t['name']}", text, body)
            except Exception:  # noqa: BLE001 - courtesy mail
                pass
    if people:
        threading.Thread(target=go, daemon=True).start()
    return len(people)


def clean_goal(b, ids):
    name = str(b.get("name") or "").strip()[:200]
    if not name:
        raise ValueError("Nama goal wajib diisi")
    if (b.get("status") or "") not in GOAL_STATUS:
        raise ValueError("Status goal tidak dikenal")
    target = dt.date.fromisoformat(b["target"]).isoformat() if b.get("target") else None
    tasks = sorted({int(i) for i in b.get("tasks") or [] if int(i) in ids})
    return name, str(b.get("notes") or "")[:4000], b.get("status") or "", target, tasks


def goal_rows(c, tid):
    """Goals of a timeline with progress = average % complete of the linked tasks that still exist."""
    pct = {t["id"]: t.get("pct") or 0 for t in load_tasks(c, tid)}
    out = []
    for g in c.execute("select * from goals where timeline_id=%s order by id", (tid,)).fetchall():
        g = row(g)
        g["tasks"] = [i for i in g["tasks"] if i in pct]
        g["progress"] = round(sum(pct[i] for i in g["tasks"]) / len(g["tasks"]), 1) if g["tasks"] else None
        out.append(g)
    return out


def create_app(db_url=None):
    app = FastAPI(title="Milestone", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.db_url = db_url or config.DATABASE_URL
    app.state.key = config.secret_key()
    routes(app)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app


# ---- helpers ------------------------------------------------------------------------------------------------------
def jsonable(v):
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


def row(r):
    return {k: jsonable(v) for k, v in r.items()} if r else None


def today():
    return dt.date.today().isoformat()


def current_user(request: Request):
    got = auth.verify(request.cookies.get(COOKIE, ""), request.app.state.key)
    if not got:
        raise HTTPException(401, "Silakan login")
    with db.pool.connection() as c:
        u = c.execute("select id, username, name, email, is_admin, active, pw from users where id=%s", (got[0],)).fetchone()
    if not u or not u["active"] or auth.stamp_of(u["pw"]) != got[1]:
        raise HTTPException(401, "Silakan login")
    u.pop("pw")
    return u


def write_guard(request: Request):
    """Mutating requests must carry the X-Milestone header (a cross-site form cannot set it)."""
    if request.headers.get("x-milestone") != "1":
        raise HTTPException(403, "Permintaan ditolak")


def role_of(c, tid, u):
    if u["is_admin"]:
        return "owner"
    r = c.execute("select role from members where timeline_id=%s and user_id=%s", (tid, u["id"])).fetchone()
    return r["role"] if r else None


def need(c, tid, u, level):
    r = role_of(c, tid, u)
    if not r or ROLES.index(r) > ROLES.index(level):
        raise HTTPException(404 if not r else 403, "Timeline tidak ditemukan" if not r else "Tidak punya hak untuk ini")
    return r


def load_tasks(c, tid):
    return [row(r) for r in c.execute("select * from tasks where timeline_id=%s and not deleted order by pos, id", (tid,))]


def snap(t):
    return tuple(json.dumps(t.get(k), sort_keys=True, default=str) for k in COLS)


def mutate(c, tid, u, fn, action, detail=None):
    """Run fn(tasks, timeline) under the timeline lock, reschedule, write changed rows, announce; returns fn's result."""
    c.execute("select pg_advisory_xact_lock(%s)", (tid,))
    tl = row(c.execute("select * from timelines where id=%s", (tid,)).fetchone())
    if not tl or tl["archived"]:
        raise HTTPException(404, "Timeline tidak ditemukan")
    ts = load_tasks(c, tid)
    before = {t["id"]: snap(t) for t in ts}
    result = fn(ts, tl)
    try:
        plan.derive(ts, tl["calendar"], tl.get("opts"), tl.get("resources"))
    except ValueError as e:
        raise HTTPException(400, str(e))
    rev = tl["rev"] + 1
    now_ids = {t["id"] for t in ts}
    changed = 0
    for t in ts:
        if snap(t) != before.get(t["id"]):
            vals = [Jsonb(t.get(k) or ({} if k == "custom" else [])) if k in JSONCOLS else t.get(k) for k in COLS]
            c.execute(f"update tasks set {', '.join(k + '=%s' for k in COLS)}, version=version+1, rev=%s, updated_by=%s, updated_at=now() where id=%s",
                      (*vals, rev, u["id"], t["id"]))
            changed += 1
    gone = [i for i in before if i not in now_ids]
    if gone:
        c.execute("update tasks set deleted=true, version=version+1, rev=%s, updated_by=%s, updated_at=now() where id = any(%s)", (rev, u["id"], gone))
    if changed or gone or action in ("settings",):
        c.execute("update timelines set rev=%s where id=%s", (rev, tid))
        c.execute("insert into audit(timeline_id, task_id, user_id, action, detail) values (%s,%s,%s,%s,%s)",
                  (tid, (detail or {}).get("task"), u["id"], action, Jsonb(detail or {})))
        msg = {"type": "rev", "rev": rev, "prev": tl["rev"], "by": u["name"] or u["username"], "action": action}
        rows = [row(r) for r in c.execute("select * from tasks where timeline_id=%s and rev=%s", (tid, rev))]
        if len(json.dumps(rows)) < 6500:  # NOTIFY payloads are limited to 8000 bytes; bigger changes are fetched
            msg["tasks"] = rows
        notify(c, tid, msg)
    return result


def find(ts, task_id):
    for i, t in enumerate(ts):
        if t["id"] == task_id:
            return i
    raise HTTPException(404, "Tugas tidak ditemukan (mungkin sudah dihapus orang lain)")


def admin_only(u):
    if not u["is_admin"]:
        raise HTTPException(403, "Hanya admin")


def clean_email(v):
    v = str(v or "").strip()[:200]
    if v and ("@" not in v or " " in v or "." not in v.split("@")[-1]):
        raise HTTPException(400, "Alamat email tidak valid")
    return v


def bad(e):
    return HTTPException(400, str(e))


# ---- routes -------------------------------------------------------------------------------------------------------
def routes(app):
    @app.exception_handler(Conflict)
    async def conflict(_request, e):
        return JSONResponse({"error": "Tugas ini baru saja diubah orang lain. Isi terbaru ditampilkan.", "task": e.task}, 409)

    @app.exception_handler(HTTPException)
    async def http_error(_request, e):
        return JSONResponse({"error": e.detail}, e.status_code)

    @app.middleware("http")
    async def headers(request, call_next):
        resp = await call_next(request)
        resp.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'self'"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Cache-Control"] = "no-store" if request.url.path.startswith("/api") else "no-cache"
        return resp

    @app.get("/")
    def index():
        return FileResponse(os.path.join(STATIC, "index.html"))

    # accounts
    @app.post("/api/login", dependencies=[Depends(write_guard)])
    async def login(request: Request, response: Response):
        b = await request.json()
        key = (request.client.host if request.client else "?") + "|" + str(b.get("username", "")).lower()
        if limiter.blocked(key):
            raise HTTPException(429, "Terlalu banyak percobaan. Coba lagi beberapa menit lagi.")
        with db.pool.connection() as c:
            u = c.execute("select * from users where lower(username)=lower(%s) and active", (str(b.get("username", "")),)).fetchone()
        if not u or not auth.check_pw(str(b.get("password", "")), u["pw"]):
            limiter.fail(key)
            raise HTTPException(401, "Username atau password salah")
        limiter.clear(key)
        response.set_cookie(COOKIE, auth.sign(u["id"], request.app.state.key, config.SESSION_HOURS, auth.stamp_of(u["pw"])),
                            httponly=True, samesite="strict", secure=config.SECURE_COOKIE, max_age=config.SESSION_HOURS * 3600)
        return {"ok": True}

    @app.post("/api/logout", dependencies=[Depends(write_guard)])
    def logout(response: Response):
        response.delete_cookie(COOKIE)
        return {"ok": True}

    @app.get("/api/me")
    def me(u=Depends(current_user)):
        return u

    @app.post("/api/me/password", dependencies=[Depends(write_guard)])
    async def my_password(request: Request, u=Depends(current_user)):
        b = await request.json()
        with db.pool.connection() as c:
            cur = c.execute("select pw from users where id=%s", (u["id"],)).fetchone()
            if not auth.check_pw(str(b.get("old", "")), cur["pw"]):
                raise HTTPException(400, "Password lama salah")
            try:
                c.execute("update users set pw=%s where id=%s", (auth.hash_pw(str(b.get("new", ""))), u["id"]))
            except ValueError as e:
                raise bad(e)
        return {"ok": True, "note": "Login ulang dengan password baru"}

    @app.get("/api/users")
    def users(q: str = "", u=Depends(current_user)):
        """Search accounts to share a timeline with (username and name only)."""
        with db.pool.connection() as c:
            rs = c.execute("select id, username, name, email, is_admin, active from users where (username ilike %s or name ilike %s)"
                           + ("" if u["is_admin"] else " and active") + " order by username limit 50", (f"%{q}%", f"%{q}%")).fetchall()
        return rs if u["is_admin"] else [{"id": r["id"], "username": r["username"], "name": r["name"]} for r in rs]

    @app.post("/api/users", dependencies=[Depends(write_guard)])
    async def add_user(request: Request, u=Depends(current_user)):
        if not u["is_admin"]:
            raise HTTPException(403, "Hanya admin")
        b = await request.json()
        name = str(b.get("username", "")).strip().lower()
        if not name or not name.replace(".", "").replace("_", "").replace("-", "").isalnum() or len(name) > 60:
            raise HTTPException(400, "Username hanya huruf, angka, titik, - dan _")
        try:
            h = auth.hash_pw(str(b.get("password", "")))
        except ValueError as e:
            raise bad(e)
        with db.pool.connection() as c:
            try:
                r = c.execute("insert into users(username, name, pw, is_admin, email) values (%s,%s,%s,%s,%s) returning id",
                              (name, str(b.get("name", "")).strip()[:120], h, bool(b.get("is_admin")), clean_email(b.get("email")))).fetchone()
            except psycopg.errors.UniqueViolation:
                raise HTTPException(400, "Username sudah dipakai")
        return {"ok": True, "id": r["id"]}

    @app.patch("/api/users/{uid}", dependencies=[Depends(write_guard)])
    async def edit_user(uid: int, request: Request, u=Depends(current_user)):
        if not u["is_admin"]:
            raise HTTPException(403, "Hanya admin")
        b = await request.json()
        with db.pool.connection() as c:
            if "active" in b:
                if uid == u["id"] and not b["active"]:
                    raise HTTPException(400, "Tidak bisa menonaktifkan akun sendiri")
                c.execute("update users set active=%s where id=%s", (bool(b["active"]), uid))
            if b.get("password"):
                try:
                    c.execute("update users set pw=%s where id=%s", (auth.hash_pw(str(b["password"])), uid))
                except ValueError as e:
                    raise bad(e)
            if "name" in b:
                c.execute("update users set name=%s where id=%s", (str(b["name"]).strip()[:120], uid))
            if "email" in b:
                c.execute("update users set email=%s where id=%s", (clean_email(b["email"]), uid))
        return {"ok": True}

    @app.put("/api/me/email", dependencies=[Depends(write_guard)])
    async def my_email(request: Request, u=Depends(current_user)):
        b = await request.json()
        with db.pool.connection() as c:
            c.execute("update users set email=%s where id=%s", (clean_email(b.get("email")), u["id"]))
        return {"ok": True}

    # email reminders (admin)
    @app.get("/api/settings/email")
    def email_settings(u=Depends(current_user)):
        admin_only(u)
        with db.pool.connection() as c:
            return mailer.get(c)

    @app.put("/api/settings/email", dependencies=[Depends(write_guard)])
    async def save_email_settings(request: Request, u=Depends(current_user)):
        admin_only(u)
        b = await request.json()
        with db.pool.connection() as c:
            try:
                return mailer.save(c, b)
            except (ValueError, TypeError) as e:
                raise bad(e)

    @app.post("/api/settings/email/test", dependencies=[Depends(write_guard)])
    async def email_test(request: Request, u=Depends(current_user)):
        admin_only(u)
        to = clean_email((await request.json()).get("to")) or u.get("email")
        if not to:
            raise HTTPException(400, "Isi alamat tujuan tes")
        try:
            with db.pool.connection() as c:
                await asyncio.to_thread(mailer.test, c, to)
        except Exception as e:  # show the SMTP error to the admin
            raise HTTPException(400, f"Gagal kirim: {e}")
        return {"ok": True, "to": to}

    @app.post("/api/settings/email/oauth/start", dependencies=[Depends(write_guard)])
    async def oauth_start(request: Request, u=Depends(current_user)):
        admin_only(u)
        b = await request.json()
        with db.pool.connection() as c:
            try:
                s = mailer.save(c, b)
                return await asyncio.to_thread(oauth.device_start, s)
            except Exception as e:  # show Microsoft's error to the admin
                raise bad(e)

    @app.post("/api/settings/email/oauth/poll", dependencies=[Depends(write_guard)])
    async def oauth_poll(u=Depends(current_user)):
        admin_only(u)
        try:
            return {"status": await asyncio.to_thread(oauth.device_poll)}
        except Exception as e:
            raise bad(e)

    @app.post("/api/settings/email/oauth/disconnect", dependencies=[Depends(write_guard)])
    async def oauth_disconnect(u=Depends(current_user)):
        admin_only(u)
        oauth.disconnect()
        return {"ok": True}

    @app.post("/api/settings/email/run", dependencies=[Depends(write_guard)])
    async def email_run(u=Depends(current_user)):
        admin_only(u)
        try:
            n = await asyncio.to_thread(mailer.run, db.pool, None, True)
        except Exception as e:  # show the SMTP error to the admin
            raise HTTPException(400, f"Gagal kirim: {e}")
        return {"ok": True, "sent": n}

    # timelines
    @app.get("/api/timelines")
    def timelines(u=Depends(current_user)):
        with db.pool.connection() as c:
            q = ("select t.*, 'owner' as role from timelines t where not archived order by name" if u["is_admin"] else
                 "select t.*, m.role from timelines t join members m on m.timeline_id=t.id and m.user_id=%s where not archived order by name")
            tls = [row(r) for r in c.execute(q, () if u["is_admin"] else (u["id"],)) if not (r["opts"] or {}).get("private")]  # private tasks: My tasks only
            for t in tls:
                t["summary"] = plan.summary(load_tasks(c, t["id"]), today(), t)
                names = [r["n"] for r in c.execute("select coalesce(nullif(u.name, ''), u.username) n from members m join users u on u.id=m.user_id"
                                                   " where m.timeline_id=%s order by n", (t["id"],))]
                t["members"], t["member_names"] = len(names), names
        return {"timelines": tls, "today": today()}

    @app.get("/api/mytasks")
    def my_tasks(u=Depends(current_user)):
        """Planner "My tasks" > Assigned to me: tasks (completed ones too) whose PIC names this user (username, name or email), in every
        timeline the user can open. "My day" is the subset due today or late, filtered in the browser."""
        with db.pool.connection() as c:
            me = c.execute("select username, name, email from users where id=%s", (u["id"],)).fetchone()
            keys = {str(x).strip().lower() for x in (me["username"], me["name"], me.get("email"), (me.get("email") or "").split("@")[0]) if x and str(x).strip()}
            q = ("select id, name, opts, created_by from timelines where not archived" if u["is_admin"] else
                 "select t.id, t.name, t.opts, t.created_by from timelines t join members m on m.timeline_id=t.id and m.user_id=%s where not archived")
            mine = {r["task_id"] for r in c.execute("select task_id from myday where user_id=%s and day=%s", (u["id"], today())).fetchall()}
            out = []
            for tl in c.execute(q, () if u["is_admin"] else (u["id"],)).fetchall():
                private = bool((tl["opts"] or {}).get("private"))
                if private and tl["created_by"] != u["id"]:
                    continue
                for t in load_tasks(c, tl["id"]):
                    names = {p.strip().lower() for p in (t.get("resource") or "").replace(";", ",").split(",") if p.strip()}
                    if t.get("parent") or (t.get("custom") or {}).get("_inactive") or not (names & keys or t["id"] in mine or private):
                        continue
                    out.append({"timeline_id": tl["id"], "timeline": tl["name"], "id": t["id"], "wbs": t["wbs"], "name": t["name"],
                                "start": t["start"], "finish": t["finish"], "pct": t.get("pct"), "priority": t.get("priority") or "",
                                "state": plan.task_state(t, today()), "myday": t["id"] in mine, "assigned": bool(names & keys), "private": private})
        out.sort(key=lambda x: (x["state"] == "done", x["finish"] or "9999", x["timeline"]))
        return {"tasks": out, "today": today()}

    # Planner Goals: outcomes of a plan, each linked to the tasks that deliver it
    @app.get("/api/timelines/{tid}/goals")
    def goals(tid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            return goal_rows(c, tid)

    @app.post("/api/timelines/{tid}/goals", dependencies=[Depends(write_guard)])
    async def add_goal(tid: int, request: Request, u=Depends(current_user)):
        b = await request.json()
        with db.pool.connection() as c:
            need(c, tid, u, "editor")
            try:
                v = clean_goal(b, {t["id"] for t in load_tasks(c, tid)})
            except (ValueError, TypeError) as e:
                raise bad(e)
            gid = c.execute("insert into goals(timeline_id, name, notes, status, target, tasks, created_by) values (%s,%s,%s,%s,%s,%s,%s) returning id",
                            (tid, *v[:4], Jsonb(v[4]), u["id"])).fetchone()["id"]
            c.execute("insert into audit(timeline_id, user_id, action, detail) values (%s,%s,'goal',%s)", (tid, u["id"], Jsonb({"add": v[0]})))
            notify(c, tid, {"type": "goals"})
        return {"ok": True, "id": gid}

    @app.patch("/api/timelines/{tid}/goals/{gid}", dependencies=[Depends(write_guard)])
    async def edit_goal(tid: int, gid: int, request: Request, u=Depends(current_user)):
        b = await request.json()
        with db.pool.connection() as c:
            need(c, tid, u, "editor")
            try:
                v = clean_goal(b, {t["id"] for t in load_tasks(c, tid)})
            except (ValueError, TypeError) as e:
                raise bad(e)
            if not c.execute("update goals set name=%s, notes=%s, status=%s, target=%s, tasks=%s where id=%s and timeline_id=%s",
                             (*v[:4], Jsonb(v[4]), gid, tid)).rowcount:
                raise HTTPException(404, "Goal tidak ditemukan")
            notify(c, tid, {"type": "goals"})
        return {"ok": True}

    @app.delete("/api/timelines/{tid}/goals/{gid}", dependencies=[Depends(write_guard)])
    def del_goal(tid: int, gid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "editor")
            n = c.execute("delete from goals where id=%s and timeline_id=%s", (gid, tid)).rowcount
            if n:
                c.execute("insert into audit(timeline_id, user_id, action, detail) values (%s,%s,'goal',%s)", (tid, u["id"], Jsonb({"delete": gid})))
                notify(c, tid, {"type": "goals"})
        return {"ok": bool(n)}

    # Portfolios (Planner: Create a portfolio): a personal group of timelines with a roll-up of their progress
    @app.get("/api/portfolios")
    def portfolios(u=Depends(current_user)):
        with db.pool.connection() as c:
            return [row(r) for r in c.execute("select id, name, timelines from portfolios where owner=%s order by name", (u["id"],))]

    def _portfolio_body(b):
        name = str(b.get("name") or "").strip()[:120]
        if not name:
            raise bad(ValueError("Nama portofolio wajib diisi"))
        return name, Jsonb(sorted({int(i) for i in b.get("timelines") or []})[:200])

    @app.post("/api/portfolios", dependencies=[Depends(write_guard)])
    async def add_portfolio(request: Request, u=Depends(current_user)):
        name, tls = _portfolio_body(await request.json())
        with db.pool.connection() as c:
            return {"ok": True, "id": c.execute("insert into portfolios(name, owner, timelines) values (%s,%s,%s) returning id", (name, u["id"], tls)).fetchone()["id"]}

    @app.patch("/api/portfolios/{pid}", dependencies=[Depends(write_guard)])
    async def edit_portfolio(pid: int, request: Request, u=Depends(current_user)):
        name, tls = _portfolio_body(await request.json())
        with db.pool.connection() as c:
            if not c.execute("update portfolios set name=%s, timelines=%s where id=%s and owner=%s", (name, tls, pid, u["id"])).rowcount:
                raise HTTPException(404, "Portofolio tidak ditemukan")
        return {"ok": True}

    @app.delete("/api/portfolios/{pid}", dependencies=[Depends(write_guard)])
    def del_portfolio(pid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            return {"ok": bool(c.execute("delete from portfolios where id=%s and owner=%s", (pid, u["id"])).rowcount)}

    @app.get("/api/portfolios/{pid}")
    def portfolio(pid: int, u=Depends(current_user)):
        """Roll-up of the timelines in a portfolio that the user can still open: summary, dates and goals."""
        with db.pool.connection() as c:
            p = c.execute("select id, name, timelines from portfolios where id=%s and owner=%s", (pid, u["id"])).fetchone()
            if not p:
                raise HTTPException(404, "Portofolio tidak ditemukan")
            out = []
            for tid in p["timelines"]:
                if not role_of(c, tid, u):
                    continue
                tl = c.execute("select id, name, lead, archived from timelines where id=%s", (tid,)).fetchone()
                if not tl or tl["archived"]:
                    continue
                ts = load_tasks(c, tid)
                tops = [t for t in ts if t.get("start")]
                out.append({**row(tl), "summary": plan.summary(ts, today(), tl), "start": min((t["start"] for t in tops), default=None),
                            "finish": max((t["finish"] for t in tops if t.get("finish")), default=None),
                            "goals": [{"name": g["name"], "status": g["status"], "progress": g["progress"]} for g in goal_rows(c, tid)]})
            return {**row(p), "rows": out, "today": today()}

    # Task attachments (Planner: Attach > File): stored under the data folder, served as downloads only
    @app.get("/api/timelines/{tid}/tasks/{task_id}/files")
    def files(tid: int, task_id: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            return [row(r) for r in c.execute("select f.id, f.name, f.size, f.at, f.user_id, coalesce(nullif(u.name,''), u.username) who from files f"
                                              " left join users u on u.id=f.user_id where f.timeline_id=%s and f.task_id=%s order by f.at", (tid, task_id))]

    @app.post("/api/timelines/{tid}/tasks/{task_id}/files", dependencies=[Depends(write_guard)])
    async def upload(tid: int, task_id: int, request: Request, name: str, u=Depends(current_user)):
        name = os.path.basename(name.replace("\\", "/")).strip()[:200]
        if not name:
            raise bad(ValueError("Nama file wajib diisi"))
        data = await request.body()
        if not data or len(data) > MAX_FILE:
            raise bad(ValueError("File kosong atau lebih dari 10 MB"))
        with db.pool.connection() as c:
            need(c, tid, u, "editor")
            if not c.execute("select 1 from tasks where id=%s and timeline_id=%s and not deleted", (task_id, tid)).fetchone():
                raise HTTPException(404, "Tugas tidak ditemukan")
            fid = c.execute("insert into files(task_id, timeline_id, name, size, user_id) values (%s,%s,%s,%s,%s) returning id",
                            (task_id, tid, name, len(data), u["id"])).fetchone()["id"]
            os.makedirs(FILES, exist_ok=True)
            with open(os.path.join(FILES, str(fid)), "wb") as f:
                f.write(data)
            c.execute("insert into audit(timeline_id, task_id, user_id, action, detail) values (%s,%s,%s,'file',%s)", (tid, task_id, u["id"], Jsonb({"add": name})))
            notify(c, tid, {"type": "files", "task": task_id})
        return {"ok": True, "id": fid}

    @app.get("/api/timelines/{tid}/tasks/{task_id}/files/{fid}")
    def download(tid: int, task_id: int, fid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            f = c.execute("select name from files where id=%s and task_id=%s and timeline_id=%s", (fid, task_id, tid)).fetchone()
        path = os.path.join(FILES, str(fid))
        if not f or not os.path.exists(path):
            raise HTTPException(404, "File tidak ditemukan")
        return FileResponse(path, media_type="application/octet-stream", filename=f["name"])

    @app.delete("/api/timelines/{tid}/tasks/{task_id}/files/{fid}", dependencies=[Depends(write_guard)])
    def del_file(tid: int, task_id: int, fid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "editor")
            f = c.execute("delete from files where id=%s and task_id=%s and timeline_id=%s returning name", (fid, task_id, tid)).fetchone()
            if f:
                try:
                    os.remove(os.path.join(FILES, str(fid)))
                except FileNotFoundError:
                    pass
                c.execute("insert into audit(timeline_id, task_id, user_id, action, detail) values (%s,%s,%s,'file',%s)", (tid, task_id, u["id"], Jsonb({"delete": f["name"]})))
                notify(c, tid, {"type": "files", "task": task_id})
        return {"ok": bool(f)}

    @app.get("/api/me/prefs")
    def get_prefs(u=Depends(current_user)):
        with db.pool.connection() as c:
            return {**PREFS, **(c.execute("select prefs from users where id=%s", (u["id"],)).fetchone()["prefs"] or {})}

    @app.put("/api/me/prefs", dependencies=[Depends(write_guard)])
    async def put_prefs(request: Request, u=Depends(current_user)):
        """Planner Settings > Notifications: which e-mails this person gets (daily digest, @mention, assigned to me)."""
        b = await request.json()
        p = {k: bool(b.get(k, d)) for k, d in PREFS.items()}
        with db.pool.connection() as c:
            c.execute("update users set prefs=%s where id=%s", (Jsonb(p), u["id"]))
        return p

    @app.get("/api/templates")
    def templates(u=Depends(current_user)):
        """Planner plan templates: timelines their owner published as a template, open to every user to start from."""
        with db.pool.connection() as c:
            return [{**row(r), "tasks": c.execute("select count(*) n from tasks where timeline_id=%s and not deleted", (r["id"],)).fetchone()["n"]}
                    for r in c.execute("select t.id, t.name, coalesce(nullif(u.name,''), u.username) owner_name from timelines t left join users u on u.id=t.created_by"
                                       " where t.template and not t.archived order by t.name").fetchall()]

    @app.post("/api/templates/{tid}/use", dependencies=[Depends(write_guard)])
    async def use_template(tid: int, request: Request, u=Depends(current_user)):
        """Create a timeline from a template: same buckets, tasks, durations, links and settings; dates move so the
        template starts on the chosen date (default today); PIC, progress and actuals are cleared."""
        b = await request.json()
        with db.pool.connection() as c:
            tl = c.execute("select * from timelines where id=%s and template and not archived", (tid,)).fetchone()
            if not tl:
                raise HTTPException(404, "Template tidak ditemukan")
            doc = backup_doc(c, [row(tl)])
        p = doc["projects"][0]
        p["name"] = str(b.get("name") or p["name"]).strip()[:120] or p["name"]
        try:
            day0 = dt.date.fromisoformat(b.get("start") or today())
        except ValueError as e:
            raise bad(e)
        firsts = [t["start"] for t in p["tasks"] if t.get("start")]
        shift = (day0 - dt.date.fromisoformat(min(firsts))).days if firsts else 0
        for t in p["tasks"]:
            for k in plan.DATES:
                if k in ("bstart", "bfinish", "astart", "afinish"):
                    t[k] = None
                elif t.get(k):
                    t[k] = (dt.date.fromisoformat(t[k]) + dt.timedelta(days=shift)).isoformat()
            t.update(resource="", pct=0, status="", acost=None, bcost=None)
        p.pop("planner_plan", None)
        return await import_doc(doc, u)

    @app.post("/api/private", dependencies=[Depends(write_guard)])
    async def add_private(request: Request, u=Depends(current_user)):
        """Planner My tasks > Private tasks: a to-do outside every shared plan. It lives in the user's own hidden
        timeline (opts.private), created on first use, which only shows in My tasks."""
        name = str((await request.json()).get("name") or "").strip()[:500]
        if not name:
            raise bad(ValueError("Nama tugas wajib diisi"))
        with db.pool.connection() as c:
            r = c.execute("select id from timelines where created_by=%s and not archived and opts->>'private'='true' order by id limit 1", (u["id"],)).fetchone()
            if r:
                tid = r["id"]
            else:
                tid = c.execute("insert into timelines(name, created_by, opts) values ('Tugas pribadi', %s, %s) returning id",
                                (u["id"], Jsonb({"private": True}))).fetchone()["id"]
                c.execute("insert into members values (%s,%s,'owner')", (tid, u["id"]))

            def fn(ts, tl):
                t = plan.blank(None, False, today())
                t["level"] = 0
                t["id"] = c.execute("insert into tasks(timeline_id, pos, name, rev, created_by, created_at) values (%s, 1e9, '', 0, %s, now()) returning id",
                                    (tid, u["id"])).fetchone()["id"]
                t["version"] = 1
                plan.apply_patch(t, {"name": name, "resource": u["username"]}, tl["calendar"])
                ts.append(t)
                return t["id"]
            return {"ok": True, "timeline_id": tid, "id": mutate(c, tid, u, fn, "add", {"name": name})}

    @app.post("/api/myday/{task_id}", dependencies=[Depends(write_guard)])
    def myday_add(task_id: int, u=Depends(current_user)):
        """Planner "Add to My day": the task shows in My day for today only (My day starts empty every day)."""
        with db.pool.connection() as c:
            t = c.execute("select timeline_id from tasks where id=%s and not deleted", (task_id,)).fetchone()
            if not t:
                raise HTTPException(404, "Tugas tidak ditemukan")
            need(c, t["timeline_id"], u, "viewer")
            c.execute("insert into myday values (%s,%s,%s) on conflict (user_id, task_id) do update set day=excluded.day", (u["id"], task_id, today()))
        return {"ok": True}

    @app.delete("/api/myday/{task_id}", dependencies=[Depends(write_guard)])
    def myday_remove(task_id: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            c.execute("delete from myday where user_id=%s and task_id=%s", (u["id"], task_id))
        return {"ok": True}

    @app.post("/api/timelines", dependencies=[Depends(write_guard)])
    async def new_timeline(request: Request, u=Depends(current_user)):
        b = await request.json()
        name = str(b.get("name", "")).strip()[:120]
        if not name:
            raise HTTPException(400, "Nama timeline wajib diisi")
        with db.pool.connection() as c:
            tid = c.execute("insert into timelines(name, created_by) values (%s,%s) returning id", (name, u["id"])).fetchone()["id"]
            c.execute("insert into members values (%s,%s,'owner')", (tid, u["id"]))
            c.execute("insert into audit(timeline_id, user_id, action, detail) values (%s,%s,'new',%s)", (tid, u["id"], Jsonb({"name": name})))
        return {"ok": True, "id": tid}

    @app.get("/api/timelines/{tid}")
    def timeline(tid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            role = need(c, tid, u, "viewer")
            tl = row(c.execute("select * from timelines where id=%s and not archived", (tid,)).fetchone())
            if not tl:
                raise HTTPException(404, "Timeline tidak ditemukan")
            members = c.execute("select u.id, u.username, u.name, m.role from members m join users u on u.id=m.user_id where m.timeline_id=%s order by m.role, u.username", (tid,)).fetchall()
            return {**tl, "role": role, "tasks": load_tasks(c, tid), "members": members, "today": today(),
                    "statuses": plan.STATUSES, "priorities": plan.PRIORITIES}

    @app.get("/api/timelines/{tid}/critical")
    def critical(tid: int, u=Depends(current_user)):
        """Total slack and critical flag per task (computed, not stored), like MS Project's critical path."""
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            tl = row(c.execute("select calendar from timelines where id=%s", (tid,)).fetchone())
            ts = [dict(t, uid=t["id"], inactive=bool((t.get("custom") or {}).get("_inactive")), preds=[{"uid": p["id"], "type": p["type"], "lag": p["lag"]} for p in t.get("preds") or []]) for t in load_tasks(c, tid)]
            return {str(k): {"slack": v[0], "critical": v[1]} for k, v in schedule.slack(ts, tl["calendar"]).items()}

    @app.post("/api/timelines/{tid}/baseline", dependencies=[Depends(write_guard)])
    async def set_baseline(tid: int, request: Request, u=Depends(current_user)):
        """Set Baseline (MS Project): copy Start, Finish and estimated cost into the baseline of all tasks or the given ids."""
        b = await request.json()
        ids = set(int(i) for i in b.get("ids") or [])
        with db.pool.connection() as c:
            need(c, tid, u, "editor")
            def fn(ts, tl):
                n = 0
                for t in ts:
                    if ids and t["id"] not in ids:
                        continue
                    t["bstart"], t["bfinish"] = t.get("start"), t.get("finish")
                    if not t.get("parent"):
                        t["bcost"] = plan.est_cost(t, tl) or None
                    n += 1
                return n
            n = mutate(c, tid, u, fn, "baseline", {"count": len(ids) or "all"})
            return {"ok": True, "count": n}

    @app.get("/api/timelines/{tid}/changes")
    def changes(tid: int, since: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            tl = row(c.execute("select * from timelines where id=%s", (tid,)).fetchone())
            rows = [row(r) for r in c.execute("select * from tasks where timeline_id=%s and rev>%s", (tid, since))]
            return {"rev": tl["rev"], "timeline": tl, "tasks": rows}

    @app.patch("/api/timelines/{tid}", dependencies=[Depends(write_guard)])
    async def edit_timeline(tid: int, request: Request, u=Depends(current_user)):
        b = await request.json()
        with db.pool.connection() as c:
            need(c, tid, u, "owner")
            if "name" in b:
                n = str(b["name"]).strip()[:120]
                if not n:
                    raise HTTPException(400, "Nama timeline wajib diisi")
                c.execute("update timelines set name=%s where id=%s", (n, tid))
            if "currency" in b:
                c.execute("update timelines set currency=%s where id=%s", (str(b["currency"]).strip()[:8] or "Rp", tid))
            if "calendar" in b:
                try:
                    c.execute("update timelines set calendar=%s where id=%s", (Jsonb(schedule.clean_calendar(b["calendar"])), tid))
                except ValueError as e:
                    raise bad(e)
            try:
                extra = plan.clean_timeline(b)
            except (ValueError, TypeError, AttributeError) as e:
                raise bad(e)
            if "theme" in b:
                if b["theme"] not in THEMES:
                    raise bad(ValueError("Latar tidak dikenal"))
                c.execute("update timelines set theme=%s where id=%s", (b["theme"], tid))
            if "template" in b:
                c.execute("update timelines set template=%s where id=%s", (bool(b["template"]), tid))
            if "opts" in extra and (c.execute("select opts from timelines where id=%s", (tid,)).fetchone()["opts"] or {}).get("private"):
                extra["opts"]["private"] = True  # a private-tasks timeline stays private
            for k, v in extra.items():
                c.execute(f"update timelines set {k}=%s where id=%s", (Jsonb(v) if k in ("resources", "custom_cols", "workhours", "opts") else v, tid))
            mutate(c, tid, u, lambda ts, tl: None, "settings", {k: b[k] for k in ("name", "currency", "calendar", "theme", "template", *extra) if k in b})
        return {"ok": True}

    @app.post("/api/timelines/{tid}/archive", dependencies=[Depends(write_guard)])
    def archive(tid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "owner")
            c.execute("update timelines set archived=true where id=%s", (tid,))
            c.execute("insert into audit(timeline_id, user_id, action) values (%s,%s,'archive')", (tid, u["id"]))
            notify(c, tid, {"type": "archived"})
        return {"ok": True}

    # members
    @app.put("/api/timelines/{tid}/members", dependencies=[Depends(write_guard)])
    async def share(tid: int, request: Request, u=Depends(current_user)):
        b = await request.json()
        role = b.get("role")
        if role not in ROLES:
            raise HTTPException(400, "Peran harus owner, editor atau viewer")
        with db.pool.connection() as c:
            need(c, tid, u, "owner")
            m = c.execute("select id from users where lower(username)=lower(%s) and active", (str(b.get("username", "")),)).fetchone()
            if not m:
                raise HTTPException(400, "Akun tidak ditemukan")
            c.execute("insert into members values (%s,%s,%s) on conflict (timeline_id, user_id) do update set role=excluded.role", (tid, m["id"], role))
            _keep_owner(c, tid)
            c.execute("insert into audit(timeline_id, user_id, action, detail) values (%s,%s,'share',%s)", (tid, u["id"], Jsonb({"user": m["id"], "role": role})))
            notify(c, tid, {"type": "members"})
        return {"ok": True}

    @app.delete("/api/timelines/{tid}/members/{uid}", dependencies=[Depends(write_guard)])
    def unshare(tid: int, uid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            if uid != u["id"]:
                need(c, tid, u, "owner")
            c.execute("delete from members where timeline_id=%s and user_id=%s", (tid, uid))
            _keep_owner(c, tid)
            c.execute("insert into audit(timeline_id, user_id, action, detail) values (%s,%s,'unshare',%s)", (tid, u["id"], Jsonb({"user": uid})))
            notify(c, tid, {"type": "members"})
        return {"ok": True}

    # tasks
    @app.post("/api/timelines/{tid}/tasks", dependencies=[Depends(write_guard)])
    async def add_task(tid: int, request: Request, u=Depends(current_user)):
        b = await request.json()
        try:
            fields = plan.clean_patch(b.get("fields") or {})
        except (ValueError, TypeError, KeyError) as e:
            raise bad(e)
        with db.pool.connection() as c:
            need(c, tid, u, "editor")

            def fn(ts, tl):
                after = b.get("after")
                i = find(ts, int(after)) if after is not None else None
                near = ts[i] if i is not None else (ts[-1] if ts else None)
                t = plan.blank(near, bool(fields.get("milestone")), today())
                if near is not None and i is None:
                    t["level"] = 0 if not ts else ts[-1]["level"]
                if isinstance(b.get("level"), int) and 0 <= b["level"] <= 9:  # Board: Add task (1) / Add a new bucket (0)
                    t["level"] = b["level"]
                t["id"] = c.execute("insert into tasks(timeline_id, pos, name, rev, created_by, created_at) values (%s, 1e9, '', 0, %s, now()) returning id", (tid, u["id"])).fetchone()["id"]
                t["version"] = 1
                try:
                    plan.apply_patch(t, dict(fields), tl["calendar"])
                except ValueError as e:
                    raise bad(e)
                at = plan.block_end(ts, i) if i is not None else len(ts)
                ts.insert(at, t)
                plan.clamp_levels(ts)
                return t["id"]
            new_id = mutate(c, tid, u, fn, "add", {"name": fields.get("name")})
            if fields.get("resource"):
                assign_mail(c, tid, new_id, "", u)
            return {"ok": True, "id": new_id, "task": row(c.execute("select * from tasks where id=%s", (new_id,)).fetchone())}

    @app.patch("/api/timelines/{tid}/tasks/{task_id}", dependencies=[Depends(write_guard)])
    async def edit_task(tid: int, task_id: int, request: Request, u=Depends(current_user)):
        b = await request.json()
        try:
            fields = plan.clean_patch(b.get("fields") or {})
        except (ValueError, TypeError, KeyError) as e:
            raise bad(e)
        with db.pool.connection() as c:
            need(c, tid, u, "editor")

            def fn(ts, tl):
                t = ts[find(ts, task_id)]
                if b.get("version") is not None and int(b["version"]) != t["version"]:
                    raise Conflict(t)
                if t["parent"]:  # dates and % of a parent come from its subtasks
                    for k in ("start", "finish", "pct", "duration", "milestone"):
                        fields.pop(k, None)
                was = plan.is_done(t)
                try:
                    plan.apply_patch(t, dict(fields), tl["calendar"])
                except ValueError as e:
                    raise bad(e)
                nxt = None if was or t["parent"] or not plan.is_done(t) else plan.next_occurrence(t)
                if nxt:  # Planner Repeat: completing a recurring task creates the next one; the series moves to it
                    n = {key: (list(v) if isinstance(v, list) else v) for key, v in t.items()}
                    n["id"] = c.execute("insert into tasks(timeline_id, pos, name, rev, created_by, created_at) values (%s, 1e9, '', 0, %s, now()) returning id", (tid, u["id"])).fetchone()["id"]
                    n.update(start=nxt[0], finish=nxt[1], pct=0, status="", preds=[], astart=None, afinish=None,
                             cons="MSO" if t.get("cons") == "MSO" else t.get("cons"), cdate=nxt[0] if t.get("cons") == "MSO" else t.get("cdate"))
                    n["custom"] = dict(t.get("custom") or {})
                    t["custom"] = {k: v for k, v in (t.get("custom") or {}).items() if k != "_repeat"}
                    ts.insert(find(ts, task_id) + 1, n)
            before = (c.execute("select resource from tasks where id=%s", (task_id,)).fetchone() or {}).get("resource")
            try:
                mutate(c, tid, u, fn, "edit", {"task": task_id, "fields": sorted(fields)})
            except Conflict as e:
                c.rollback()
                raise e
            if "resource" in fields:
                assign_mail(c, tid, task_id, before, u)
            return {"ok": True, "task": row(c.execute("select * from tasks where id=%s", (task_id,)).fetchone())}

    @app.post("/api/timelines/{tid}/tasks/{task_id}/move", dependencies=[Depends(write_guard)])
    async def move_task(tid: int, task_id: int, request: Request, u=Depends(current_user)):
        kind = (await request.json()).get("op")
        with db.pool.connection() as c:
            need(c, tid, u, "editor")

            def fn(ts, tl):
                try:
                    return plan.move(ts, find(ts, task_id), kind)
                except ValueError as e:
                    raise bad(e)
            return {"ok": mutate(c, tid, u, fn, "move", {"task": task_id, "op": kind})}

    @app.post("/api/timelines/{tid}/tasks/{task_id}/moveto", dependencies=[Depends(write_guard)])
    async def move_to_timeline(tid: int, task_id: int, request: Request, u=Depends(current_user)):
        """Planner "Move task" to another plan: the task and its subtasks go to the end of the other timeline (editor on both).
        Comments and links go with it; dependencies across the two timelines are dropped."""
        try:
            dest = int((await request.json()).get("timeline"))
        except (TypeError, ValueError):
            raise bad(ValueError("Timeline tujuan tidak valid"))
        if dest == tid:
            raise bad(ValueError("Pilih timeline lain"))
        with db.pool.connection() as c:
            need(c, tid, u, "editor")
            need(c, dest, u, "editor")
            moved = []

            def take(ts, tl):
                i = find(ts, task_id)
                block = ts[i:plan.block_end(ts, i)]
                moved.extend((t["id"], t["level"] - block[0]["level"]) for t in block)
                del ts[i:plan.block_end(ts, i)]
            mutate(c, tid, u, take, "moveto", {"task": task_id, "to": dest})
            ids = [m[0] for m in moved]
            c.execute("update tasks set timeline_id=%s, deleted=false, preds='[]', pos=1e9 + id where id = any(%s)", (dest, ids))
            c.execute("update comments set timeline_id=%s where task_id = any(%s)", (dest, ids))
            lv = dict(moved)

            def put(ts, tl):
                for t in ts:
                    if t["id"] in lv:
                        t["level"], t["preds"] = lv[t["id"]], []
            mutate(c, dest, u, put, "movefrom", {"task": task_id, "from": tid})
        return {"ok": True, "timeline": dest}

    @app.post("/api/timelines/{tid}/tasks/{task_id}/split", dependencies=[Depends(write_guard)])
    async def split_task(tid: int, task_id: int, request: Request, u=Depends(current_user)):
        """MS Project Split Task: pause the task for `days` working days after `after` working days of work
        (the finish moves out by the pause); days 0 removes every split."""
        b = await request.json()
        try:
            after, days = int(b.get("after") or 0), int(b.get("days") or 0)
        except (TypeError, ValueError):
            raise bad(ValueError("Angka split tidak valid"))
        with db.pool.connection() as c:
            need(c, tid, u, "editor")

            def fn(ts, tl):
                t = ts[find(ts, task_id)]
                if t["parent"] or t.get("milestone") or not t.get("start") or not t.get("finish"):
                    raise bad(ValueError("Hanya tugas bertanggal tanpa sub-tugas yang bisa di-split"))
                cal = schedule.Cal(tl["calendar"])
                parts = plan.split_parts(t)
                had = sum(g for _, g in parts)
                work = cal.workdays(dt.date.fromisoformat(t["start"]), dt.date.fromisoformat(t["finish"])) - had
                if days <= 0:
                    parts, delta = [], -had
                else:
                    if not 1 <= after < work or days > 250:
                        raise bad(ValueError(f"Split harus setelah hari kerja ke-1 sampai ke-{work - 1}, jeda maksimal 250"))
                    parts, delta = sorted(parts + [(after, days)]), days
                t["custom"] = {**{k: v for k, v in (t.get("custom") or {}).items() if k not in ("_split", "_gaps")},
                               **({"_split": ",".join(f"{k}:{g}" for k, g in parts)} if parts else {})}
                if delta:
                    t["finish"] = cal.shift(dt.date.fromisoformat(t["finish"]), delta).isoformat()
            mutate(c, tid, u, fn, "split", {"task": task_id, "after": after, "days": days})
            return {"ok": True}

    @app.post("/api/timelines/{tid}/level", dependencies=[Depends(write_guard)])
    async def level_resources(tid: int, request: Request, u=Depends(current_user)):
        """MS Project Level Resource (op 'level') / Clear Leveling (op 'clear')."""
        op = (await request.json()).get("op")
        if op not in ("level", "clear"):
            raise bad(ValueError("op harus level atau clear"))
        with db.pool.connection() as c:
            need(c, tid, u, "editor")

            def fn(ts, tl):
                if op == "clear":
                    return plan.clear_leveling(ts, tl["calendar"])
                return plan.level(ts, tl["calendar"], tl.get("opts"), tl.get("resources"))
            n = mutate(c, tid, u, fn, "level", {"op": op})
            return {"ok": True, "tasks": n}

    @app.get("/api/timelines/{tid}/overallocated")
    def overallocated(tid: int, u=Depends(current_user)):
        """{task id: [resource names]} of leaf tasks whose resources are booked twice on a working day."""
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            tl = row(c.execute("select calendar, resources from timelines where id=%s", (tid,)).fetchone())
            ts = load_tasks(c, tid)
            for i, t in enumerate(ts):
                t["parent"] = i + 1 < len(ts) and ts[i + 1]["level"] > t["level"]
            return {str(k): v for k, v in plan.overallocated(ts, tl["calendar"], tl.get("resources")).items()}

    @app.post("/api/timelines/{tid}/tasks/{task_id}/recur", dependencies=[Depends(write_guard)])
    async def recur_task(tid: int, task_id: int, request: Request, u=Depends(current_user)):
        """MS Project Recurring Task: the task becomes a summary with `count` occurrences (same repeat engine as Planner Repeat)."""
        b = await request.json()
        rule, count = str(b.get("rule") or ""), int(b.get("count") or 0)
        if not plan.parse_repeat(rule) or not 2 <= count <= 500:
            raise bad(ValueError("Pola berulang atau jumlah kejadian (2–500) tidak valid"))
        with db.pool.connection() as c:
            need(c, tid, u, "editor")

            def fn(ts, tl):
                i = find(ts, task_id)
                t = ts[i]
                if t["parent"] or not t.get("finish"):
                    raise bad(ValueError("Hanya tugas bertanggal tanpa sub-tugas yang bisa dijadikan berulang"))
                dates = [(t.get("start") or t["finish"], t["finish"])] + plan.occurrences(t.get("start"), t["finish"], rule, count - 1)
                kids = []
                for k, (s0, f0) in enumerate(dates):
                    n = {key: (list(v) if isinstance(v, list) else v) for key, v in t.items()}
                    n["id"] = c.execute("insert into tasks(timeline_id, pos, name, rev, created_by, created_at) values (%s, 1e9, '', 0, %s, now()) returning id", (tid, u["id"])).fetchone()["id"]
                    n.update(name=f"{t['name']} {k + 1}"[:300], level=t["level"] + 1, start=s0, finish=f0, pct=0, status="", preds=[],
                             astart=None, afinish=None, cons="SNET", cdate=s0, parent=False, custom={})
                    kids.append(n)
                t["custom"] = {**{k: v for k, v in (t.get("custom") or {}).items() if k != "_repeat"}, "_recurring": f"{rule}x{count}"}
                ts[i + 1:i + 1] = kids
            mutate(c, tid, u, fn, "recur", {"task": task_id, "rule": rule, "count": count})
            return {"ok": True}

    @app.post("/api/timelines/{tid}/tasks/{task_id}/duplicate", dependencies=[Depends(write_guard)])
    def duplicate(tid: int, task_id: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "editor")

            def fn(ts, tl):
                i = find(ts, task_id)
                end = plan.block_end(ts, i)
                copies = []
                for k, t in enumerate(ts[i:end]):
                    n = {key: (list(v) if isinstance(v, list) else v) for key, v in t.items()}
                    n["id"] = c.execute("insert into tasks(timeline_id, pos, name, rev, created_by, created_at) values (%s, 1e9, '', 0, %s, now()) returning id", (tid, u["id"])).fetchone()["id"]
                    n["preds"] = []
                    n["name"] = t["name"] + (" (salinan)" if k == 0 else "")
                    copies.append(n)
                ts[end:end] = copies
                return copies[0]["id"]
            return {"ok": True, "id": mutate(c, tid, u, fn, "duplicate", {"task": task_id})}

    @app.delete("/api/timelines/{tid}/tasks/{task_id}", dependencies=[Depends(write_guard)])
    def delete_task(tid: int, task_id: int, u=Depends(current_user)):
        """Marks the task and its subtasks deleted (kept in the database, listed in the audit)."""
        with db.pool.connection() as c:
            need(c, tid, u, "editor")

            def fn(ts, tl):
                i = find(ts, task_id)
                n = plan.block_end(ts, i) - i
                del ts[i:i + n]
                plan.clamp_levels(ts)
                return n
            return {"ok": True, "deleted": mutate(c, tid, u, fn, "delete", {"task": task_id})}

    # Task chat (Planner): any member who can open the timeline may read and write; authors delete their own
    @app.get("/api/timelines/{tid}/tasks/{task_id}/comments")
    def comments(tid: int, task_id: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            out = [row(r) for r in c.execute("select m.id, m.body, m.at, m.user_id, coalesce(nullif(u.name,''), u.username) as who from comments m "
                                             "left join users u on u.id=m.user_id where m.timeline_id=%s and m.task_id=%s order by m.at", (tid, task_id))]
            reacts = {}
            for r in c.execute("select r.comment_id, r.emoji, r.user_id, coalesce(nullif(u.name,''), u.username) n from reactions r join users u on u.id=r.user_id"
                               " where r.comment_id = any(%s) order by r.emoji", ([m["id"] for m in out],)):
                reacts.setdefault(r["comment_id"], {}).setdefault(r["emoji"], []).append({"id": r["user_id"], "name": r["n"]})
            for m in out:
                m["reactions"] = reacts.get(m["id"], {})
            return out

    @app.post("/api/timelines/{tid}/tasks/{task_id}/comments/{cid}/react", dependencies=[Depends(write_guard)])
    async def react(tid: int, task_id: int, cid: int, request: Request, u=Depends(current_user)):
        """Planner / Teams chat reactions: one click adds the emoji, a second click removes it."""
        emoji = str((await request.json()).get("emoji") or "")
        if emoji not in REACTIONS:
            raise bad(ValueError("Reaksi tidak dikenal"))
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            if not c.execute("select 1 from comments where id=%s and task_id=%s and timeline_id=%s", (cid, task_id, tid)).fetchone():
                raise HTTPException(404, "Komentar tidak ditemukan")
            if not c.execute("delete from reactions where comment_id=%s and user_id=%s and emoji=%s", (cid, u["id"], emoji)).rowcount:
                c.execute("insert into reactions values (%s,%s,%s)", (cid, u["id"], emoji))
            notify(c, tid, {"type": "comment", "task": task_id})
        return {"ok": True}

    @app.post("/api/timelines/{tid}/tasks/{task_id}/comments", dependencies=[Depends(write_guard)])
    async def add_comment(tid: int, task_id: int, request: Request, u=Depends(current_user)):
        body = str((await request.json()).get("body") or "").strip()
        if not body or len(body) > 4000:
            raise bad(ValueError("Komentar wajib diisi, paling banyak 4000 karakter"))
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            if not c.execute("select 1 from tasks where id=%s and timeline_id=%s and not deleted", (task_id, tid)).fetchone():
                raise HTTPException(404, "Tugas tidak ditemukan")
            cid = c.execute("insert into comments(task_id, timeline_id, user_id, body) values (%s,%s,%s,%s) returning id",
                            (task_id, tid, u["id"], body)).fetchone()["id"]
            notify(c, tid, {"type": "comment", "task": task_id})
            sent = mention_mail(c, tid, task_id, u, body)
            return {"ok": True, "id": cid, "mailed": sent}

    @app.delete("/api/timelines/{tid}/tasks/{task_id}/comments/{cid}", dependencies=[Depends(write_guard)])
    def del_comment(tid: int, task_id: int, cid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            n = c.execute("delete from comments where id=%s and task_id=%s and timeline_id=%s and user_id=%s", (cid, task_id, tid, u["id"])).rowcount
            if n:
                notify(c, tid, {"type": "comment", "task": task_id})
            return {"ok": bool(n)}

    @app.get("/api/timelines/{tid}/audit")
    def audit(tid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            return [row(r) for r in c.execute("select a.at, a.action, a.task_id, a.detail, coalesce(nullif(u.name,''), u.username) as who from audit a "
                                              "left join users u on u.id=a.user_id where a.timeline_id=%s order by a.at desc limit 200", (tid,))]

    def backup_doc(c, tls):
        """Backup in the LabtechDashboard Project Monitoring format (kind labtech-project-backup), plus Milestone extras."""
        projects = []
        for tl in tls:
            ts = load_tasks(c, tl["id"])
            projects.append({"id": tl["id"], "name": tl["name"], "currency": tl["currency"], "calendar": tl["calendar"],
                             "lead": tl["lead"], "budget": jsonable(tl["budget"]), "resources": tl["resources"],
                             "custom_cols": tl["custom_cols"], "workhours": tl["workhours"], "opts": tl["opts"], "status_date": jsonable(tl.get("status_date")),
                             "tasks": [{**{k: jsonable(t.get(k)) for k in plan.TEXT + plan.DATES + plan.MONEY + ("pct", "milestone", "level", "wbs", "duration", "work", "custom")},
                                        "uid": t["id"], "constraint": t.get("cons") or "",
                                        "preds": [{"uid": q["id"], "type": q["type"], "lag": q["lag"]} for q in t.get("preds") or []]} for t in ts]})
        return {"kind": "labtech-project-backup", "source": "milestone", "version": 2, "exported": dt.datetime.now().isoformat(timespec="seconds"),
                "projects": projects}

    @app.post("/api/timelines/{tid}/copy", dependencies=[Depends(write_guard)])
    async def copy_timeline(tid: int, request: Request, u=Depends(current_user)):
        """Duplicate a project (Gantt Excel: Duplicate Project): a new timeline owned by the caller, same tasks and settings."""
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            doc = backup_doc(c, [row(c.execute("select * from timelines where id=%s and not archived", (tid,)).fetchone())])
        doc["projects"][0]["name"] = f"{doc['projects'][0]['name']} (salinan)"[:120]
        return await import_doc(doc, u)

    @app.get("/api/timelines/{tid}/msproject")
    def msproject_export(tid: int, u=Depends(current_user)):
        """Microsoft Project XML (MSPDI): open it in MS Project with File > Open."""
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            tl = row(c.execute("select * from timelines where id=%s and not archived", (tid,)).fetchone())
            if not tl:
                raise HTTPException(404, "Timeline tidak ditemukan")
            p = backup_doc(c, [tl])["projects"][0]
        return Response(msproject.to_xml(p), media_type="application/xml")

    @app.post("/api/import/msproject", dependencies=[Depends(write_guard)])
    async def msproject_import(request: Request, u=Depends(current_user)):
        """Import a Microsoft Project XML file (MS Project: File > Save As > XML) as a new timeline."""
        try:
            p = msproject.from_xml(await request.body())
        except ValueError as e:
            raise bad(e)
        return await import_doc({"kind": "labtech-project-backup", "projects": [p]}, u)

    @app.get("/api/timelines/{tid}/planner")
    def planner_export(tid: int, u=Depends(current_user)):
        """Excel in Microsoft Planner's export layout (bucket = top-level summary task, checklist = sub-tasks)."""
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            tl = row(c.execute("select * from timelines where id=%s and not archived", (tid,)).fetchone())
            if not tl:
                raise HTTPException(404, "Timeline tidak ditemukan")
            p = backup_doc(c, [tl])["projects"][0]
        return Response(planner.to_xlsx(p, today()), media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

    @app.post("/api/import/planner", dependencies=[Depends(write_guard)])
    async def planner_import(request: Request, u=Depends(current_user)):
        """Import a Microsoft Planner Excel export (Plan options > Export as Excel) as a new timeline."""
        try:
            p = planner.from_xlsx(await request.body())
        except ValueError as e:
            raise bad(e)
        return await import_doc({"kind": "labtech-project-backup", "projects": [p]}, u)

    # ---- Microsoft Planner sync (Microsoft Graph); see milestone/plannersync.py ----
    @app.get("/api/settings/planner")
    def planner_settings(u=Depends(current_user)):
        with db.pool.connection() as c:
            s = plannersync.get(c)
        return s if u["is_admin"] else {"connected": s["connected"]}

    @app.post("/api/settings/planner/start", dependencies=[Depends(write_guard)])
    async def planner_connect(request: Request, u=Depends(current_user)):
        admin_only(u)
        b = await request.json()
        with db.pool.connection() as c:
            s = plannersync.save(c, b)
        try:
            return await asyncio.to_thread(plannersync.device_start, s)
        except ValueError as e:
            raise bad(e)

    @app.post("/api/settings/planner/poll", dependencies=[Depends(write_guard)])
    async def planner_poll(u=Depends(current_user)):
        admin_only(u)
        try:
            return {"status": await asyncio.to_thread(plannersync.device_poll)}
        except ValueError as e:
            raise bad(e)

    @app.post("/api/settings/planner/disconnect", dependencies=[Depends(write_guard)])
    def planner_disconnect(u=Depends(current_user)):
        admin_only(u)
        plannersync.disconnect()
        return {"ok": True}

    def planner_graph():
        with db.pool.connection() as c:
            s = plannersync.get(c)
        return plannersync.Graph(plannersync.token(s))

    @app.post("/api/import/planner-graph", dependencies=[Depends(write_guard)])
    async def planner_graph_import(request: Request, u=Depends(current_user)):
        """New timeline from a Planner plan, read live through Microsoft Graph (keeps the link for later sync)."""
        try:
            pid = plannersync.plan_id((await request.json()).get("plan"))
            p = await asyncio.to_thread(lambda: plannersync.read_plan(planner_graph(), pid))
        except ValueError as e:
            raise bad(e)
        return await import_doc({"kind": "labtech-project-backup", "projects": [p]}, u)

    def planner_pid(c, tid, b):
        tl = row(c.execute("select planner_plan from timelines where id=%s", (tid,)).fetchone()) or {}
        pid = plannersync.plan_id(b.get("plan") or tl.get("planner_plan") or "")
        c.execute("update timelines set planner_plan=%s where id=%s", (pid, tid))
        return pid

    @app.post("/api/timelines/{tid}/planner/pull", dependencies=[Depends(write_guard)])
    async def planner_pull(tid: int, request: Request, u=Depends(current_user)):
        """Bring Planner changes into this timeline: changed fields, new buckets/tasks/checklist items; nothing is deleted."""
        b = await request.json()
        try:
            with db.pool.connection() as c:
                need(c, tid, u, "editor")
                pid = planner_pid(c, tid, b)
            src = await asyncio.to_thread(lambda: plannersync.read_plan(planner_graph(), pid))
        except ValueError as e:
            raise bad(e)
        with db.pool.connection() as c:
            def fn(ts, tl):
                patches, new, gone = plannersync.merge(ts, src)
                for t in ts:
                    if t["id"] in patches:
                        plan.apply_patch(t, plan.clean_patch(patches[t["id"]]), tl["calendar"])
                for anchor, s in sorted(new, key=lambda x: -x[0]):
                    nt = plan.blank(None, False, today())
                    f = plan.clean_patch({k: s.get(k) for k in ("name", "start", "finish", "pct", "priority", "resource", "notes", "ext_id", "astart", "afinish") if s.get(k) is not None})
                    plan.apply_patch(nt, f, tl["calendar"])
                    nt.update(id=c.execute("insert into tasks(timeline_id, pos, name, rev, created_by, created_at) values (%s, 1e9, '', 0, %s, now()) returning id", (tid, u["id"])).fetchone()["id"],
                              level=s["level"], version=1)
                    ts.insert(anchor + 1, nt)
                plan.clamp_levels(ts)
                return {"updated": len(patches), "new": len(new), "gone": len(gone)}
            return {"ok": True, **mutate(c, tid, u, fn, "planner-pull", {"plan": pid})}

    @app.post("/api/timelines/{tid}/planner/push", dependencies=[Depends(write_guard)])
    async def planner_push(tid: int, request: Request, u=Depends(current_user)):
        """Write this timeline into the Planner plan (creates buckets, tasks, checklist items; updates changed ones)."""
        b = await request.json()
        try:
            with db.pool.connection() as c:
                need(c, tid, u, "editor")
                pid = planner_pid(c, tid, b)
                ts = load_tasks(c, tid)
            links, n = await asyncio.to_thread(lambda: plannersync.push(planner_graph(), pid, ts))
        except ValueError as e:
            raise bad(e)
        with db.pool.connection() as c:
            def fn(ts, tl):
                for t in ts:
                    if t["id"] in links:
                        t["ext_id"] = links[t["id"]]
            mutate(c, tid, u, fn, "planner-push", {"plan": pid, **n})
        return {"ok": True, **n}

    @app.get("/api/backup")
    def backup_all(u=Depends(current_user)):
        """JSON backup of every timeline the user can see (restore with Impor backup: each becomes a new timeline)."""
        with db.pool.connection() as c:
            q = ("select t.* from timelines t where not archived order by name" if u["is_admin"] else
                 "select t.* from timelines t join members m on m.timeline_id=t.id and m.user_id=%s where not archived order by name")
            return backup_doc(c, [row(r) for r in c.execute(q, () if u["is_admin"] else (u["id"],))])

    @app.get("/api/timelines/{tid}/backup")
    def backup_one(tid: int, u=Depends(current_user)):
        with db.pool.connection() as c:
            need(c, tid, u, "viewer")
            return backup_doc(c, [row(c.execute("select * from timelines where id=%s and not archived", (tid,)).fetchone())])

    @app.post("/api/import", dependencies=[Depends(write_guard)])
    async def import_backup(request: Request, u=Depends(current_user)):
        """Import a LabtechDashboard Project Monitoring backup (kind labtech-project-backup); each project becomes a timeline."""
        return await import_doc(await request.json(), u)

    async def import_doc(doc, u):
        if not isinstance(doc, dict) or doc.get("kind") != "labtech-project-backup" or not isinstance(doc.get("projects"), list):
            raise HTTPException(400, "Bukan file backup Project Monitoring")
        made = []
        with db.pool.connection() as c:
            for p in doc["projects"]:
                name = str(p.get("name") or p.get("id") or "Timeline")[:120]
                try:
                    cal = schedule.clean_calendar(p.get("calendar")) if p.get("calendar") else dict(schedule.DEFAULT_CAL)
                except ValueError as e:
                    raise bad(e)
                tid = c.execute("insert into timelines(name, created_by, calendar, currency) values (%s,%s,%s,%s) returning id",
                                (name, u["id"], Jsonb(cal), str(p.get("currency") or "Rp")[:8])).fetchone()["id"]
                try:
                    extra = plan.clean_timeline({k: p[k] for k in ("lead", "budget", "resources", "custom_cols", "workhours", "opts", "status_date") if p.get(k) is not None})
                except (ValueError, TypeError, AttributeError) as e:
                    raise bad(f"{name}: {e}")
                for k, v in extra.items():
                    c.execute(f"update timelines set {k}=%s where id=%s", (Jsonb(v) if k in ("resources", "custom_cols", "workhours", "opts") else v, tid))
                if p.get("planner_plan"):
                    c.execute("update timelines set planner_plan=%s where id=%s", (str(p["planner_plan"])[:64], tid))
                c.execute("insert into members values (%s,%s,'owner')", (tid, u["id"]))

                def fn(ts, tl, src=p.get("tasks") or []):
                    ids = {}
                    for s in src:
                        ids[s.get("uid")] = c.execute("insert into tasks(timeline_id, pos, name, rev, created_by, created_at) values (%s, 1e9, '', 0, %s, now()) returning id", (tid, u["id"])).fetchone()["id"]
                    for s in src:
                        t = plan.blank(None, bool(s.get("milestone")), today())
                        f = {k: s.get(k) for k in plan.TEXT + plan.DATES + plan.MONEY + ("pct", "milestone", "work", "custom") if k in s or (k == "cons" and "constraint" in s)}
                        if f.get("custom") is None:
                            f.pop("custom", None)
                        f["cons"] = s.get("constraint") or ""
                        f["preds"] = [{"id": ids[q["uid"]], "type": q.get("type") or "FS", "lag": q.get("lag") or 0} for q in s.get("preds") or [] if q.get("uid") in ids]
                        try:
                            f = plan.clean_patch({k: v for k, v in f.items() if not (k == "name" and not v)})
                            plan.apply_patch(t, f, tl["calendar"])
                        except (ValueError, TypeError) as e:
                            raise bad(f"{name}: {e}")
                        t.update(id=ids[s.get("uid")], level=int(s.get("level") or 0), version=1)
                        ts.append(t)
                    plan.clamp_levels(ts)
                mutate(c, tid, u, fn, "import", {"from": "labtech-project-backup"})
                made.append(tid)
        return {"ok": True, "timelines": made}

    # plugin for LabtechDashboard: read-only summary with a bearer token
    @app.get("/api/plugin/summary")
    def plugin_summary(request: Request):
        tok = config.read_token()
        if not tok or request.headers.get("authorization") != f"Bearer {tok}":
            raise HTTPException(401, "Token plugin tidak valid")
        with db.pool.connection() as c:
            out = []
            for t in c.execute("select id, name, currency, rev, budget, lead, resources, workhours, opts from timelines where not archived order by name").fetchall():
                t = row(t)
                out.append({**{k: t[k] for k in ("id", "name", "currency", "rev")}, "summary": plan.summary(load_tasks(c, t["id"]), today(), t)})
        return {"timelines": out, "today": today()}

    # realtime
    @app.websocket("/ws/{tid}")
    async def ws(websocket: WebSocket, tid: int):
        got = auth.verify(websocket.cookies.get(COOKIE, ""), app.state.key)
        if not got:
            await websocket.close(code=4401)
            return
        with db.pool.connection() as c:
            u = c.execute("select id, username, name, is_admin, active from users where id=%s", (got[0],)).fetchone()
            if not u or not u["active"] or not role_of(c, tid, u):
                await websocket.close(code=4403)
                return
        await websocket.accept()
        hub.join(tid, websocket)
        cid = f"{u['id']}-{id(websocket)}"
        try:
            while True:
                msg = json.loads(await websocket.receive_text())
                if "focus" in msg:  # presence: who has this timeline open and which task they are editing
                    body = {"type": "presence", "cid": cid, "user": u["name"] or u["username"], "focus": msg.get("focus"), "at": time.time()}
                    with db.pool.connection() as c:
                        notify(c, tid, body)
        except (WebSocketDisconnect, ValueError, RuntimeError):
            pass
        finally:
            hub.leave(tid, websocket)
            try:
                with db.pool.connection() as c:
                    notify(c, tid, {"type": "presence", "cid": cid, "gone": True})
            except Exception:
                pass


def _keep_owner(c, tid):
    if not c.execute("select 1 from members where timeline_id=%s and role='owner'", (tid,)).fetchone():
        raise HTTPException(400, "Timeline harus punya minimal satu owner")


app = None


def get_app():
    global app
    if app is None:
        app = create_app()
    return app
