"""Browser control panel (backup of the desktop panel) on this computer only (127.0.0.1): start / stop the server, manage accounts, change passwords.

Opened with `python -m milestone panel-web`. It listens on 127.0.0.1 only and
every request must carry the random token in the URL it opened with, so other people on the network cannot use it.
"""
import html
import json
import os
import secrets
import signal
import subprocess
import sys
import time
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import auth, config, db

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PID = os.path.join(config.DATA, "server.pid")
LOG = os.path.join(config.DATA, "server.log")
TOKEN = secrets.token_urlsafe(24)


def running():
    try:
        pid = int(open(PID).read())
        os.kill(pid, 0)
        return pid
    except (OSError, ValueError):
        return None


def start(env=None):
    if running():
        return "Server sudah berjalan"
    os.makedirs(config.DATA, exist_ok=True)
    log = open(LOG, "a")
    p = subprocess.Popen([sys.executable, "-m", "milestone"], cwd=ROOT, env={**os.environ, **(env or {})}, stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
    with open(PID, "w") as f:
        f.write(str(p.pid))
    time.sleep(2)
    return "Server dinyalakan" if p.poll() is None else "Server gagal menyala, lihat log"


def stop():
    pid = running()
    if not pid:
        return "Server tidak berjalan"
    os.killpg(os.getpgid(pid), signal.SIGTERM)
    for _ in range(30):
        try:
            os.waitpid(pid, os.WNOHANG)  # reap it when this panel started it (otherwise it stays a zombie)
        except ChildProcessError:
            pass
        if not running():
            break
        time.sleep(0.2)
    try:
        os.remove(PID)
    except OSError:
        pass
    return "Server dimatikan"


def users():
    with db.pool.connection() as c:
        return c.execute("select id, username, name, is_admin, active from users order by is_admin desc, username").fetchall()


def act(form):
    a = form.get("a")
    with db.pool.connection() as c:
        if a == "add":
            name = form.get("username", "").strip().lower()
            if not name:
                raise ValueError("Username wajib diisi")
            c.execute("insert into users(username, name, pw, is_admin) values (%s,%s,%s,%s)",
                      (name, form.get("name", "").strip(), auth.hash_pw(form.get("password", "")), form.get("is_admin") == "on"))
            return f"Akun {name} dibuat"
        uid = int(form.get("id", 0))
        if a == "pw":
            c.execute("update users set pw=%s where id=%s", (auth.hash_pw(form.get("password", "")), uid))
            return "Password diganti (sesi lama akun itu berakhir)"
        if a == "toggle":
            c.execute("update users set active = not active where id=%s", (uid,))
            return "Status akun diubah"
        if a == "admin":
            c.execute("update users set is_admin = not is_admin where id=%s", (uid,))
            return "Hak admin diubah"
    raise ValueError("Aksi tidak dikenal")


CSS = """body{font:14px system-ui;margin:0;background:#f8fafc;color:#0f172a}header{background:#0f172a;color:#f8fafc;padding:14px 20px;display:flex;gap:12px;align-items:center}
.logo{background:#0ea5e9;color:#fff;border-radius:7px;width:28px;height:28px;display:inline-grid;place-items:center;font-weight:700}main{max-width:900px;margin:0 auto;padding:16px}
.card{background:#fff;border:1px solid #e2e8f0;border-radius:12px;padding:16px;margin-bottom:14px}button{font:inherit;border-radius:8px;border:1px solid #0ea5e9;background:#0ea5e9;color:#fff;padding:7px 14px;cursor:pointer}
button:disabled{opacity:.4;cursor:not-allowed}button.g{background:#f1f5f9;color:#0f172a;border-color:#e2e8f0}button.r{background:#ef4444;border-color:#ef4444}input{font:inherit;padding:6px 8px;border:1px solid #e2e8f0;border-radius:8px}
table{width:100%;border-collapse:collapse}th{background:#0f172a;color:#fff;text-align:left;padding:7px}td{padding:7px;border-bottom:1px solid #e2e8f0}form{display:inline}.ok{color:#10b981}.bad{color:#ef4444}.msg{padding:8px 12px;border-radius:8px;background:#e0f2fe;color:#0369a1}"""


def page(msg=""):
    pid = running()
    rows = "".join(
        f"<tr><td>{html.escape(u['username'])}</td><td>{html.escape(u['name'])}</td><td>{'admin' if u['is_admin'] else ''}</td>"
        f"<td class='{'ok' if u['active'] else 'bad'}'>{'aktif' if u['active'] else 'nonaktif'}</td><td>"
        f"<form method=post><input type=hidden name=a value=pw><input type=hidden name=id value={u['id']}><input type=password name=password placeholder='password baru' minlength=8 required aria-label='Password baru {html.escape(u['username'])}'> <button class=g>Ganti password</button></form> "
        f"<form method=post><input type=hidden name=a value=toggle><input type=hidden name=id value={u['id']}><button class=g>{'Nonaktifkan' if u['active'] else 'Aktifkan'}</button></form> "
        f"<form method=post><input type=hidden name=a value=admin><input type=hidden name=id value={u['id']}><button class=g>{'Cabut admin' if u['is_admin'] else 'Jadikan admin'}</button></form></td></tr>"
        for u in users())
    url = f"https://{'localhost'}:{config.PORT}"
    return f"""<!doctype html><html lang=id><meta charset=utf-8><title>Panel Milestone</title><style>{CSS}</style><body>
<header><span class=logo>M</span><strong>Panel Milestone</strong><span style="flex:1"></span><span>hanya di komputer ini</span></header><main>
{f'<p class=msg>{html.escape(msg)}</p>' if msg else ''}
<div class=card><h2>Server</h2><p>Status: {f'<b class=ok>berjalan</b> (PID {pid}) · <a href="{url}" target=_blank rel=noopener>{url}</a>' if pid else '<b class=bad>mati</b>'}</p>
<form method=post><input type=hidden name=a value=start><button {'disabled' if pid else ''}>Nyalakan server</button></form>
<form method=post><input type=hidden name=a value=stop><button class=r {'' if pid else 'disabled'}>Matikan server</button></form>
<form method=post><input type=hidden name=a value=restart><button class=g>Restart</button></form>
<p style="color:#64748b">Log: {html.escape(LOG)}</p></div>
<div class=card><h2>Tambah akun</h2><form method=post><input type=hidden name=a value=add>
<input name=username placeholder=username required aria-label=Username> <input name=name placeholder=Nama aria-label=Nama> <input type=password name=password placeholder="password (min 8)" minlength=8 required aria-label=Password>
<label><input type=checkbox name=is_admin> admin</label> <button>Tambah</button></form></div>
<div class=card><h2>Akun dan password</h2><p style="color:#64748b">Ganti password admin di baris akun admin. Akun tidak dihapus, hanya dinonaktifkan.</p>
<table><tr><th>Username</th><th>Nama</th><th>Peran</th><th>Status</th><th>Aksi</th></tr>{rows}</table></div></main></body></html>"""


class H(BaseHTTPRequestHandler):
    def _ok(self):
        q = urllib.parse.urlparse(self.path)
        return urllib.parse.parse_qs(q.query).get("t", [""])[0] == TOKEN

    def _send(self, body, code=200):
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        self._send(page() if self._ok() else "Buka panel lewat Milestone Panel.command", 200 if self._ok() else 403)

    def do_POST(self):
        if not self._ok() or self.headers.get("Origin", "null") not in ("null", f"http://127.0.0.1:{self.server.server_port}"):
            return self._send("Ditolak", 403)
        form = {k: v[0] for k, v in urllib.parse.parse_qs(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()).items()}
        try:
            a = form.get("a")
            msg = start() if a == "start" else stop() if a == "stop" else (stop(), start())[1] if a == "restart" else act(form)
        except Exception as e:  # shown to the person at the panel
            msg = f"Gagal: {e}"
        self._send(page(msg))

    def log_message(self, *a):
        pass


def main(port=8450):
    db.open_pool()
    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    url = f"http://127.0.0.1:{srv.server_port}/?t={TOKEN}"
    print(f"Panel Milestone: {url}\n(tutup jendela ini untuk menutup panel; server Milestone tetap berjalan)")
    webbrowser.open(url)
    srv.serve_forever()


if __name__ == "__main__":
    main(json.loads(sys.argv[1]) if len(sys.argv) > 1 else 8450)
