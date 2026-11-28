"""Worker jobs against the real services and the seeded database (fake clock)."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from app.core.clock import FrozenClock
from app.platform.notifications.models import NtfOutboxEvent
from app.worker import JobRunner, build_jobs
from tests.conftest import Ctx
from tests.talent.test_career_api import _applied, _move
from tests.talent.test_learning_api import new_cert_type, record_cert
from tests.talent.test_lifecycle_api import _active_case, _dept_of, _free_employee, _today


def _runner(ctx: Ctx) -> JobRunner:
    c = ctx.client.app.state.container
    assert isinstance(ctx.clock, FrozenClock)
    return JobRunner(c.session_factory, ctx.clock, build_jobs(c.ports, ctx.clock))


def _count(ctx: Ctx, event_type: str) -> int:
    with ctx.db() as db:
        return int(
            db.scalar(
                select(func.count())
                .select_from(NtfOutboxEvent)
                .where(NtfOutboxEvent.event_type == event_type)
            )
            or 0
        )


def test_certification_reminder_is_sent_once_however_often_the_job_runs(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    ayla = ctx.employee_id("employee")
    new_cert_type(ctx, hr, skill_key=None, grants_level=None)
    expires = (ctx.clock.now().date() + timedelta(days=20)).isoformat()
    record_cert(ctx, hr, ayla, issued_on="2026-01-01", expires_on=expires)
    runner = _runner(ctx)
    first = runner.run_due()["certification_expiry"]
    assert first is not None and first["reminders"] >= 1  # the seed has expiring ones too
    sent = _count(ctx, "certification.expiring")
    assert sent >= 1
    ctx.clock.advance(timedelta(days=1))  # the job is due again; nothing new is owed
    second = runner.run_due()["certification_expiry"]
    assert second is not None and second["reminders"] == 0
    assert _count(ctx, "certification.expiring") == sent


def test_overdue_task_reminder_is_sent_once_by_the_job(ctx: Ctx) -> None:
    hr, hr_admin = ctx.as_role("hr_specialist"), ctx.as_role("hr_admin")
    other = _free_employee(ctx, dept=_dept_of(ctx, "manager"))
    _active_case(ctx, hr, hr_admin, other, "onboarding", _today(ctx))
    ctx.clock.advance(timedelta(days=10))
    runner = _runner(ctx)
    first = runner.run_due()["lifecycle_overdue"]
    assert first is not None and first["tasks"] > 0 and first["notified"] > 0
    sent = _count(ctx, "lifecycle.task_overdue")
    assert sent > 0
    ctx.clock.advance(timedelta(days=1))
    again = runner.run_due()["lifecycle_overdue"]
    assert again is not None and again["tasks"] == 0
    assert _count(ctx, "lifecycle.task_overdue") == sent
    # The job leaves an audit row with a system actor, not a person.
    from app.platform.audit.models import AuditEventRow

    with ctx.db() as db:
        row = db.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "lifecycle.overdue_notified")
        ).scalar_one()
        assert row.actor_label == "system@worker"


def test_career_sync_job_handles_each_stage_change_once(ctx: Ctx) -> None:
    employee, hr = ctx.as_role("employee"), ctx.as_role("hr_specialist")
    _, app_id = _applied(ctx, employee)
    _move(ctx, hr, app_id, "screening")
    runner = _runner(ctx)
    first = runner.run_due()["career_sync"]
    assert first is not None and first["handled"] >= 1 and first["applicant"] >= 1
    assert _count(ctx, "internal.stage_changed") == 1
    ctx.clock.advance(timedelta(hours=2))
    second = runner.run_due()["career_sync"]
    assert second is not None and second["handled"] == 0
    assert _count(ctx, "internal.stage_changed") == 1


def test_one_failing_job_does_not_block_the_others(ctx: Ctx) -> None:
    c = ctx.client.app.state.container
    jobs = build_jobs(c.ports, ctx.clock)
    jobs[0].body = lambda db: 1 / 0  # type: ignore[assignment,return-value]
    results = JobRunner(c.session_factory, ctx.clock, jobs).run_due()
    assert results["certification_expiry"] is None
    assert results["lifecycle_overdue"] is not None and results["career_sync"] is not None
