"""Email reminders: settings, recipients by PIC, daily digest once per person (SMTP replaced by a fake)."""
import datetime as dt

from milestone import mailer, main
from test_api import H, app, client  # noqa: F401  (fixture)


def test_reminders(app, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setattr(mailer, "PW_FILE", str(tmp_path / "pw"))
    sent = []
    monkeypatch.setattr(mailer, "send", lambda s, to, subject, text, body: sent.append((to, subject, text)))
    admin, ana = client(app, "admin"), client(app, "ana")
    assert ana.get("/api/settings/email").status_code == 403
    r = admin.put("/api/settings/email", json={"enabled": True, "sender": "pengirim@example.com", "password": "rahasia",
                                                "days_ahead": 7, "hour": 0}, headers=H).json()
    assert r["password_set"] and "password" not in r and r["host"] == "smtp.office365.com"
    assert admin.put("/api/settings/email", json={"security": "x"}, headers=H).status_code == 400
    assert ana.put("/api/me/email", json={"email": "salah"}, headers=H).status_code == 400
    assert ana.put("/api/me/email", json={"email": "ana@example.com"}, headers=H).status_code == 200
    users = {u["username"]: u["id"] for u in admin.get("/api/users").json()}
    admin.patch(f"/api/users/{users['budi']}", json={"email": "budi@example.com"}, headers=H)
    tid = ana.post("/api/timelines", json={"name": "Project A"}, headers=H).json()["id"]
    ana.put(f"/api/timelines/{tid}/members", json={"username": "budi", "role": "editor"}, headers=H)
    today = dt.date.today()
    day = lambda n: (today + dt.timedelta(days=n)).isoformat()  # noqa: E731
    for name, start, dur, pic, pct in (("Task late", day(-20), 3, "budi", 0), ("Task soon", day(1), 1, "", 0),
                                       ("Task far", day(30), 3, "budi", 0), ("Task done", day(-20), 3, "budi", 100)):
        ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": name, "start": start, "duration": dur, "resource": pic, "pct": pct}}, headers=H)
    assert mailer.run(main.db.pool, today) == 2
    got = {to: text for to, _s, text in sent}
    assert "Task late" in got["budi@example.com"] and "Task soon" not in got["budi@example.com"]
    assert "Task soon" in got["ana@example.com"]  # no PIC: to the owner
    assert all("Task far" not in t and "Task done" not in t for t in got.values())
    assert mailer.run(main.db.pool, today) == 0  # once a day
    assert admin.post("/api/settings/email/test", json={"to": "x@example.com"}, headers=H).json()["to"] == "x@example.com"
