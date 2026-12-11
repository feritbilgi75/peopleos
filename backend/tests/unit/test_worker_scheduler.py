"""Worker scheduler: frequency, retry and failure isolation, with a fake clock."""

from __future__ import annotations

import logging
from datetime import timedelta

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FrozenClock
from app.core.db import build_engine, build_session_factory
from app.worker import JobRunner, ScheduledJob, build_jobs, interval_from_env


def _factory() -> sessionmaker[Session]:
    return build_session_factory(build_engine("sqlite+pysqlite:///:memory:"))


class Counter:
    def __init__(self, fail: bool = False) -> None:
        self.calls = 0
        self.fail = fail

    def __call__(self, db: Session) -> dict[str, int]:
        self.calls += 1
        if self.fail:
            raise RuntimeError("secret person@example.com salary 99000")
        return {"done": self.calls}


def test_job_runs_at_start_then_once_per_interval() -> None:
    clock, body = FrozenClock(), Counter()
    runner = JobRunner(_factory(), clock, [ScheduledJob("j", timedelta(hours=1), body)])
    assert runner.run_due() == {"j": {"done": 1}}
    clock.advance(timedelta(minutes=59))
    assert runner.run_due() == {}
    assert body.calls == 1
    clock.advance(timedelta(minutes=1))
    assert runner.run_due() == {"j": {"done": 2}}
    assert body.calls == 2


def test_failing_job_does_not_stop_the_others_and_retries_sooner(
    caplog: pytest.LogCaptureFixture,
) -> None:
    clock, bad, good = FrozenClock(), Counter(fail=True), Counter()
    jobs = [
        ScheduledJob("bad", timedelta(days=1), bad),
        ScheduledJob("good", timedelta(days=1), good),
    ]
    runner = JobRunner(_factory(), clock, jobs, retry_after=timedelta(minutes=15))
    with caplog.at_level(logging.INFO, logger="peopleos.worker"):
        assert runner.run_due() == {"bad": None, "good": {"done": 1}}
    assert good.calls == 1
    failed = [r for r in caplog.records if r.getMessage() == "job_failed"]
    assert len(failed) == 1
    assert failed[0].__dict__["event"] == "bad" and failed[0].__dict__["error"] == "RuntimeError"
    assert not failed[0].exc_info, "no traceback: database errors can carry row values"
    assert "person@example.com" not in caplog.text and "99000" not in caplog.text
    clock.advance(timedelta(minutes=14))
    assert "bad" not in runner.run_due()
    clock.advance(timedelta(minutes=1))
    assert runner.run_due() == {"bad": None}  # retried after 15 minutes, not after a day
    assert bad.calls == 2 and good.calls == 1


def test_retry_never_waits_longer_than_the_interval() -> None:
    clock, bad = FrozenClock(), Counter(fail=True)
    runner = JobRunner(
        _factory(),
        clock,
        [ScheduledJob("bad", timedelta(minutes=5), bad)],
        retry_after=timedelta(hours=1),
    )
    runner.run_due()
    clock.advance(timedelta(minutes=5))
    assert runner.run_due() == {"bad": None}


def test_each_job_gets_its_own_session() -> None:
    seen: list[Session] = []

    def body(db: Session) -> dict[str, int]:
        seen.append(db)
        return {}

    JobRunner(
        _factory(),
        FrozenClock(),
        [ScheduledJob("a", timedelta(days=1), body), ScheduledJob("b", timedelta(days=1), body)],
    ).run_due()
    assert len(seen) == 2 and seen[0] is not seen[1]


def test_default_jobs_and_interval_override(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.container import Ports

    clock = FrozenClock()
    jobs = {j.name: j.interval for j in build_jobs(Ports(), clock)}
    assert jobs == {
        "certification_expiry": timedelta(days=1),
        "lifecycle_overdue": timedelta(days=1),
        "career_sync": timedelta(hours=1),
        "lifecycle_access": timedelta(minutes=1),
        "lifecycle_file_retention": timedelta(days=1),
    }
    forced = {j.interval for j in build_jobs(Ports(), clock, interval=timedelta(seconds=30))}
    assert forced == {timedelta(seconds=30)}
    monkeypatch.delenv("PEOPLEOS_JOBS_INTERVAL_SECONDS", raising=False)
    assert interval_from_env() is None
    monkeypatch.setenv("PEOPLEOS_JOBS_INTERVAL_SECONDS", "90")
    assert interval_from_env() == timedelta(seconds=90)
    monkeypatch.setenv("PEOPLEOS_JOBS_INTERVAL_SECONDS", "0")
    with pytest.raises(SystemExit):
        interval_from_env()
