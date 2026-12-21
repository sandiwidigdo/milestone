"""API tests against the milestone_test database (dropped and rebuilt per test module)."""
import concurrent.futures as cf
import os

import psycopg
import pytest
from fastapi.testclient import TestClient

os.environ.setdefault("MILESTONE_SECRET", "test-secret")
os.environ["MILESTONE_INSECURE"] = "1"
os.environ["MILESTONE_READ_TOKEN"] = "plugin-test"
URL = os.environ.get("MILESTONE_TEST_DB", "postgresql:///milestone_test")

from milestone import auth, main  # noqa: E402

H = {"x-milestone": "1"}


@pytest.fixture(scope="module")
def app():
    with psycopg.connect(URL, autocommit=True) as c:
        c.execute("drop schema public cascade; create schema public")
    a = main.create_app(URL)
    with TestClient(a) as admin:
        with main.db.pool.connection() as c:
            c.execute("insert into users(username, name, pw, is_admin) values ('admin','Admin',%s,true)", (auth.hash_pw("admin-pass-1"),))
        assert admin.post("/api/login", json={"username": "admin", "password": "admin-pass-1"}, headers=H).status_code == 200
        for n in ("ana", "budi", "citra"):
            assert admin.post("/api/users", json={"username": n, "name": n.title(), "password": n + "-pass-1"}, headers=H).status_code == 200
        yield a


def client(app, name):
    c = TestClient(app)
    r = c.post("/api/login", json={"username": name, "password": name + "-pass-1" if name != "admin" else "admin-pass-1"}, headers=H)
    assert r.status_code == 200, r.text
    return c


def test_login_guard_and_rate(app):
    c = TestClient(app)
    assert c.get("/api/me").status_code == 401
    assert c.post("/api/login", json={"username": "ana", "password": "x"}).status_code == 403  # no X-Milestone header
    assert c.post("/api/login", json={"username": "ana", "password": "wrong"}, headers=H).status_code == 401


def test_share_roles_and_edit_together(app):
    ana, budi, citra = client(app, "ana"), client(app, "budi"), client(app, "citra")
    tid = ana.post("/api/timelines", json={"name": "Proyek Bersama"}, headers=H).json()["id"]
    assert budi.get(f"/api/timelines/{tid}").status_code == 404  # not shared yet
    assert ana.put(f"/api/timelines/{tid}/members", json={"username": "budi", "role": "editor"}, headers=H).status_code == 200
    assert ana.put(f"/api/timelines/{tid}/members", json={"username": "citra", "role": "viewer"}, headers=H).status_code == 200
    a = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Tahap 1", "start": "2026-01-05", "duration": 5}}, headers=H).json()
    assert a["task"]["finish"] == "2026-01-09"  # 5 working days Mon-Fri
    b = budi.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Tahap 2", "start": "2026-01-05", "duration": 3,
                                                                   "preds": [{"id": a["id"], "type": "FS", "lag": 1}]}}, headers=H).json()
    assert b["task"]["start"] == "2026-01-13"  # FS+1 after Fri 9 Jan -> Tue 13 Jan
    assert citra.patch(f"/api/timelines/{tid}/tasks/{a['id']}", json={"fields": {"pct": 50}}, headers=H).status_code == 403
    # optimistic version: two editors change the same task from the same version
    v = a["task"]["version"]
    r1 = ana.patch(f"/api/timelines/{tid}/tasks/{a['id']}", json={"version": v, "fields": {"pct": 40}}, headers=H)
    r2 = budi.patch(f"/api/timelines/{tid}/tasks/{a['id']}", json={"version": v, "fields": {"pct": 60}}, headers=H)
    assert r1.status_code == 200 and r2.status_code == 409 and r2.json()["task"]["pct"] == 40
    # moving the predecessor reschedules the successor
    ana.patch(f"/api/timelines/{tid}/tasks/{a['id']}", json={"fields": {"duration": 7}}, headers=H)
    tasks = {t["name"]: t for t in citra.get(f"/api/timelines/{tid}").json()["tasks"]}
    assert tasks["Tahap 2"]["start"] == "2026-01-15"
    # changes since a revision
    rev = citra.get(f"/api/timelines/{tid}").json()["rev"]
    budi.patch(f"/api/timelines/{tid}/tasks/{b['id']}", json={"fields": {"notes": "ok"}}, headers=H)
    ch = citra.get(f"/api/timelines/{tid}/changes?since={rev}").json()
    assert [t["name"] for t in ch["tasks"]] == ["Tahap 2"] and ch["rev"] == rev + 1


def test_structure_parent_rollup_delete(app):
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "Struktur"}, headers=H).json()["id"]
    p = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Induk", "start": "2026-02-02", "duration": 2}}, headers=H).json()["id"]
    k1 = ana.post(f"/api/timelines/{tid}/tasks", json={"after": p, "fields": {"name": "A", "start": "2026-02-02", "duration": 2, "pct": 100}}, headers=H).json()["id"]
    k2 = ana.post(f"/api/timelines/{tid}/tasks", json={"after": k1, "fields": {"name": "B", "start": "2026-02-09", "duration": 2}}, headers=H).json()["id"]
    for k in (k1, k2):
        assert ana.post(f"/api/timelines/{tid}/tasks/{k}/move", json={"op": "in"}, headers=H).json()["ok"]
    ts = ana.get(f"/api/timelines/{tid}").json()["tasks"]
    assert [t["wbs"] for t in ts] == ["1", "1.1", "1.2"]
    assert ts[0]["parent"] and ts[0]["start"] == "2026-02-02" and ts[0]["finish"] == "2026-02-10" and ts[0]["pct"] == 50
    ana.post(f"/api/timelines/{tid}/tasks/{p}/duplicate", headers=H)
    assert len(ana.get(f"/api/timelines/{tid}").json()["tasks"]) == 6
    assert ana.delete(f"/api/timelines/{tid}/tasks/{p}", headers=H).json()["deleted"] == 3
    assert len(ana.get(f"/api/timelines/{tid}").json()["tasks"]) == 3
    # a cycle is refused and nothing changes
    ts = ana.get(f"/api/timelines/{tid}").json()["tasks"]
    r = ana.patch(f"/api/timelines/{tid}/tasks/{ts[1]['id']}", json={"fields": {"preds": [{"id": ts[2]["id"]}]}}, headers=H)
    assert r.status_code == 200
    r = ana.patch(f"/api/timelines/{tid}/tasks/{ts[2]['id']}", json={"fields": {"preds": [{"id": ts[1]["id"]}]}}, headers=H)
    assert r.status_code == 400 and "melingkar" in r.json()["error"]


def test_many_editors_at_once(app):
    """20 editors add tasks to one timeline at the same time: every add lands, WBS stays 1..20."""
    owner = client(app, "admin")
    tid = owner.post("/api/timelines", json={"name": "Beban"}, headers=H).json()["id"]
    users = [client(app, n) for n in ("ana", "budi", "citra")]
    for n in ("ana", "budi", "citra"):
        owner.put(f"/api/timelines/{tid}/members", json={"username": n, "role": "editor"}, headers=H)

    def add(i):
        return users[i % 3].post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": f"T{i}", "start": "2026-03-02"}}, headers=H).status_code

    with cf.ThreadPoolExecutor(10) as ex:
        codes = list(ex.map(add, range(20)))
    assert codes == [200] * 20
    ts = owner.get(f"/api/timelines/{tid}").json()["tasks"]
    assert sorted(int(t["wbs"]) for t in ts) == list(range(1, 21))


def test_import_plugin_and_settings(app):
    ana = client(app, "ana")
    doc = {"kind": "labtech-project-backup", "projects": [{"id": "x", "name": "Dari Dashboard", "currency": "IDR",
           "calendar": {"days": [0, 1, 2, 3, 4], "holidays": ["2026-01-06"]},
           "tasks": [{"uid": 1, "level": 0, "name": "Fase", "start": "2026-01-05", "finish": "2026-01-07"},
                     {"uid": 2, "level": 1, "name": "Kerja", "start": "2026-01-05", "finish": "2026-01-07", "pct": 100},
                     {"uid": 3, "level": 1, "name": "Uji", "start": "2026-01-05", "finish": "2026-01-05", "preds": [{"uid": 2, "type": "FS", "lag": 0}]}]}]}
    tid = ana.post("/api/import", json=doc, headers=H).json()["timelines"][0]
    t = ana.get(f"/api/timelines/{tid}").json()
    assert t["currency"] == "IDR" and [x["wbs"] for x in t["tasks"]] == ["1", "1.1", "1.2"]
    assert t["tasks"][2]["start"] == "2026-01-08"  # after 7 Jan, holiday 6 Jan does not matter here
    assert ana.patch(f"/api/timelines/{tid}", json={"calendar": {"days": [0, 1, 2, 3, 4, 5]}}, headers=H).status_code == 200
    s = TestClient(app).get("/api/plugin/summary", headers={"authorization": "Bearer plugin-test"})
    assert s.status_code == 200 and any(x["name"] == "Dari Dashboard" for x in s.json()["timelines"])
    assert TestClient(app).get("/api/plugin/summary").status_code == 401


def test_websocket_receives_changes(app):
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "Live"}, headers=H).json()["id"]
    with ana.websocket_connect(f"/ws/{tid}") as ws:
        ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Baru"}}, headers=H)
        msg = ws.receive_json()
        assert msg["type"] == "rev" and msg["action"] == "add"
        ws.send_json({"focus": 1})
        assert ws.receive_json()["type"] == "presence"


def test_repeat_creates_next_occurrence(app):
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "Berulang"}, headers=H).json()["id"]
    k = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Cek mingguan", "start": "2026-03-02", "duration": 2,
                 "custom": {"_repeat": "weekly", "_labels": "QC"}}}, headers=H).json()["id"]
    assert ana.patch(f"/api/timelines/{tid}/tasks/{k}", json={"fields": {"pct": 100}}, headers=H).status_code == 200
    ts = ana.get(f"/api/timelines/{tid}").json()["tasks"]
    assert len(ts) == 2
    old, new = ts
    assert old["pct"] == 100 and "_repeat" not in old["custom"]
    assert (new["start"], new["finish"], new["pct"]) == ("2026-03-09", "2026-03-10", 0)
    assert new["custom"] == {"_repeat": "weekly", "_labels": "QC"} and new["name"] == "Cek mingguan"
    # completing it again creates one more; editing a done task does not
    ana.patch(f"/api/timelines/{tid}/tasks/{old['id']}", json={"fields": {"notes": "x"}}, headers=H)
    assert len(ana.get(f"/api/timelines/{tid}").json()["tasks"]) == 2


def test_recurring_task_ms_project_and_custom_repeat(app):
    from milestone import plan
    assert plan.occurrences("2026-01-30", "2026-01-31", "monthly", 2) == [("2026-02-27", "2026-02-28"), ("2026-03-30", "2026-03-31")]
    assert plan.occurrences("2026-03-02", "2026-03-02", "weekly:2", 1) == [("2026-03-16", "2026-03-16")]
    assert plan.parse_repeat("weekly:0") is None and plan.parse_repeat("x") is None
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "Rapat"}, headers=H).json()["id"]
    k = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Rapat", "start": "2026-03-02", "duration": 1}}, headers=H).json()["id"]
    assert ana.post(f"/api/timelines/{tid}/tasks/{k}/recur", json={"rule": "weekly", "count": 1}, headers=H).status_code == 400
    assert ana.post(f"/api/timelines/{tid}/tasks/{k}/recur", json={"rule": "weekly:2", "count": 3}, headers=H).json()["ok"]
    ts = ana.get(f"/api/timelines/{tid}").json()["tasks"]
    assert [(t["name"], t["level"], t["start"]) for t in ts] == [("Rapat", 0, "2026-03-02"), ("Rapat 1", 1, "2026-03-02"),
                                                                 ("Rapat 2", 1, "2026-03-16"), ("Rapat 3", 1, "2026-03-30")]
    assert ts[0]["parent"] and ts[0]["custom"]["_recurring"] == "weekly:2x3"


def test_task_chat_and_links(app):
    ana, budi = client(app, "ana"), client(app, "budi")
    tid = ana.post("/api/timelines", json={"name": "Obrolan"}, headers=H).json()["id"]
    k = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "T", "start": "2026-03-02", "duration": 1,
                 "custom": {"_links": "https://example.com/a Dokumen A\nhttps://example.com/b"}}}, headers=H).json()["id"]
    assert budi.get(f"/api/timelines/{tid}/tasks/{k}/comments").status_code == 404  # not a member
    assert ana.post(f"/api/timelines/{tid}/tasks/{k}/comments", json={"body": ""}, headers=H).status_code == 400
    cid = ana.post(f"/api/timelines/{tid}/tasks/{k}/comments", json={"body": "Halo @budi"}, headers=H).json()["id"]
    cs = ana.get(f"/api/timelines/{tid}/tasks/{k}/comments").json()
    assert [c["body"] for c in cs] == ["Halo @budi"] and cs[0]["who"]
    assert ana.delete(f"/api/timelines/{tid}/tasks/{k}/comments/{cid}", headers=H).json()["ok"]
    assert ana.get(f"/api/timelines/{tid}/tasks/{k}/comments").json() == []
    t = ana.get(f"/api/timelines/{tid}").json()["tasks"][0]
    assert t["custom"]["_links"].count("https://") == 2


def test_resource_calendar_and_leveling(app):
    from milestone import plan
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "Sumber daya"}, headers=H).json()["id"]
    a = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "A", "start": "2026-03-02", "duration": 3, "resource": "Ana", "priority": "HIGH"}}, headers=H).json()["id"]
    b = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "B", "start": "2026-03-03", "duration": 2, "resource": "Ana, Budi"}}, headers=H).json()["id"]
    over = ana.get(f"/api/timelines/{tid}/overallocated").json()
    assert set(over) == {str(a), str(b)} and over[str(a)] == ["ana"]
    assert ana.post(f"/api/timelines/{tid}/level", json={"op": "level"}, headers=H).json()["tasks"] == 1
    ts = {t["name"]: t for t in ana.get(f"/api/timelines/{tid}").json()["tasks"]}
    assert (ts["A"]["start"], ts["A"]["finish"]) == ("2026-03-02", "2026-03-04")  # higher priority keeps its dates
    assert (ts["B"]["start"], ts["B"]["finish"]) == ("2026-03-05", "2026-03-06") and ts["B"]["custom"]["_lvl"] == "2026-03-03|2"
    assert ana.get(f"/api/timelines/{tid}/overallocated").json() == {}
    ana.post(f"/api/timelines/{tid}/level", json={"op": "clear"}, headers=H)
    ts = {t["name"]: t for t in ana.get(f"/api/timelines/{tid}").json()["tasks"]}
    assert ts["B"]["start"] == "2026-03-03" and "_lvl" not in ts["B"]["custom"]
    # resource calendar: Budi does not work on Wednesdays and is off on 9 March -> B (Ana, Budi) skips those days
    r = ana.patch(f"/api/timelines/{tid}", json={"resources": [{"name": "Ana"}, {"name": "Budi", "days": [0, 1, 3, 4], "off": ["2026-03-09"]}]}, headers=H)
    assert r.status_code == 200, r.text
    ts = {t["name"]: t for t in ana.get(f"/api/timelines/{tid}").json()["tasks"]}
    assert (ts["B"]["start"], ts["B"]["finish"]) == ("2026-03-03", "2026-03-05")
    assert __import__("milestone.schedule").schedule.merge_cal({"days": [0, 1, 2, 3, 4], "holidays": []}, [], True)["days"] == list(range(7))


def test_split_task(app):
    ana = client(app, "ana")
    tid = ana.post("/api/timelines", json={"name": "Split"}, headers=H).json()["id"]
    k = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Cor", "start": "2026-03-02", "duration": 4}}, headers=H).json()["id"]
    n = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Next", "start": "2026-03-09", "duration": 1, "preds": []}}, headers=H).json()["id"]
    ana.patch(f"/api/timelines/{tid}/tasks/{n}", json={"fields": {"preds": [{"id": k, "type": "FS", "lag": 0}]}}, headers=H)
    assert ana.post(f"/api/timelines/{tid}/tasks/{k}/split", json={"after": 4, "days": 1}, headers=H).status_code == 400
    assert ana.post(f"/api/timelines/{tid}/tasks/{k}/split", json={"after": 2, "days": 3}, headers=H).json()["ok"]
    ts = {t["name"]: t for t in ana.get(f"/api/timelines/{tid}").json()["tasks"]}
    t = ts["Cor"]  # Mon 2 + Tue 3 work, pause Wed 4 - Fri 6, work Mon 9 + Tue 10
    assert (t["start"], t["finish"], t["duration"]) == ("2026-03-02", "2026-03-10", 4)
    assert t["custom"]["_split"] == "2:3" and t["custom"]["_gaps"] == "2026-03-04|2026-03-06"
    assert ts["Next"]["start"] == "2026-03-11"  # the successor follows the real finish
    ana.post(f"/api/timelines/{tid}/tasks/{k}/split", json={"days": 0}, headers=H)
    t = {t["name"]: t for t in ana.get(f"/api/timelines/{tid}").json()["tasks"]}["Cor"]
    assert (t["finish"], t["duration"]) == ("2026-03-05", 4) and "_split" not in t["custom"] and "_gaps" not in t["custom"]


def test_my_day_and_move_to_timeline(app):
    ana = client(app, "ana")
    a = ana.post("/api/timelines", json={"name": "Asal"}, headers=H).json()["id"]
    b = ana.post("/api/timelines", json={"name": "Tujuan"}, headers=H).json()["id"]
    p = ana.post(f"/api/timelines/{a}/tasks", json={"fields": {"name": "Induk", "start": "2026-03-02", "duration": 1}}, headers=H).json()["id"]
    k = ana.post(f"/api/timelines/{a}/tasks", json={"after": p, "level": 1, "fields": {"name": "Anak", "start": "2026-03-02", "duration": 1}}, headers=H).json()["id"]
    ana.post(f"/api/timelines/{a}/tasks/{p}/comments", json={"body": "ikut pindah"}, headers=H)
    # My day: a task not assigned to me shows after "Add to My day", and goes away when removed
    assert ana.post(f"/api/myday/{k}", headers=H).json()["ok"]
    mine = lambda: [(t["name"], t["myday"], t["assigned"]) for t in ana.get("/api/mytasks").json()["tasks"] if t["timeline_id"] == a]
    assert mine() == [("Anak", True, False)]
    ana.delete(f"/api/myday/{k}", headers=H)
    assert mine() == []
    # move the parent with its child to another timeline
    assert ana.post(f"/api/timelines/{a}/tasks/{p}/moveto", json={"timeline": a}, headers=H).status_code == 400
    assert ana.post(f"/api/timelines/{a}/tasks/{p}/moveto", json={"timeline": b}, headers=H).json()["ok"]
    assert ana.get(f"/api/timelines/{a}").json()["tasks"] == []
    ts = ana.get(f"/api/timelines/{b}").json()["tasks"]
    assert [(t["name"], t["level"]) for t in ts] == [("Induk", 0), ("Anak", 1)]
    assert [c["body"] for c in ana.get(f"/api/timelines/{b}/tasks/{p}/comments").json()] == ["ikut pindah"]


def test_units_night_shift_reactions_private_created_by(app):
    from milestone import main as m, plan
    ana, budi = client(app, "ana"), client(app, "budi")
    tid = ana.post("/api/timelines", json={"name": "Unit"}, headers=H).json()["id"]
    ana.put(f"/api/timelines/{tid}/members", json={"username": "budi", "role": "editor"}, headers=H)
    a = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "A", "start": "2026-03-02", "duration": 2, "resource": "Ana[50%]"}}, headers=H).json()
    ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "B", "start": "2026-03-02", "duration": 2, "resource": "Ana[50%]"}}, headers=H)
    assert plan.res_units({"resource": "Ana, Budi[50%]"}) == {"ana": 1.0, "budi": 0.5}
    assert ana.get(f"/api/timelines/{tid}/overallocated").json() == {}  # 50% + 50% fits in 100%
    ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "C", "start": "2026-03-02", "duration": 1, "resource": "Ana[50%]"}}, headers=H)
    assert len(ana.get(f"/api/timelines/{tid}/overallocated").json()) == 3
    ana.patch(f"/api/timelines/{tid}", json={"resources": [{"name": "Ana", "max": 200}]}, headers=H)  # Max. Units 200%
    assert ana.get(f"/api/timelines/{tid}/overallocated").json() == {}
    # created by / created at
    assert a["task"]["created_by"] and a["task"]["created_at"]
    # Night Shift: Tuesday..Saturday
    n = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "N", "start": "2026-03-06", "duration": 3, "custom": {"_cal": "night"}}}, headers=H).json()["task"]
    assert (n["start"], n["finish"]) == ("2026-03-06", "2026-03-10")  # Fri, Sat, (Sun, Mon off), Tue
    # chat reactions and @mention (no mail server set up -> nothing sent, message still saved)
    cid = ana.post(f"/api/timelines/{tid}/tasks/{a['id']}/comments", json={"body": "Cek @budi"}, headers=H).json()
    assert cid["mailed"] == 0
    with m.db.pool.connection() as c:
        assert {p["username"] for p in m.mentioned(c, tid, "Cek @budi dan @Ana")} == {"ana", "budi"}
    url = f"/api/timelines/{tid}/tasks/{a['id']}/comments/{cid['id']}/react"
    assert budi.post(url, json={"emoji": "👍"}, headers=H).json()["ok"]
    assert ana.post(url, json={"emoji": "👍"}, headers=H).json()["ok"]
    assert ana.post(url, json={"emoji": "x"}, headers=H).status_code == 400
    cs = ana.get(f"/api/timelines/{tid}/tasks/{a['id']}/comments").json()
    assert len(cs[0]["reactions"]["👍"]) == 2
    ana.post(url, json={"emoji": "👍"}, headers=H)  # second click removes
    assert len(ana.get(f"/api/timelines/{tid}/tasks/{a['id']}/comments").json()[0]["reactions"]["👍"]) == 1
    # private tasks: only in the owner's My tasks, never in timeline lists
    p = ana.post("/api/private", json={"name": "Beli kopi"}, headers=H).json()
    ana.post("/api/private", json={"name": "Telepon vendor"}, headers=H)
    mine = [t for t in ana.get("/api/mytasks").json()["tasks"] if t["private"]]
    assert {t["name"] for t in mine} == {"Beli kopi", "Telepon vendor"} and len({t["timeline_id"] for t in mine}) == 1
    assert p["timeline_id"] not in [t["id"] for t in ana.get("/api/timelines").json()["timelines"]]
    assert p["timeline_id"] not in [t["id"] for t in client(app, "admin").get("/api/timelines").json()["timelines"]]
    assert not [t for t in budi.get("/api/mytasks").json()["tasks"] if t["private"]]
    ana.patch(f"/api/timelines/{p['timeline_id']}", json={"opts": {"costs": False}}, headers=H)
    assert p["timeline_id"] not in [t["id"] for t in ana.get("/api/timelines").json()["timelines"]]


def test_templates_theme_and_notification_prefs(app):
    ana, citra = client(app, "ana"), client(app, "citra")
    tid = ana.post("/api/timelines", json={"name": "Template audit"}, headers=H).json()["id"]
    b = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Persiapan", "start": "2026-03-02", "duration": 2, "resource": "Ana", "pct": 50}}, headers=H).json()["id"]
    k = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Audit", "start": "2026-03-04", "duration": 3}}, headers=H).json()["id"]
    ana.patch(f"/api/timelines/{tid}/tasks/{k}", json={"fields": {"preds": [{"id": b, "type": "FS", "lag": 0}]}}, headers=H)
    assert ana.patch(f"/api/timelines/{tid}", json={"theme": "neon"}, headers=H).status_code == 400
    assert ana.patch(f"/api/timelines/{tid}", json={"theme": "teal", "template": True}, headers=H).status_code == 200
    tl = ana.get(f"/api/timelines/{tid}").json()
    assert tl["theme"] == "teal" and tl["template"] is True
    tpls = citra.get("/api/templates").json()  # every user sees published templates
    assert [t["name"] for t in tpls if t["id"] == tid] == ["Template audit"] and tpls[0]["tasks"] >= 2
    r = citra.post(f"/api/templates/{tid}/use", json={"name": "Audit Q2", "start": "2026-04-06"}, headers=H).json()
    new = citra.get(f"/api/timelines/{r['timelines'][0]}").json()
    ts = {t["name"]: t for t in new["tasks"]}
    assert new["name"] == "Audit Q2" and ts["Persiapan"]["start"] == "2026-04-06" and ts["Persiapan"]["resource"] == "" and not ts["Persiapan"]["pct"]
    assert ts["Audit"]["preds"] and ts["Audit"]["start"] > ts["Persiapan"]["finish"]
    assert citra.post("/api/templates/999999/use", json={}, headers=H).status_code == 404
    # notification settings
    assert ana.get("/api/me/prefs").json() == {"digest": True, "mention": True, "assign": True}
    assert ana.put("/api/me/prefs", json={"digest": False, "mention": True, "assign": False}, headers=H).json()["digest"] is False
    assert ana.get("/api/me/prefs").json()["assign"] is False


def test_goals_portfolios_and_files(app, tmp_path, monkeypatch):
    monkeypatch.setattr(main, "FILES", str(tmp_path / "files"))
    ana, budi = client(app, "ana"), client(app, "budi")
    tid = ana.post("/api/timelines", json={"name": "Goal"}, headers=H).json()["id"]
    a = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "A", "start": "2026-03-02", "duration": 2, "pct": 100}}, headers=H).json()["id"]
    b = ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "B", "start": "2026-03-02", "duration": 2, "pct": 50}}, headers=H).json()["id"]
    assert ana.post(f"/api/timelines/{tid}/goals", json={"name": ""}, headers=H).status_code == 400
    assert ana.post(f"/api/timelines/{tid}/goals", json={"name": "X", "status": "Meh"}, headers=H).status_code == 400
    gid = ana.post(f"/api/timelines/{tid}/goals", json={"name": "Lab siap audit", "status": "On track", "target": "2026-04-01", "tasks": [a, b, 999999]}, headers=H).json()["id"]
    g = ana.get(f"/api/timelines/{tid}/goals").json()[0]
    assert g["tasks"] == sorted([a, b]) and g["progress"] == 75 and g["target"] == "2026-04-01"
    assert budi.get(f"/api/timelines/{tid}/goals").status_code == 404
    ana.patch(f"/api/timelines/{tid}/goals/{gid}", json={"name": "Lab siap audit", "status": "At risk", "tasks": [b]}, headers=H)
    g = ana.get(f"/api/timelines/{tid}/goals").json()[0]
    assert g["status"] == "At risk" and g["progress"] == 50
    # portfolio: only timelines the owner can open are rolled up; others cannot see it
    other = budi.post("/api/timelines", json={"name": "Milik Budi"}, headers=H).json()["id"]
    pid = ana.post("/api/portfolios", json={"name": "Lab 2026", "timelines": [tid, other]}, headers=H).json()["id"]
    p = ana.get(f"/api/portfolios/{pid}").json()
    assert [r["name"] for r in p["rows"]] == ["Goal"] and p["rows"][0]["goals"][0]["status"] == "At risk" and p["rows"][0]["summary"]["tasks"] == 2
    assert budi.get(f"/api/portfolios/{pid}").status_code == 404 and budi.get("/api/portfolios").json() == []
    assert ana.patch(f"/api/portfolios/{pid}", json={"name": "Lab", "timelines": []}, headers=H).json()["ok"]
    assert ana.get(f"/api/portfolios/{pid}").json()["rows"] == []
    assert ana.delete(f"/api/portfolios/{pid}", headers=H).json()["ok"]
    # files
    url = f"/api/timelines/{tid}/tasks/{a}/files"
    fid = ana.post(url + "?name=../laporan.pdf", content=b"%PDF-1.4 test", headers=H).json()["id"]
    fs = ana.get(url).json()
    assert fs[0]["name"] == "laporan.pdf" and fs[0]["size"] == 13
    r = ana.get(f"{url}/{fid}")
    assert r.content == b"%PDF-1.4 test" and r.headers["content-type"] == "application/octet-stream" and "attachment" in r.headers["content-disposition"]
    assert budi.get(f"{url}/{fid}").status_code == 404
    assert ana.post(url + "?name=x.bin", content=b"", headers=H).status_code == 400
    assert ana.delete(f"{url}/{fid}", headers=H).json()["ok"] and ana.get(url).json() == []
    assert not (tmp_path / "files" / str(fid)).exists()
    assert ana.delete(f"/api/timelines/{tid}/goals/{gid}", headers=H).json()["ok"]
