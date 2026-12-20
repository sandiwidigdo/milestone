"""As Late As Possible and Inactive tasks (MS Project behaviour, docs/TERMS.md)."""
from milestone import schedule

CAL = {"days": [0, 1, 2, 3, 4], "holidays": []}


def T(uid, s, f, preds=(), cons="", inactive=False):
    return {"uid": uid, "wbs": str(uid), "name": str(uid), "level": 0, "start": s, "finish": f, "constraint": cons,
            "preds": [{"uid": p, "type": "FS", "lag": 0} for p in preds], "inactive": inactive}


def test_alap_takes_late_dates():
    # A (Mon-Fri, 5 d) -> C ; B (1 d, ALAP, no preds) -> C. B moves to the Friday before C.
    ts = [T(1, "2026-03-02", "2026-03-06"), T(2, "2026-03-02", "2026-03-02", cons="ALAP"), T(3, "2026-03-09", "2026-03-09", preds=(1, 2))]
    schedule.schedule(ts, CAL)
    assert (ts[1]["start"], ts[1]["finish"]) == ("2026-03-06", "2026-03-06")
    assert ts[2]["start"] == "2026-03-09"  # project finish not delayed


def test_alap_without_successor_ends_with_project():
    ts = [T(1, "2026-03-02", "2026-03-13"), T(2, "2026-03-02", "2026-03-03", cons="ALAP")]
    schedule.schedule(ts, CAL)
    assert (ts[1]["start"], ts[1]["finish"]) == ("2026-03-12", "2026-03-13")


def test_inactive_predecessor_ignored_and_not_in_span():
    par = dict(T(9, None, None), level=0)
    a = dict(T(1, "2026-03-02", "2026-03-20", inactive=True), level=1)
    b = dict(T(2, "2026-03-02", "2026-03-03", preds=(1,)), level=1)
    ts = [par, a, b]
    schedule.schedule(ts, CAL)
    assert b["start"] == "2026-03-02"  # link from the inactive task does not push it
    assert (par["start"], par["finish"]) == ("2026-03-02", "2026-03-03")  # summary spans active children only


def test_summary_leaves_out_inactive():
    from milestone import plan
    ts = [{"level": 0, "parent": False, "start": "2026-03-02", "finish": "2026-03-06", "pct": 100, "custom": {}},
          {"level": 0, "parent": False, "start": "2026-03-02", "finish": "2026-04-30", "pct": 0, "acost": 500, "custom": {"_inactive": "1"}}]
    s = plan.summary(ts, "2026-03-10")
    assert (s["tasks"], s["done"], s["late"], s["acost"], s["pct"], s["finish"]) == (1, 1, 0, 0, 100, "2026-03-06")
