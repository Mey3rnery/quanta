"""The hour of each record, on a clock that moves in steps like the one of Windows."""

from datetime import UTC, datetime, timedelta

from quanta import db


def test_two_records_never_share_the_same_instant(monkeypatch):
    class Stopped(datetime):
        at = datetime(2030, 1, 1, tzinfo=UTC)

        @classmethod
        def now(cls, tz=None):
            return cls.at

    monkeypatch.setattr(db, "datetime", Stopped)
    monkeypatch.setattr(db, "_last", datetime(2029, 1, 1, tzinfo=UTC))
    times = [db.utcnow() for _ in range(50)]
    assert times == sorted(set(times)) and times[-1] - times[0] < timedelta(milliseconds=1)
    Stopped.at = datetime(2029, 12, 31, tzinfo=UTC)  # the clock was set back by a day
    assert db.utcnow() == Stopped.at
