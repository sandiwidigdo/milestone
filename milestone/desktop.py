"""Desktop control panel (tkinter), opened by "Milestone Panel.app" (macOS) or "Milestone Panel.bat" (Windows).

Start / stop the server, open Milestone, manage accounts, change the admin password, port, trust the certificate,
language Indonesia / English. Runs on the computer that hosts Milestone; it talks to the database directly.
Run: python -m milestone desktop
"""
import os
import socket
import subprocess
import sys
import threading
import tkinter as tk
import webbrowser
from tkinter import messagebox, simpledialog, ttk

from . import config, db, panel

TEXT = {
    "id": {"checking": "Memeriksa…", "running": "● Server berjalan", "stopped": "○ Server berhenti", "lan": "PC lain: ",
           "start": "▶  Start server", "stop": "■  Stop server", "restart": "↻  Restart server", "open": "Buka Milestone",
           "users": "Kelola akun", "pw_admin": "Ganti password admin", "port": "Port", "save_port": "Simpan port",
           "trust": "Percayai sertifikat", "lang": "Bahasa", "log": "Lihat log", "busy": "Sedang diproses…",
           "port_saved": "Port disimpan. Restart server agar berlaku.", "port_bad": "Port harus 1024 - 65535",
           "trusted": "Sertifikat dipercaya di Mac ini (browser perlu dibuka ulang).", "no_cert": "Sertifikat dibuat saat server pertama kali dinyalakan.",
           "add": "Tambah akun", "reset": "Ganti password", "toggle": "Aktif / nonaktif", "admin": "Admin ya / tidak",
           "username": "Username", "name": "Nama", "password": "Password (min 8)", "role": "Peran", "status": "Status",
           "active": "aktif", "inactive": "nonaktif", "pick": "Pilih satu akun dulu", "new_pw": "Password baru (min 8) untuk ",
           "done": "Selesai", "no_admin": "Belum ada akun admin. Buat lewat Kelola akun (centang admin).", "pick_admin": "Akun admin",
           "admin_check": "admin", "close": "Tutup", "db_err": "Database tidak bisa dibuka: "},
    "en": {"checking": "Checking…", "running": "● Server running", "stopped": "○ Server stopped", "lan": "Other PCs: ",
           "start": "▶  Start server", "stop": "■  Stop server", "restart": "↻  Restart server", "open": "Open Milestone",
           "users": "Manage accounts", "pw_admin": "Change admin password", "port": "Port", "save_port": "Save port",
           "trust": "Trust certificate", "lang": "Language", "log": "View log", "busy": "Working…",
           "port_saved": "Port saved. Restart the server to apply it.", "port_bad": "Port must be 1024 - 65535",
           "trusted": "Certificate trusted on this Mac (reopen the browser).", "no_cert": "The certificate is made when the server first starts.",
           "add": "Add account", "reset": "Change password", "toggle": "Active / inactive", "admin": "Admin yes / no",
           "username": "Username", "name": "Name", "password": "Password (min 8)", "role": "Role", "status": "Status",
           "active": "active", "inactive": "inactive", "pick": "Select an account first", "new_pw": "New password (min 8) for ",
           "done": "Done", "no_admin": "No admin account yet. Create one in Manage accounts (tick admin).", "pick_admin": "Admin account",
           "admin_check": "admin", "close": "Close", "db_err": "Cannot open the database: "},
}


def lang():
    return config.local().get("panel_lang", "id")


def t(key):
    return TEXT[lang()][key]


def lan_ip():
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except OSError:
        return "127.0.0.1"


class Users(tk.Toplevel):
    def __init__(self, master):
        super().__init__(master)
        self.title(t("users"))
        f = ttk.Frame(self, padding=12)
        f.grid(sticky="nsew")
        cols = ("username", "name", "role", "status")
        self.tree = ttk.Treeview(f, columns=cols, show="headings", height=12)
        for c, w in zip(cols, (140, 180, 70, 80)):
            self.tree.heading(c, text=t(c))
            self.tree.column(c, width=w)
        self.tree.grid(row=0, column=0, columnspan=4, sticky="nsew")
        for i, (k, cmd) in enumerate((("reset", self.reset), ("toggle", lambda: self.flip("active")), ("admin", lambda: self.flip("is_admin")), ("close", self.destroy))):
            ttk.Button(f, text=t(k), command=cmd).grid(row=1, column=i, padx=3, pady=6, sticky="ew")
        add = ttk.LabelFrame(f, text=t("add"), padding=8)
        add.grid(row=2, column=0, columnspan=4, sticky="ew")
        self.v = {k: tk.StringVar() for k in ("username", "name", "password")}
        for i, k in enumerate(("username", "name", "password")):
            ttk.Label(add, text=t(k)).grid(row=0, column=i, sticky="w")
            ttk.Entry(add, textvariable=self.v[k], show="•" if k == "password" else "", width=18).grid(row=1, column=i, padx=3)
        self.adm = tk.BooleanVar()
        ttk.Checkbutton(add, text=t("admin_check"), variable=self.adm).grid(row=1, column=3, padx=4)
        ttk.Button(add, text=t("add"), command=self.add).grid(row=1, column=4)
        self.load()

    def load(self):
        self.tree.delete(*self.tree.get_children())
        for u in panel.users():
            self.tree.insert("", "end", iid=str(u["id"]), values=(u["username"], u["name"], "admin" if u["is_admin"] else "", t("active") if u["active"] else t("inactive")))

    def sel(self):
        s = self.tree.selection()
        if not s:
            messagebox.showinfo("Milestone", t("pick"), parent=self)
        return int(s[0]) if s else None

    def _do(self, form):
        try:
            messagebox.showinfo("Milestone", panel.act(form), parent=self)
        except Exception as e:  # shown to the person at the panel
            messagebox.showerror("Milestone", str(e), parent=self)
        self.load()

    def add(self):
        self._do({"a": "add", **{k: v.get() for k, v in self.v.items()}, "is_admin": "on" if self.adm.get() else ""})
        for v in self.v.values():
            v.set("")

    def reset(self):
        uid = self.sel()
        if uid is None:
            return
        name = self.tree.item(str(uid))["values"][0]
        pw = simpledialog.askstring("Milestone", t("new_pw") + str(name), show="•", parent=self)
        if pw:
            self._do({"a": "pw", "id": uid, "password": pw})

    def flip(self, what):
        uid = self.sel()
        if uid is not None:
            self._do({"a": "toggle" if what == "active" else "admin", "id": uid})


class Panel(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Milestone")
        self.resizable(False, False)
        self.build()
        try:
            self.createcommand("tk::mac::ReopenApplication", self.front)
        except tk.TclError:
            pass
        self.after(150, self.front)
        self.after(900, self.front)
        self.tick()

    def tick(self):
        self.refresh()
        self.after(3000, self.tick)

    def front(self):
        self.deiconify()
        self.state("normal")
        self.lift()
        self.attributes("-topmost", True)
        self.after(300, lambda: self.attributes("-topmost", False))
        self.focus_force()

    def build(self):
        for w in self.winfo_children():
            if not isinstance(w, tk.Toplevel):
                w.destroy()
        f = ttk.Frame(self, padding=18)
        f.grid()
        ttk.Label(f, text="Milestone", font=("", 16, "bold")).grid(row=0, column=0, sticky="w")
        lr = ttk.Frame(f)
        lr.grid(row=0, column=1, sticky="e")
        ttk.Label(lr, text=t("lang")).grid(row=0, column=0, padx=(0, 6))
        self.lang_box = ttk.Combobox(lr, state="readonly", width=12, values=["Indonesia", "English"])
        self.lang_box.set("English" if lang() == "en" else "Indonesia")
        self.lang_box.bind("<<ComboboxSelected>>", self.set_lang)
        self.lang_box.grid(row=0, column=1)
        self.status = ttk.Label(f, text=t("checking"))
        self.status.grid(row=1, column=0, columnspan=2, sticky="w", pady=(4, 2))
        self.addr = ttk.Label(f, text="", foreground="gray")
        self.addr.grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 12))
        self.btn = {}
        for i, (k, cmd) in enumerate((("start", self.do_start), ("stop", self.do_stop), ("restart", self.do_restart), ("open", self.do_open),
                                      ("users", lambda: Users(self)), ("pw_admin", self.do_admin_pw))):
            b = ttk.Button(f, text=t(k), command=cmd, width=26)
            b.grid(row=3 + i // 2, column=i % 2, padx=4, pady=4)
            self.btn[k] = b
        row = ttk.Frame(f)
        row.grid(row=6, column=0, columnspan=2, sticky="w", padx=4, pady=(10, 0))
        ttk.Label(row, text=t("port")).grid(row=0, column=0, padx=(0, 6))
        self.port = tk.StringVar(value=str(config.local().get("port") or config.PORT))
        ttk.Spinbox(row, from_=1024, to=65535, width=7, textvariable=self.port).grid(row=0, column=1)
        ttk.Button(row, text=t("save_port"), command=self.do_port).grid(row=0, column=2, padx=6)
        ttk.Button(row, text=t("trust"), command=self.do_trust).grid(row=0, column=3)
        ttk.Button(row, text=t("log"), command=self.do_log).grid(row=0, column=4, padx=6)
        self.note = ttk.Label(f, text="", foreground="gray", wraplength=460)
        self.note.grid(row=7, column=0, columnspan=2, sticky="w", pady=(8, 0))
        self.refresh()

    def set_lang(self, _e=None):
        config.set_local(panel_lang="en" if self.lang_box.get() == "English" else "id")
        self.build()

    def port_now(self):
        return int(config.local().get("port") or config.PORT)

    def refresh(self):
        on = bool(panel.running())
        if not hasattr(self, "status") or not self.status.winfo_exists():
            return
        self.status.config(text=t("running") if on else t("stopped"), foreground="#10b981" if on else "#ef4444")
        self.addr.config(text=f"https://localhost:{self.port_now()}   ·   {t('lan')}https://{lan_ip()}:{self.port_now()}" if on else "")
        self.btn["start"].state(["disabled"] if on else ["!disabled"])
        for k in ("stop", "restart", "open"):
            self.btn[k].state(["!disabled"] if on else ["disabled"])

    def _run(self, fn):
        """Run fn in a thread; the result is picked up by the Tk main loop (Tk may only be touched from it)."""
        self.note.config(text=t("busy"))
        for b in self.btn.values():
            b.state(["disabled"])
        box = []

        def go():
            try:
                box.append(fn())
            except Exception as e:  # shown in the panel
                box.append(str(e))
        threading.Thread(target=go, daemon=True).start()

        def poll():
            if box:
                self.note.config(text=box[0])
                self.refresh()
            else:
                self.after(150, poll)
        self.after(150, poll)

    def do_start(self):
        self._run(lambda: panel.start(env={"MILESTONE_PORT": str(self.port_now())}))

    def do_stop(self):
        self._run(panel.stop)

    def do_restart(self):
        self._run(lambda: (panel.stop(), panel.start(env={"MILESTONE_PORT": str(self.port_now())}))[1])

    def do_open(self):
        webbrowser.open(f"https://localhost:{self.port_now()}")

    def do_port(self):
        try:
            p = int(self.port.get())
            if not 1024 <= p <= 65535:
                raise ValueError
        except ValueError:
            return self.note.config(text=t("port_bad"))
        config.set_local(port=p)
        self.note.config(text=t("port_saved"))

    def do_trust(self):
        crt = os.path.join(config.DATA, "tls.crt")
        if not os.path.exists(crt):
            return self.note.config(text=t("no_cert"))
        if sys.platform == "darwin":
            cmd = ["security", "add-trusted-cert", "-r", "trustRoot", "-k", os.path.expanduser("~/Library/Keychains/login.keychain-db"), crt]
        else:
            cmd = ["certutil", "-user", "-addstore", "Root", crt]
        r = subprocess.run(cmd, capture_output=True, text=True)
        self.note.config(text=t("trusted") if r.returncode == 0 else (r.stderr or r.stdout).strip()[:200])

    def do_log(self):
        if os.path.exists(panel.LOG):
            subprocess.run(["open" if sys.platform == "darwin" else "notepad", panel.LOG])

    def do_admin_pw(self):
        admins = [u for u in panel.users() if u["is_admin"] and u["active"]]
        if not admins:
            return messagebox.showinfo("Milestone", t("no_admin"), parent=self)
        u = admins[0]
        if len(admins) > 1:
            name = simpledialog.askstring("Milestone", f"{t('pick_admin')}: " + ", ".join(a["username"] for a in admins), parent=self)
            u = next((a for a in admins if a["username"] == (name or "").strip().lower()), None)
            if not u:
                return
        pw = simpledialog.askstring("Milestone", t("new_pw") + u["username"], show="•", parent=self)
        if pw:
            try:
                messagebox.showinfo("Milestone", panel.act({"a": "pw", "id": u["id"], "password": pw}), parent=self)
            except Exception as e:  # shown to the person at the panel
                messagebox.showerror("Milestone", str(e), parent=self)


def main():
    try:
        db.open_pool()
    except Exception as e:  # PostgreSQL not running: say so instead of a traceback
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("Milestone", t("db_err") + str(e))
        return
    Panel().mainloop()


if __name__ == "__main__":
    main()

