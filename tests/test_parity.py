"""Gantt Excel / Gantt Studio parity: project fields, resource cost, work and custom columns, JSON backup and restore."""
import datetime as dt

from milestone import plan
from test_api import H, app, client  # noqa: F401  (fixture)


def test_est_cost_rules():
    tl = {"resources": [{"name": "Teknisi A", "rate": 10000}, {"name": "Teknisi B", "rate": 5000}], "workhours": {"start": "08:00", "end": "16:00"}}
    assert plan.day_hours(tl) == 8
    t = {"resource": "teknisi a, Teknisi B", "duration": 2, "fcost": 1000, "work": None, "milestone": False}
    assert plan.est_cost(t, tl) == 1000 + 15000 * 16  # duration x 8 h
    assert plan.est_cost({**t, "work": 3}, tl) == 1000 + 15000 * 3
    assert plan.est_cost({**t, "milestone": True}, tl) == 1000
    assert plan.est_cost({"fcost": 7}, None) == 7


def test_clean_timeline_and_patch():
    out = plan.clean_timeline({"lead": " Ana ", "budget": "1500", "resources": [{"name": "X", "rate": "2"}, {"name": "x"}, {"name": ""}],
                               "custom_cols": ["PO", "PO", " "], "workhours": {"start": "7:30", "end": "16:00"}})
    assert out == {"lead": "Ana", "budget": 1500.0, "resources": [{"name": "X", "rate": 2.0, "dept": ""}], "custom_cols": ["PO"],
                   "workhours": {"start": "07:30", "end": "16:00"}}
    for bad in ({"budget": -1}, {"custom_cols": [str(i) for i in range(21)]}, {"workhours": {"start": "10:00", "end": "09:00"}}, {"resources": [{"name": "a", "rate": -1}]}):
        try:
            plan.clean_timeline(bad)
            raise AssertionError(bad)
        except ValueError:
            pass
    assert plan.clean_patch({"work": "4.5", "custom": {"PO": " 12 ", "kosong": ""}}) == {"work": 4.5, "custom": {"PO": "12"}}


def test_settings_backup_restore(app):  # noqa: F811
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "Proyek X"}, headers=H).json()["id"]
    r = ana.patch(f"/api/timelines/{tid}", json={"lead": "Ana", "budget": 100000, "custom_cols": ["PO"],
                                                  "resources": [{"name": "Teknisi A", "rate": 1000}]}, headers=H)
    assert r.status_code == 200
    assert ana.patch(f"/api/timelines/{tid}", json={"budget": -5}, headers=H).status_code == 400
    d0 = dt.date.today().isoformat()
    a = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Task 1", "start": d0, "duration": 2, "resource": "Teknisi A",
                                                                  "work": 10, "custom": {"PO": "PO-1"}, "fcost": 500}}, headers=H).json()
    tl = ana.get(f"/api/timelines/{tid}").json()
    t = next(x for x in tl["tasks"] if x["name"] == "Task 1")
    assert tl["lead"] == "Ana" and tl["custom_cols"] == ["PO"] and t["work"] == 10 and t["custom"] == {"PO": "PO-1"} and a["ok"]
    s = next(x for x in ana.get("/api/timelines").json()["timelines"] if x["id"] == tid)["summary"]
    assert s["ecost"] == 500 + 1000 * 10 and s["budget"] == 100000 and s["lead"] == "Ana"
    doc = ana.get(f"/api/timelines/{tid}/backup").json()
    assert doc["kind"] == "labtech-project-backup" and doc["projects"][0]["tasks"][0]["custom"] == {"PO": "PO-1"}
    new = ana.post("/api/import", json=doc, headers=H).json()["timelines"][0]
    back = ana.get(f"/api/timelines/{new}").json()
    t2 = next(x for x in back["tasks"] if x["name"] == "Task 1")
    assert new != tid and back["lead"] == "Ana" and back["resources"][0]["rate"] == 1000 and t2["work"] == 10 and t2["custom"] == {"PO": "PO-1"}
    assert len(ana.get("/api/backup").json()["projects"]) >= 2


def test_project_options_and_copy(app):  # noqa: F811
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "Opsi"}, headers=H).json()["id"]
    d0 = dt.date(2026, 3, 2).isoformat()  # a Monday
    base = f"/api/timelines/{tid}/tasks"
    p = ana.post(base, json={"fields": {"name": "Induk", "start": d0, "duration": 1}}, headers=H).json()
    tasks = ana.get(f"/api/timelines/{tid}").json()["tasks"]
    pid = tasks[0]["id"]
    for name, dur, pct in (("A", 1, 100), ("B", 9, 0)):
        ana.post(base, json={"after": pid, "fields": {"name": name, "start": d0, "duration": dur, "pct": pct}}, headers=H)
    ts = ana.get(f"/api/timelines/{tid}").json()["tasks"]
    for t in ts[1:]:
        if t["level"] == 0:
            ana.post(f"{base}/{t['id']}/move", json={"op": "in"}, headers=H)
    get = lambda: {t["name"]: t for t in ana.get(f"/api/timelines/{tid}").json()["tasks"]}  # noqa: E731
    assert get()["Induk"]["parent"] and get()["Induk"]["pct"] < 50  # weighted by days
    ana.patch(f"/api/timelines/{tid}", json={"opts": {"pct_mode": "simple", "parent_dur": "sum", "auto_cost": False, "bad": 1}}, headers=H)
    g = get()
    assert g["Induk"]["pct"] == 50 and g["Induk"]["duration"] == 10 and p["ok"]
    assert ana.get(f"/api/timelines/{tid}").json()["opts"] == {"pct_mode": "simple", "parent_dur": "sum", "costs": True, "auto_cost": False}
    new = ana.post(f"/api/timelines/{tid}/copy", headers=H).json()["timelines"][0]
    cp = ana.get(f"/api/timelines/{new}").json()
    assert cp["name"] == "Opsi (salinan)" and len(cp["tasks"]) == 3 and cp["opts"]["pct_mode"] == "simple"


def test_set_baseline_and_critical_route(app):  # noqa: F811
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "Base"}, headers=H).json()["id"]
    ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "A", "start": "2026-03-02", "duration": 3, "fcost": 500}}, headers=H)
    r = ana.post(f"/api/timelines/{tid}/baseline", json={}, headers=H).json()
    t = ana.get(f"/api/timelines/{tid}").json()["tasks"][0]
    assert r["count"] == 1 and (t["bstart"], t["bfinish"]) == ("2026-03-02", "2026-03-04") and float(t["bcost"]) == 500
    crit = ana.get(f"/api/timelines/{tid}/critical").json()
    assert crit[str(t["id"])] == {"slack": 0, "critical": True}


def test_msproject_routes(app):  # noqa: F811
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "MSP"}, headers=H).json()["id"]
    ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "A", "start": "2026-03-02", "duration": 3}}, headers=H)
    xml = ana.get(f"/api/timelines/{tid}/msproject").content
    r = ana.post("/api/import/msproject", content=xml, headers={**H, "content-type": "application/xml"}).json()
    d = ana.get(f"/api/timelines/{r['timelines'][0]}").json()
    assert d["name"] == "MSP" and [(t["name"], t["start"], t["finish"]) for t in d["tasks"]] == [("A", "2026-03-02", "2026-03-04")]
    assert ana.post("/api/import/msproject", content=b"<x/>", headers=H).status_code == 400


def test_deadline_and_status_date(app):  # noqa: F811
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "DL"}, headers=H).json()["id"]
    ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "A", "start": "2026-03-02", "duration": 3, "deadline": "2026-03-03"}}, headers=H)
    assert ana.patch(f"/api/timelines/{tid}", json={"status_date": "2026-03-03"}, headers=H).status_code == 200
    d = ana.get(f"/api/timelines/{tid}").json()
    assert d["status_date"] == "2026-03-03" and d["tasks"][0]["deadline"] == "2026-03-03"
    xml = ana.get(f"/api/timelines/{tid}/msproject").content
    assert b"<Deadline>2026-03-03T17:00:00</Deadline>" in xml and b"<StatusDate>" in xml
    new = ana.post("/api/import/msproject", content=xml, headers={**H, "content-type": "application/xml"}).json()["timelines"][0]
    d2 = ana.get(f"/api/timelines/{new}").json()
    assert d2["status_date"] == "2026-03-03" and d2["tasks"][0]["deadline"] == "2026-03-03"
    assert ana.patch(f"/api/timelines/{tid}", json={"status_date": ""}, headers=H).status_code == 200
    assert ana.get(f"/api/timelines/{tid}").json()["status_date"] is None


def test_planner_routes(app):  # noqa: F811
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "PL"}, headers=H).json()["id"]
    ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "A", "start": "2026-03-02", "duration": 3}}, headers=H)
    x = ana.get(f"/api/timelines/{tid}/planner").content
    new = ana.post("/api/import/planner", content=x, headers={**H, "content-type": "application/octet-stream"}).json()["timelines"][0]
    d = ana.get(f"/api/timelines/{new}").json()
    assert d["name"] == "PL" and [(t["name"], t["start"], t["finish"]) for t in d["tasks"]] == [("A", "2026-03-02", "2026-03-04")]
    assert ana.post("/api/import/planner", content=b"x", headers=H).status_code == 400


def test_add_task_with_level(app):  # noqa: F811
    """Board: Add a new bucket (level 0, marked) and Add task inside it (level 1)."""
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "LV"}, headers=H).json()["id"]
    b = ana.post(f"/api/timelines/{tid}/tasks", json={"level": 0, "fields": {"name": "Bucket", "custom": {"_bucket": "1"}}}, headers=H).json()["id"]
    ana.post(f"/api/timelines/{tid}/tasks", json={"after": b, "level": 1, "fields": {"name": "Isi", "start": "2026-03-02", "finish": "2026-03-02"}}, headers=H)
    d = ana.get(f"/api/timelines/{tid}").json()
    assert [(t["name"], t["level"], t["custom"]) for t in d["tasks"]] == [("Bucket", 0, {"_bucket": "1"}), ("Isi", 1, {})]


def test_task_info_extras(app):  # noqa: F811
    """Task Information extras are kept in custom under "_" keys next to custom columns."""
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "TI"}, headers=H).json()["id"]
    cu = {f"K{i}": "x" for i in range(20)} | {"_est": "1", "_ttype": "FD", "_units": "25", "_evm": "phys", "_hidebar": "1"}
    r = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "A", "start": "2026-03-02", "finish": "2026-03-04", "custom": cu, "cons": "MSO", "cdate": "2026-03-02"}}, headers=H)
    assert r.status_code == 200, r.text
    t = ana.get(f"/api/timelines/{tid}").json()["tasks"][0]
    assert t["custom"] == cu and t["cons"] == "MSO"


def test_my_tasks_and_member_names(app):  # noqa: F811
    """Planner "My tasks": unfinished, active leaf tasks whose PIC names the user; timeline list carries member names."""
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "MY"}, headers=H).json()["id"]
    B = f"/api/timelines/{tid}/tasks"
    ana.post(B, json={"fields": {"name": "mine", "resource": "Ana, Budi", "start": "2026-03-02", "finish": "2026-03-03"}}, headers=H)
    ana.post(B, json={"fields": {"name": "done", "resource": "ana", "pct": 100, "start": "2026-03-02", "finish": "2026-03-03"}}, headers=H)
    ana.post(B, json={"fields": {"name": "off", "resource": "ana", "custom": {"_inactive": "1"}, "start": "2026-03-02", "finish": "2026-03-03"}}, headers=H)
    ana.post(B, json={"fields": {"name": "other", "resource": "Budi", "start": "2026-03-02", "finish": "2026-03-03"}}, headers=H)
    got = [t["name"] for t in ana.get("/api/mytasks").json()["tasks"] if t["timeline_id"] == tid]
    assert got == ["mine", "done"]  # completed tasks are listed after the open ones, as in Planner
    tl = [t for t in ana.get("/api/timelines").json()["timelines"] if t["id"] == tid][0]
    assert tl["members"] == 1 and len(tl["member_names"]) == 1
