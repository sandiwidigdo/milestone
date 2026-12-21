"""Email reminders: SMTP settings, test mail and a daily digest of late and due-soon tasks.

Like Microsoft Planner ("a task assigned to me is late, due today, or due in the next 7 days"): each person gets at most
one email a day listing their tasks. A task belongs to the people named in its PIC field (username, name or email,
comma-separated); a task without a matching PIC goes to the owners of the timeline. Only members of the timeline with
an email address get mail. The SMTP password lives in the data folder (mode 0600), never in the database or git.
"""
import datetime as dt
import html
import json
import os
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr

from . import config, oauth, plan

DEFAULTS = {"enabled": False, "host": "smtp.office365.com", "port": 587, "security": "starttls", "username": "",
            "sender": "", "sender_name": "Milestone", "hour": 7, "days_ahead": 7, "late": True, "soon": True,
            "base_url": "", "auth": "password", "tenant": "", "client_id": "", "oauth_flow": "device"}
PW_FILE = os.path.join(config.DATA, "smtp_password")


def get(c):
    r = c.execute("select value from settings where key='email'").fetchone()
    s = {**DEFAULTS, **(r["value"] if r else {})}
    s["password_set"] = os.path.exists(PW_FILE)
    s.update(oauth.status(s))
    return s


def save(c, b):
    s = {k: v for k, v in get(c).items() if k in DEFAULTS}
    for k, d in DEFAULTS.items():
        if k in b:
            v = b[k]
            s[k] = bool(v) if isinstance(d, bool) else int(v) if isinstance(d, int) else str(v).strip()[:200]
    if s["security"] not in ("starttls", "ssl", "none"):
        raise ValueError("Keamanan harus starttls, ssl atau none")
    if s["auth"] not in ("password", "oauth") or s["oauth_flow"] not in ("device", "app"):
        raise ValueError("Metode login harus password atau oauth (device / app)")
    if not (0 <= s["hour"] <= 23 and 0 <= s["days_ahead"] <= 60 and 1 <= s["port"] <= 65535):
        raise ValueError("Jam 0-23, hari 0-60, port 1-65535")
    c.execute("insert into settings(key, value) values ('email', %s) on conflict (key) do update set value=excluded.value",
              (json.dumps(s),))
    if b.get("password"):
        os.makedirs(config.DATA, exist_ok=True)
        fd = os.open(PW_FILE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(str(b["password"]))
    if b.get("client_secret"):
        oauth.save_secret(b["client_secret"])
    oauth.forget_cache()
    return get(c)


def send(s, to, subject, text, body_html):
    if not s.get("host") or not s.get("sender"):
        raise ValueError("Isi server SMTP dan alamat pengirim dulu")
    m = EmailMessage()
    m["Subject"], m["From"], m["To"] = subject, formataddr((s.get("sender_name") or "Milestone", s["sender"])), to
    m.set_content(text)
    m.add_alternative(body_html, subtype="html")
    pw = open(PW_FILE).read() if os.path.exists(PW_FILE) else ""
    ctx = ssl.create_default_context()
    cls = smtplib.SMTP_SSL if s["security"] == "ssl" else smtplib.SMTP
    kw = {"context": ctx} if s["security"] == "ssl" else {}
    with cls(s["host"], int(s["port"]), timeout=20, **kw) as smtp:
        if s["security"] == "starttls":
            smtp.starttls(context=ctx)
        if s.get("auth") == "oauth":
            user = s.get("username") or s["sender"]
            tok = oauth.token(s)
            smtp.ehlo()
            smtp.auth("XOAUTH2", lambda challenge=None: oauth.xoauth2(user, tok), initial_response_ok=True)
        elif s.get("username"):
            smtp.login(s["username"], pw)
        smtp.send_message(m)


def test(c, to):
    s = get(c)
    send(s, to, "Tes email Milestone", "Email tes dari Milestone berhasil terkirim.",
         "<p>Email tes dari <b>Milestone</b> berhasil terkirim.</p>")


def _owners_of(task, users_by_key, owners):
    names = [p.strip().lower() for p in (task.get("resource") or "").replace(";", ",").split(",") if p.strip()]
    hit = {users_by_key[n] for n in names if n in users_by_key}
    return hit or set(owners)


def collect(c, today, days_ahead, want_late=True, want_soon=True):
    """{user_id: {"user": row, "items": [(timeline, task, kind)]}} for every member with an email."""
    t0, t1 = today.isoformat(), (today + dt.timedelta(days=days_ahead)).isoformat()
    out = {}
    tls = c.execute("select id, name from timelines where not archived").fetchall()
    for tl in tls:
        mem = c.execute("select u.id, u.username, u.name, u.email, m.role from members m join users u on u.id=m.user_id"
                        " where m.timeline_id=%s and u.active and coalesce((u.prefs->>'digest')::boolean, true)", (tl["id"],)).fetchall()
        keys = {}
        for u in mem:
            for k in (u["username"], u["name"], u["email"]):
                if k:
                    keys[k.strip().lower()] = u["id"]
        owners = [u["id"] for u in mem if u["role"] == "owner"]
        by_id = {u["id"]: u for u in mem}
        tasks = c.execute("select id, name, wbs, start, finish, pct, status, resource, milestone, parent from tasks"
                          " where timeline_id=%s and not deleted and not parent and finish is not null and finish <= %s",
                          (tl["id"], t1)).fetchall()
        for t in tasks:
            t = {**t, "start": t["start"] and t["start"].isoformat(), "finish": t["finish"].isoformat()}
            st = plan.task_state(t, t0)
            if st == "done":
                continue
            kind = "late" if st == "late" else "today" if t["finish"] == t0 else "soon"
            if (kind == "late" and not want_late) or (kind != "late" and not want_soon):
                continue
            for uid in _owners_of(t, keys, owners):
                u = by_id.get(uid)
                if u and u["email"]:
                    out.setdefault(uid, {"user": u, "items": []})["items"].append((tl, t, kind))
    return out


LABEL = {"late": "Terlambat", "today": "Jatuh tempo hari ini", "soon": "Segera jatuh tempo"}


def digest(user, items, base_url, days_ahead):
    order = {"late": 0, "today": 1, "soon": 2}
    items = sorted(items, key=lambda x: (order[x[2]], x[1]["finish"]))
    n = {k: sum(1 for i in items if i[2] == k) for k in order}
    subject = f"Milestone: {n['late']} terlambat, {n['today'] + n['soon']} segera jatuh tempo"
    lines, rows = [], []
    for tl, t, kind in items:
        link = f"{base_url.rstrip('/')}/#/t/{tl['id']}" if base_url else ""
        lines.append(f"- [{LABEL[kind]}] {tl['name']} / {t['wbs']} {t['name']} - selesai {t['finish']} ({int(t['pct'] or 0)}%) {link}")
        color = "#ef4444" if kind == "late" else "#f59e0b" if kind == "today" else "#0369a1"
        name = html.escape(f"{t['wbs']} {t['name']}")
        rows.append(f"<tr><td style='padding:6px 8px;color:{color};font-weight:600'>{LABEL[kind]}</td>"
                    f"<td style='padding:6px 8px'>{html.escape(tl['name'])}</td>"
                    f"<td style='padding:6px 8px'>{f'<a href={chr(34)}{html.escape(link)}{chr(34)}>{name}</a>' if link else name}</td>"
                    f"<td style='padding:6px 8px'>{t['finish']}</td><td style='padding:6px 8px;text-align:right'>{int(t['pct'] or 0)}%</td></tr>")
    hello = html.escape(user["name"] or user["username"])
    text = f"Halo {user['name'] or user['username']},\n\nTugas Anda yang terlambat atau jatuh tempo dalam {days_ahead} hari:\n" + "\n".join(lines)
    body = (f"<div style='font-family:Segoe UI,Arial,sans-serif;color:#0f172a'><p>Halo {hello},</p>"
            f"<p>Tugas Anda yang terlambat atau jatuh tempo dalam {days_ahead} hari:</p>"
            "<table style='border-collapse:collapse;font-size:14px'><tr style='background:#0f172a;color:#fff'>"
            "<th style='padding:6px 8px;text-align:left'>Status</th><th style='padding:6px 8px;text-align:left'>Timeline</th>"
            "<th style='padding:6px 8px;text-align:left'>Tugas</th><th style='padding:6px 8px;text-align:left'>Selesai</th>"
            "<th style='padding:6px 8px'>%</th></tr>" + "".join(rows) + "</table>"
            "<p style='color:#64748b;font-size:12px'>Email otomatis dari Milestone, sekali sehari.</p></div>")
    return subject, text, body


def run(pool, today=None, force=False):
    """Send today's digests once per person (mail_log guards against repeats and several workers). Returns the count."""
    today = today or dt.date.today()
    with pool.connection() as c:
        s = get(c)
        if not s["enabled"] and not force:
            return 0
        if not force and dt.datetime.now().hour < s["hour"]:
            return 0
        found = collect(c, today, s["days_ahead"], s["late"], s["soon"])
    sent, errors = 0, []
    for uid, d in found.items():
        with pool.connection() as c:
            got = c.execute("insert into mail_log(user_id, day) values (%s,%s) on conflict do nothing returning user_id",
                            (uid, today)).fetchone()
            if not got and not force:
                continue
            try:
                send(s, d["user"]["email"], *digest(d["user"], d["items"], s["base_url"], s["days_ahead"]))
                sent += 1
            except Exception as e:  # not sent: try again at the next check
                c.rollback()
                errors.append(f"{d['user']['username']}: {e}")
    if errors and force:
        raise RuntimeError("; ".join(errors[:3]))
    return sent
