"""Planner sync through a fake Microsoft Graph: import, pull changes, push back."""
import itertools
import re

import pytest

from milestone import plannersync
from test_api import H, app, client  # noqa: F401  (fixture)


class FakeGraph:
    def __init__(self):
        self.ids = itertools.count(1)
        self.buckets = {"B1": {"id": "B1", "name": "Bucket A", "planId": "P1", "orderHint": "8"}}
        self.tasks = {"T1": {"id": "T1", "planId": "P1", "bucketId": "B1", "title": "Tugas 1", "orderHint": "1", "percentComplete": 50,
                             "priority": 1, "startDateTime": "2026-03-01T17:00:00Z", "dueDateTime": "2026-03-05T17:00:00Z",
                             "assignments": {"U1": {}}}}
        self.details = {"T1": {"description": "catatan", "checklist": {"k1": {"title": "Cek 1", "isChecked": True, "orderHint": "9"},
                                                                       "k2": {"title": "Cek 2", "isChecked": False, "orderHint": "8"}}}}
        self.calls = []

    def __call__(self, method, url, body, headers):
        path = url.replace(plannersync.GRAPH, "")
        self.calls.append((method, path))
        if "oauth2" in url:
            return 200, {"access_token": "x", "expires_in": 3600}, {}
        etag = {"@odata.etag": "W/1"}
        if method == "GET" and path == "/planner/plans/P1":
            return 200, {"id": "P1", "title": "Plan Uji"}, {}
        if method == "GET" and path == "/planner/plans/P1/buckets":
            return 200, {"value": [{**b, **etag} for b in self.buckets.values()]}, {}
        if method == "GET" and path == "/planner/plans/P1/tasks":
            return 200, {"value": [{**t, **etag} for t in self.tasks.values()]}, {}
        if method == "POST" and path == "/$batch":
            return 200, {"responses": [{"id": r["id"], "status": 200, "body": self.details.get(r["id"], {})} for r in body["requests"]]}, {}
        if method == "GET" and path.startswith("/users/"):
            return 200, {"displayName": "Ana"}, {}
        m = re.match(r"/planner/tasks/(\w+)/details", path)
        if m:
            d = self.details.setdefault(m.group(1), {"description": "", "checklist": {}})
            if method == "PATCH":
                for k, v in (body.get("checklist") or {}).items():
                    if v is None:
                        d["checklist"].pop(k, None)
                    else:
                        d["checklist"][k] = {"title": v["title"], "isChecked": v["isChecked"], "orderHint": "1"}
                if "description" in body:
                    d["description"] = body["description"]
            return 200, {**d, **etag}, {}
        if method == "POST" and path == "/planner/buckets":
            i = f"B{next(self.ids)}0"
            self.buckets[i] = {"id": i, **body}
            return 201, self.buckets[i], {}
        if method == "POST" and path == "/planner/tasks":
            i = f"T{next(self.ids)}0"
            self.tasks[i] = {"id": i, "orderHint": "5", **body}
            return 201, self.tasks[i], {}
        m = re.match(r"/planner/(tasks|buckets)/(\w+)$", path)
        if m and method == "PATCH":
            assert headers.get("If-Match")
            (self.tasks if m.group(1) == "tasks" else self.buckets)[m.group(2)].update(body)
            return 204, {}, {}
        return 404, {"error": {"message": f"no route {method} {path}"}}, {}


@pytest.fixture
def graph(tmp_path, monkeypatch):
    g = FakeGraph()
    monkeypatch.setattr(plannersync, "http", g)
    monkeypatch.setattr(plannersync, "REFRESH_FILE", str(tmp_path / "rt"))
    (tmp_path / "rt").write_text("refresh")
    plannersync._cache.update(token=None, exp=0)
    return g


def test_plan_id():
    assert plannersync.plan_id("https://planner.cloud.microsoft/ui/web/v1/plan/ab-C_1?tid=x") == "ab-C_1"
    with pytest.raises(ValueError):
        plannersync.plan_id("a b")


def test_import_pull_push(app, graph):  # noqa: F811
    ana = client(app, "ana")
    tid = ana.post("/api/import/planner-graph", json={"plan": "https://planner.cloud.microsoft/ui/web/v1/plan/P1"}, headers=H).json()["timelines"][0]
    d = ana.get(f"/api/timelines/{tid}").json()
    got = [(t["name"], t["level"], t["start"], t["finish"], t["pct"], t["priority"], t["ext_id"]) for t in d["tasks"]]
    assert got[:2] == [("Bucket A", 0, "2026-03-02", "2026-03-06", got[0][4], got[0][5], "b:B1"), ("Tugas 1", 1, "2026-03-02", "2026-03-06", 50, "CRITICAL", "t:T1")]
    assert [(t["name"], t["pct"], t["ext_id"]) for t in d["tasks"][2:]] == [("Cek 1", 100, "c:T1:k1"), ("Cek 2", 0, "c:T1:k2")]
    assert d["tasks"][1]["resource"] == "Ana" and d["tasks"][1]["notes"] == "catatan" and d["planner_plan"] == "P1"
    # change in Planner, then pull
    graph.tasks["T1"]["title"] = "Tugas 1 baru"
    graph.tasks["T9"] = {"id": "T9", "planId": "P1", "bucketId": "B1", "title": "Tugas baru", "orderHint": "2", "percentComplete": 0, "priority": 5}
    r = ana.post(f"/api/timelines/{tid}/planner/pull", json={}, headers=H).json()
    assert (r["updated"], r["new"], r["gone"]) == (1, 1, 0)
    names = [t["name"] for t in ana.get(f"/api/timelines/{tid}").json()["tasks"]]
    assert names == ["Bucket A", "Tugas 1 baru", "Cek 1", "Cek 2", "Tugas baru"]
    # change in Milestone, add a task, then push
    d = ana.get(f"/api/timelines/{tid}").json()
    c2 = d["tasks"][3]  # checklist item "Cek 2" done -> the task rolls up to 100 %
    ana.patch(f"/api/timelines/{tid}/tasks/{c2['id']}", json={"version": c2["version"], "fields": {"pct": 100}}, headers=H)
    ana.post(f"/api/timelines/{tid}/tasks", json={"fields": {"name": "Dari Milestone", "start": "2026-03-09", "duration": 2}}, headers=H)
    r = ana.post(f"/api/timelines/{tid}/planner/push", json={}, headers=H).json()
    assert r["updated"] >= 1 and r["new"] == 1
    assert graph.tasks["T1"]["percentComplete"] == 100 and graph.details["T1"]["checklist"]["k2"]["isChecked"]
    made = [t for t in graph.tasks.values() if t["title"] == "Dari Milestone"]
    assert made and made[0]["dueDateTime"] == "2026-03-10T12:00:00Z"
    ext = {t["name"]: t["ext_id"] for t in ana.get(f"/api/timelines/{tid}").json()["tasks"]}
    assert ext["Dari Milestone"] == f"t:{made[0]['id']}"
    # a second push changes nothing
    r = ana.post(f"/api/timelines/{tid}/planner/push", json={}, headers=H).json()
    assert (r["new"], r["updated"], r["bucket"]) == (0, 0, 0)


def test_not_connected(app, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(plannersync, "REFRESH_FILE", str(tmp_path / "none"))
    plannersync._cache.update(token=None, exp=0)
    ana = client(app, "ana")
    r = ana.post("/api/import/planner-graph", json={"plan": "P1"}, headers=H)
    assert r.status_code == 400 and "belum terhubung" in r.json()["error"]
