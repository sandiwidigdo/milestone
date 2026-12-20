"""MS Project parity: constraints FNET/MFO, total slack / critical path, Set Baseline."""
from milestone import schedule

CAL = {"days": [0, 1, 2, 3, 4], "holidays": []}


def T(uid, start, finish, preds=(), **kw):
    return {"uid": uid, "level": 0, "start": start, "finish": finish, "preds": [{"uid": p, "type": "FS", "lag": 0} for p in preds], **kw}


def test_constraints_fnet_mfo():
    ts = [T(1, "2026-03-02", "2026-03-04", constraint="MFO", cdate="2026-03-13"), T(2, "2026-03-02", "2026-03-02", constraint="FNET", cdate="2026-03-10")]
    schedule.schedule(ts, CAL)
    assert (ts[0]["start"], ts[0]["finish"]) == ("2026-03-11", "2026-03-13")  # 3 working days ending on the date
    assert ts[1]["finish"] == "2026-03-10"


def test_slack_and_critical():
    # A (3d) -> C (2d); B (1d) parallel and free -> B has slack, A and C are critical
    ts = [T(1, "2026-03-02", "2026-03-04"), T(2, "2026-03-02", "2026-03-02"), T(3, "2026-03-05", "2026-03-06", preds=[1])]
    sl = schedule.slack(ts, CAL)
    assert sl[1] == (0, True) and sl[3] == (0, True) and sl[2] == (4, False)
