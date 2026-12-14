"""PERT/CPM: from activities, durations and dependencies to dates, slack and the critical path.

Time is counted in working days from the project's start, as a real number: activity 2.5 days long takes the first half
of the third day. `Calendar` turns that into dates, skipping weekends and holidays.

Three estimates (best, most likely, worst) follow the classic PERT: mean (a+4m+b)/6 and deviation (b-a)/6. `simulate`
draws the durations thousands of times, which also accounts for paths that are not critical on average but may become so
(the classic formula only looks at one path and is optimistic)."""

import math
from dataclasses import dataclass, field
from datetime import date, timedelta

import numpy as np

EPS = 1e-6


@dataclass
class Act:
    id: int
    days: float = 1
    best: float | None = None
    worst: float | None = None
    milestone: bool = False
    not_before: date | None = None
    started: date | None = None
    finished: date | None = None
    done: bool = False

    @property
    def three(self) -> bool:
        return not self.milestone and self.best is not None and self.worst is not None

    @property
    def mean(self) -> float:
        if self.milestone:
            return 0.0
        return (self.best + 4 * self.days + self.worst) / 6 if self.three else self.days

    @property
    def sd(self) -> float:
        return (self.worst - self.best) / 6 if self.three and not self.done else 0.0


@dataclass
class Link:
    before: int
    after: int
    kind: str = "FS"
    lag: float = 0


class Calendar:
    """Working days counted from `start` (number 0 is the first working day on or after it)."""

    def __init__(self, start: date, weekdays=(0, 1, 2, 3, 4), holidays=()):
        self.weekdays, self.holidays = set(weekdays) or {0, 1, 2, 3, 4}, set(holidays)
        while not self.works(start):
            start += timedelta(days=1)
        self.start = start
        self._after, self._before = [start], [start]

    def works(self, d: date) -> bool:
        return d.weekday() in self.weekdays and d not in self.holidays

    def day(self, n: int) -> date:
        row, step = (self._after, 1) if n >= 0 else (self._before, -1)
        while len(row) <= abs(n):
            d = row[-1] + timedelta(days=step)
            while not self.works(d):
                d += timedelta(days=step)
            row.append(d)
        return row[abs(n)]

    def number(self, d: date) -> int:
        """Working day `d`, or the next one."""
        n = round((d - self.start).days * len(self.weekdays) / 7)
        while self.day(n) < d:
            n += 1
        while self.day(n - 1) >= d:
            n -= 1
        return n


@dataclass
class Row:
    es: float
    ef: float
    ls: float = 0
    lf: float = 0
    slack: float = 0
    free: float = 0
    critical: bool = False
    start: date | None = None
    end: date | None = None


@dataclass
class Result:
    rows: dict[int, Row]
    length: float  # working days from the start to the end
    end: date
    sd: float  # along the critical path (the one that varies most, if several)
    order: list[int] = field(default_factory=list)


class Cycle(ValueError):
    pass


def order_of(ids, links: list[Link]) -> list[int]:
    ids = list(ids)
    left = {i: 0 for i in ids}
    next_ = {i: [] for i in ids}
    for k in links:
        left[k.after] += 1
        next_[k.before].append(k.after)
    ready, out = [i for i in ids if not left[i]], []
    while ready:
        i = ready.pop(0)
        out.append(i)
        for j in next_[i]:
            left[j] -= 1
            if not left[j]:
                ready.append(j)
    if len(out) < len(ids):
        raise Cycle("há um ciclo: uma etapa acaba dependendo dela mesma")
    return out


def _earliest(k: Link, es, ef, d):
    """The start that link `k` asks of its successor, whose duration is `d`."""
    if k.kind == "FS":
        return ef[k.before] + k.lag
    if k.kind == "SS":
        return es[k.before] + k.lag
    return (ef if k.kind == "FF" else es)[k.before] + k.lag - d


def _forward(order, acts, into, cal: Calendar, now: float | None, dur, lib=max):
    """Earliest start and end of everything. With numpy arrays as durations (and np.maximum), many plans at once."""
    es, ef = {}, {}
    for i in order:
        a, d = acts[i], dur[i]
        if a.done and (a.finished or a.started):
            f = cal.number(a.finished) + 1 if a.finished else cal.number(a.started) + d
            s = cal.number(a.started) if a.started else f - d
            if a.milestone:
                s = f
            es[i], ef[i] = s + 0 * d, f + 0 * d
            continue
        if a.started:
            s = cal.number(a.started) + 0 * d
        else:
            s = 0 * d
            if a.not_before:
                # a milestone happens at the end of its day
                s = lib(s, cal.number(a.not_before) + (1.0 if a.milestone else 0.0))
            for k in into[i]:
                s = lib(s, _earliest(k, es, ef, d))
            if now is not None and not a.done:
                s = lib(s, float(now))
        e = s + d
        if now is not None and a.started and not a.done:
            e = lib(e, float(now) + (0.0 if a.milestone else 1.0))  # still running: at the earliest, it ends today
        es[i], ef[i] = s, e
    return es, ef


def _prepare(acts: list[Act], links: list[Link]):
    by = {a.id: a for a in acts}
    links = [k for k in links if k.before in by and k.after in by]
    into = {i: [] for i in by}
    for k in links:
        into[k.after].append(k)
    return by, links, into, order_of(by, links)


def _holds(before: Act, after: Act) -> bool:
    """Whether the link still matters: what already began can't be held back by what hasn't finished."""
    return not after.done and (before.done or not after.started)


def schedule(acts: list[Act], links: list[Link], cal: Calendar, today: date | None = None) -> Result:
    """`today`: what hasn't been done can't be in the past, so it is pushed to today. None: the plan as written."""
    by, links, into, order = _prepare(acts, links)
    if not by:
        return Result({}, 0, cal.start, 0)
    now = cal.number(today) if today else None
    dur = {i: a.mean for i, a in by.items()}
    es, ef = _forward(order, by, into, cal, now, dur)
    end = max(ef.values())
    rows = {i: Row(es[i], ef[i], lf=end, free=end - ef[i]) for i in order}
    out = {i: [] for i in by}
    for k in links:
        out[k.before].append(k)
    for i in reversed(order):
        r, d = rows[i], ef[i] - es[i]
        for k in out[i]:
            s = rows[k.after]
            # latest end of `i` that doesn't delay the successor past its own latest dates
            late = {"FS": s.ls, "SS": s.ls + d, "FF": s.lf, "SF": s.lf + d}[k.kind] - k.lag
            soon = {"FS": s.es, "SS": s.es + d, "FF": s.ef, "SF": s.ef + d}[k.kind] - k.lag
            if _holds(by[i], by[k.after]):
                r.lf, r.free = min(r.lf, late), min(r.free, soon - r.ef)
        r.ls = r.lf - d
        r.slack = r.ls - r.es
        r.free = max(0.0, min(r.free, r.slack))
        r.critical = r.slack < EPS and not by[i].done
        last = math.ceil(r.ef - EPS) - 1
        r.end = cal.day(last if by[i].done or by[i].started else max(0, last))
        r.start = r.end if by[i].milestone else min(cal.day(math.floor(r.es + EPS)), r.end)
    return Result(rows, end, max(r.end for r in rows.values()), _critical_sd(order, by, into, rows), order)


def _critical_sd(order, by, into, rows) -> float:
    """Deviation of the critical path: variances add up along it."""
    var = {}
    for i in order:
        if rows[i].critical:
            var[i] = by[i].sd ** 2 + max((var[k.before] for k in into[i] if k.before in var), default=0)
    return math.sqrt(max(var.values(), default=0))


def simulate(acts: list[Act], links: list[Link], cal: Calendar, today: date | None = None, due: date | None = None, n: int = 4000) -> dict:
    by, links, into, order = _prepare(acts, links)
    if not by:
        return {"n": 0}
    rng = np.random.default_rng(20261213)  # the same plan always gives the same answer
    dur = {}
    for i, a in by.items():
        if a.three and not a.done and a.worst > a.best:
            w = a.worst - a.best
            dur[i] = a.best + w * rng.beta(1 + 4 * (a.days - a.best) / w, 1 + 4 * (a.worst - a.days) / w, n)
        else:
            dur[i] = np.full(n, a.mean)
    es, ef = _forward(order, by, into, cal, cal.number(today) if today else None, dur, np.maximum)
    end = np.max(np.stack(list(ef.values())), axis=0)
    lf = {i: end.copy() for i in by}
    out = {i: [] for i in by}
    for k in links:
        out[k.before].append(k)
    often = {}
    for i in reversed(order):
        d = ef[i] - es[i]
        for k in out[i]:
            if _holds(by[i], by[k.after]):
                late_start = lf[k.after] - (ef[k.after] - es[k.after])
                late = {"FS": late_start, "SS": late_start + d, "FF": lf[k.after], "SF": lf[k.after] + d}[k.kind] - k.lag
                lf[i] = np.minimum(lf[i], late)
        often[i] = 0.0 if by[i].done else float(np.mean(lf[i] - ef[i] < EPS))

    def when(x: float) -> date:
        return cal.day(max(0, math.ceil(x - EPS) - 1))

    days, count = np.unique(np.maximum(0, np.ceil(end - EPS) - 1).astype(int), return_counts=True)
    res = {"n": n, "mean": float(end.mean()), "sd": float(end.std()), "often": often,
           "p50": when(float(np.percentile(end, 50))), "p80": when(float(np.percentile(end, 80))), "p95": when(float(np.percentile(end, 95))),
           "by_day": [{"date": cal.day(int(d)), "share": float(c) / n} for d, c in zip(days, count)]}
    if due:
        last = cal.number(due)  # working days up to and including the due date
        res["chance"] = float(np.mean(end <= last + (1 if cal.day(last) == due else 0) + EPS))
    return res


def easter(y: int) -> date:
    a, b, c = y % 19, y // 100, y % 100
    d = (19 * a + b - b // 4 - (b - (b + 8) // 25 + 1) // 3 + 15) % 30
    e = (32 + 2 * (b % 4) + 2 * (c // 4) - d - c % 4) % 7
    f = d + e - 7 * ((a + 11 * d + 22 * e) // 451) + 114
    return date(y, f // 31, f % 31 + 1)


def brazil_holidays(y: int) -> list[date]:
    """National holidays plus carnival and Corpus Christi, when universities also stop."""
    e = easter(y)
    fixed = [date(y, m, d) for m, d in ((1, 1), (4, 21), (5, 1), (9, 7), (10, 12), (11, 2), (11, 15), (11, 20), (12, 25))]
    return sorted([*fixed, *(e + timedelta(days=n) for n in (-48, -47, -2, 60))])
