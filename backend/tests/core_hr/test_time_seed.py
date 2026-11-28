"""The demo data of the time slice: deterministic, coherent with the balances, fast."""

from __future__ import annotations

import hashlib
import time
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

import app.modules.core_hr.seed_m1 as seed_m1
from app.core.db import build_session_factory
from app.models_registry import metadata
from app.modules.core_hr.attendance.models import (
    HrAbsence,
    HrFlexArrangement,
    HrTimeEntry,
    HrTimesheet,
)
from app.modules.core_hr.models import HrCompensation, HrEmployee, HrLeaveBalance
from app.platform.identity.passwords import PasswordHasher
from app.seed import seed
from tests.conftest import Ctx


@contextmanager
def seeded(employees: int, *, with_attendance: bool = True) -> Iterator[Session]:
    engine = create_engine(
        "sqlite+pysqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    metadata.create_all(engine)
    original = seed_m1.seed_attendance
    if not with_attendance:
        seed_m1.seed_attendance = lambda db, rng, ports: None  # type: ignore[assignment]
    try:
        with build_session_factory(engine)() as db, db.begin():
            seed(
                db,
                employees=employees,
                password="x" * 12,
                hasher=PasswordHasher(n=2**10),
                year=2026,
            )
        with build_session_factory(engine)() as db:
            yield db
    finally:
        seed_m1.seed_attendance = original
        metadata.drop_all(engine)
        engine.dispose()


def digest(db: Session, model: type, *columns: str) -> str:
    order = getattr(model, "id", None) or getattr(model, columns[0])
    rows = db.execute(select(model).order_by(order)).scalars()
    h = hashlib.sha256()
    for r in rows:
        h.update(repr([getattr(r, c) for c in columns]).encode())
    return h.hexdigest()


def attendance_digest(db: Session) -> str:
    return "|".join(
        (
            digest(db, HrAbsence, "employee_id", "kind", "start_date", "end_date", "days"),
            digest(
                db, HrTimesheet, "employee_id", "iso_year", "iso_week", "status", "total_minutes"
            ),
            digest(db, HrTimeEntry, "employee_id", "work_date", "clock_in", "clock_out", "minutes"),
            digest(
                db, HrFlexArrangement, "employee_id", "kind", "weekdays", "start_date", "status"
            ),
        )
    )


def test_attendance_seed_is_deterministic() -> None:
    with seeded(60) as first, seeded(60) as second:
        assert attendance_digest(first) == attendance_digest(second)


def test_existing_seed_values_do_not_move() -> None:
    """The time seed has its own generator: every other table is identical without it."""
    with seeded(60) as full, seeded(60, with_attendance=False) as bare:
        for model, cols in (
            (
                HrEmployee,
                ("employee_number", "first_name", "last_name", "hire_date", "phone", "location"),
            ),
            (HrCompensation, ("employee_id", "annual_base", "pay_grade")),
            (HrLeaveBalance, ("employee_id", "leave_type", "year", "entitled_days", "used_days")),
        ):
            assert digest(full, model, *cols) == digest(bare, model, *cols), model.__name__
        assert full.execute(select(func.count()).select_from(HrAbsence)).scalar_one() > 0
        assert bare.execute(select(func.count()).select_from(HrAbsence)).scalar_one() == 0


def test_absences_cover_12_to_24_months_without_overlap(ctx: Ctx) -> None:
    today = datetime.now(UTC).date()
    with ctx.db() as db:
        rows = (
            db.execute(select(HrAbsence).order_by(HrAbsence.employee_id, HrAbsence.start_date))
            .scalars()
            .all()
        )
        hired = {e.id: e.hire_date for e in db.execute(select(HrEmployee)).scalars()}
    assert rows
    assert min(a.start_date for a in rows) >= today - timedelta(days=730 + 7)
    assert any(a.start_date < today - timedelta(days=365) for a in rows)  # more than a year back
    assert {a.kind for a in rows} == {"leave", "sick", "unpaid", "unexcused"}
    last_end: dict[int, date] = {}
    for a in rows:
        assert a.end_date >= a.start_date
        assert a.start_date > hired[a.employee_id]
        assert a.start_date.weekday() < 5
        assert a.days == Decimal(
            sum(
                1
                for i in range((a.end_date - a.start_date).days + 1)
                if (a.start_date + timedelta(days=i)).weekday() < 5
            )
        )
        assert a.start_date > last_end.get(a.employee_id, date.min), "absences overlap"
        last_end[a.employee_id] = a.end_date


def test_current_year_taken_days_equal_used_days(ctx: Ctx) -> None:
    with ctx.db() as db:
        taken: dict[tuple[int, str], Decimal] = defaultdict(Decimal)
        for a in db.execute(
            select(HrAbsence).where(HrAbsence.start_date >= date(2026, 1, 1))
        ).scalars():
            taken[(a.employee_id, "sick" if a.kind == "sick" else "other")] += a.days
        used: dict[tuple[int, str], Decimal] = defaultdict(Decimal)
        for b in db.execute(select(HrLeaveBalance).where(HrLeaveBalance.year == 2026)).scalars():
            used[(b.employee_id, "sick" if b.leave_type == "sick" else "other")] += b.used_days
    assert {k: v for k, v in used.items() if v} == {k: v for k, v in taken.items() if v}


def test_demo_people_have_week_detail_and_a_pending_timesheet(ctx: Ctx) -> None:
    with ctx.db() as db:
        sheets = (
            db.execute(
                select(HrTimesheet).where(HrTimesheet.employee_id == ctx.employee_id("employee"))
            )
            .scalars()
            .all()
        )
        entries = db.execute(
            select(func.count())
            .select_from(HrTimeEntry)
            .where(HrTimeEntry.employee_id == ctx.employee_id("employee"))
        ).scalar_one()
    assert sheets
    assert entries == 5 * 8  # five weekdays in each of the eight detailed weeks
    assert sum(1 for s in sheets if s.status == "submitted") == 1  # the demo manager can decide it
    assert all(s.overtime_minutes == max(0, s.total_minutes - 2700) for s in sheets)


def test_flex_seed_has_one_request_waiting_for_the_manager(ctx: Ctx) -> None:
    with ctx.db() as db:
        waiting = (
            db.execute(select(HrFlexArrangement).where(HrFlexArrangement.status == "requested"))
            .scalars()
            .all()
        )
    assert len(waiting) == 1
    assert waiting[0].kind == "compressed_week"


def test_seed_time_grows_linearly() -> None:
    """A guard against quadratic code: 600 people must seed the time slice in seconds."""
    started = time.perf_counter()
    with seeded(600) as db:
        assert db.execute(select(func.count()).select_from(HrAbsence)).scalar_one() > 3000
    assert time.perf_counter() - started < 30
