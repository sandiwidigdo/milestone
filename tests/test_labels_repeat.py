"""Planner Repeat rules (U407): the next occurrence keeps the task length and moves the due date."""
from milestone import plan


def occ(rule, s, f):
    return plan.next_occurrence({"start": s, "finish": f, "custom": {"_repeat": rule}})


def test_rules():
    assert occ("daily", "2026-03-02", "2026-03-03") == ("2026-03-03", "2026-03-04")
    assert occ("weekdays", "2026-03-06", "2026-03-06") == ("2026-03-09", "2026-03-09")  # Friday -> Monday
    assert occ("weekly", "2026-03-02", "2026-03-06") == ("2026-03-09", "2026-03-13")
    assert occ("monthly", "2026-01-31", "2026-01-31") == ("2026-02-28", "2026-02-28")  # end of month clamps
    assert occ("yearly", "2024-02-29", "2024-02-29") == ("2025-02-28", "2025-02-28")


def test_not_recurring():
    assert occ("", "2026-03-02", "2026-03-03") is None
    assert occ("weekly", None, None) is None
    assert plan.is_done({"pct": 100}) and plan.is_done({"status": "Completed"}) and not plan.is_done({"pct": 50})
