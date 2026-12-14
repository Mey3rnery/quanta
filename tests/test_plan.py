"""The PERT/CPM engine, against numbers worked out by hand."""

from datetime import date

import pytest

from quanta.research.plan import Act, Calendar, Cycle, Link, brazil_holidays, schedule, simulate

MON = date(2026, 3, 2)  # a Monday


def go(acts, links, **kw):
    return schedule(acts, links, kw.pop("cal", Calendar(MON)), **kw)


def test_textbook_network():
    """A classic exercise: A3 B4(A) C2(A) D5(B) E1(C) F2(C) G4(D,E) H3(F,G)."""
    a = [Act(i, d) for i, d in enumerate((3, 4, 2, 5, 1, 2, 4, 3), 1)]
    k = [Link(*x) for x in ((1, 2), (1, 3), (2, 4), (3, 5), (3, 6), (4, 7), (5, 7), (6, 8), (7, 8))]
    r = go(a, k)
    assert r.length == 19
    assert [i for i, x in r.rows.items() if x.critical] == [1, 2, 4, 7, 8]
    c = r.rows[3]
    assert (c.es, c.ef, c.ls, c.lf, c.slack, c.free) == (3, 5, 9, 11, 6, 0)
    assert (r.rows[5].slack, r.rows[5].free) == (6, 6)
    assert (r.rows[6].slack, r.rows[6].free) == (9, 9)
    assert r.rows[1].start == MON and r.rows[1].end == date(2026, 3, 4)
    assert r.rows[2].start == date(2026, 3, 5) and r.rows[2].end == date(2026, 3, 10)  # over the weekend
    assert r.end == date(2026, 3, 26)


def test_link_kinds_and_lags():
    two = [Act(1, 5), Act(2, 3)]
    at = {k: go(two, [Link(1, 2, k, lag)]).rows[2].es for k, lag in (("FS", 2), ("SS", 1), ("FF", 1), ("SF", 4))}
    assert at == {"FS": 7, "SS": 1, "FF": 3, "SF": 1}
    r = go([Act(1, 5), Act(2, 10)], [Link(1, 2, "SS", 1)])
    assert r.rows[1].slack == 0 and r.rows[1].critical  # its start drives the other's
    r = go([Act(1, 5), Act(2, 3), Act(3, 20)], [Link(1, 2, "FF")])
    assert r.rows[1].slack == 15 and r.rows[1].free == 0
    with pytest.raises(Cycle):
        go(two, [Link(1, 2), Link(2, 1)])


def test_pert_and_simulation():
    a = [Act(1, 4, 2, 12), Act(2, 5, 4, 6)]
    r = go(a, [Link(1, 2)])
    assert r.length == pytest.approx(5 + 5) and r.sd == pytest.approx(((10 / 6) ** 2 + (2 / 6) ** 2) ** 0.5)
    s = simulate(a, [Link(1, 2)], Calendar(MON), due=date(2026, 3, 13))
    assert s["mean"] == pytest.approx(10, abs=0.15) and s["often"] == {1: 1.0, 2: 1.0}
    assert 0.4 < s["chance"] < 0.7 and s["p50"] <= s["p80"] <= s["p95"]
    assert sum(x["share"] for x in s["by_day"]) == pytest.approx(1)
    # two equal parallel paths: on average the project ends after either of them
    par = simulate([Act(1, 10, 5, 15), Act(2, 10, 5, 15)], [], Calendar(MON))
    assert par["mean"] > 10.5 and 0.45 < par["often"][1] < 0.55
    assert simulate([Act(1, 10)], [], Calendar(MON), due=date(2026, 3, 13))["chance"] == 1  # exactly on time


def test_real_dates_rule():
    acts = [Act(1, 5, started=MON, finished=date(2026, 3, 10), done=True), Act(2, 2)]
    r = go(acts, [Link(1, 2)])
    assert r.rows[1].end == date(2026, 3, 10) and r.rows[2].start == date(2026, 3, 11)
    assert not r.rows[1].critical and r.rows[2].critical
    # nobody started: with `today`, the plan moves on instead of staying in the past
    r = go([Act(1, 5), Act(2, 2)], [Link(1, 2)], today=date(2026, 3, 16))
    assert r.rows[1].start == date(2026, 3, 16) and r.rows[2].end == date(2026, 3, 24)
    # running late: it ends today at the earliest
    r = go([Act(1, 2, started=MON), Act(2, 1)], [Link(1, 2)], today=date(2026, 3, 11))
    assert r.rows[1].end == date(2026, 3, 11) and r.rows[2].start == date(2026, 3, 12)
    # started before the project's official start
    r = go([Act(1, 1, started=date(2026, 2, 26), finished=date(2026, 2, 27), done=True)], [])
    assert (r.rows[1].start, r.rows[1].end) == (date(2026, 2, 26), date(2026, 2, 27))


def test_a_step_that_already_began_is_not_held_back():
    """2 began before 1 was ready: 1 no longer decides anything, and slack is never negative."""
    r = go([Act(1, 5), Act(2, 10, started=MON)], [Link(1, 2)])
    assert r.rows[1].slack == 5 and not r.rows[1].critical and r.rows[2].critical
    assert simulate([Act(1, 5), Act(2, 10, started=MON)], [Link(1, 2)], Calendar(MON))["often"] == {1: 0.0, 2: 1.0}


def test_calendar_milestones_and_constraints():
    hol = [date(2026, 3, 3)]
    r = go([Act(1, 2), Act(2, 0, milestone=True), Act(3, 1.5), Act(4, 1)], [Link(1, 2), Link(2, 3), Link(3, 4)], cal=Calendar(MON, holidays=hol))
    assert r.rows[1].end == date(2026, 3, 4) and r.rows[2].end == date(2026, 3, 4)
    assert r.rows[3].start == date(2026, 3, 5) and r.rows[3].end == date(2026, 3, 6)
    assert r.rows[4].start == date(2026, 3, 6) and r.rows[4].end == date(2026, 3, 9)  # half of Friday, half of Monday
    r = go([Act(1, 1, not_before=date(2026, 3, 14)), Act(2, 0, milestone=True, not_before=date(2026, 3, 12))], [])
    assert r.rows[1].start == date(2026, 3, 16) and r.rows[2].end == date(2026, 3, 12)
    six = Calendar(date(2026, 3, 1), weekdays=(0, 1, 2, 3, 4, 5))
    assert six.start == MON and six.day(5) == date(2026, 3, 7) and six.number(date(2026, 3, 8)) == 6 and six.number(date(2026, 2, 28)) == -1
    h = brazil_holidays(2026)
    assert date(2026, 4, 3) in h and date(2026, 2, 17) in h and date(2026, 6, 4) in h
    assert go([], []).rows == {}
