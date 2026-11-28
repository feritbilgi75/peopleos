"""HRIS seed: base rows for every employee and the opt-in 24-month workforce history.

The history feeds Module 3 (MODULE3_PLAN.md section 3.3). These tests check that it is
deterministic, internally consistent, close to the requested headcount, and that it never
moves the values of the base seed (``Random(411)``). All people are fictional.
"""

from __future__ import annotations

import hashlib
import json
import random
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from statistics import median

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import build_engine, build_session_factory
from app.models_registry import metadata
from app.modules.core_hr.hris import seed as hris_seed
from app.modules.core_hr.hris.adapters import SqlEmploymentHistory, SqlWorkforceFacts
from app.modules.core_hr.hris.domain import TERMINATION_REASONS
from app.modules.core_hr.hris.models import HrContract, HrJobHistory, HrQualification
from app.modules.core_hr.hris.seed import (
    HIDDEN_COEFFICIENTS,
    HISTORY_AS_OF,
    HISTORY_ENV,
    HistorySummary,
    seed_workforce_history,
)
from app.modules.core_hr.models import HrCompensation, HrEmployee, HrLeaveBalance
from app.platform.identity.models import UserAccount
from app.platform.identity.passwords import PasswordHasher
from app.seed import seed

START = HISTORY_AS_OF.replace(year=HISTORY_AS_OF.year - 2)


@contextmanager
def seeded(employees: int = 240) -> Iterator[Session]:
    """A fresh in-memory database seeded like the app does, history off (default)."""
    engine = build_engine("sqlite+pysqlite:///:memory:")
    metadata.create_all(engine)
    with build_session_factory(engine)() as db, db.begin():
        seed(db, employees=employees, password="x", hasher=PasswordHasher(n=2**10), year=2026)
        yield db
    engine.dispose()


def history(db: Session) -> HistorySummary:
    summary = seed_workforce_history(db, random.Random(hris_seed.SEED), HISTORY_AS_OF)
    db.flush()
    return summary


def digest(db: Session, *models: type) -> str:
    """Hash of every column of every row, so any shifted value changes it."""
    h = hashlib.sha256()
    for model in models:
        cols = [c.name for c in model.__table__.columns]  # type: ignore[attr-defined]
        keys = list(model.__table__.primary_key.columns)  # type: ignore[attr-defined]
        rows = db.execute(select(model).order_by(*keys)).scalars()
        for r in rows:
            h.update(json.dumps([str(getattr(r, c)) for c in cols]).encode())
    return h.hexdigest()


# --- Base rows --------------------------------------------------------------------------


def test_every_employee_gets_a_hire_row_and_one_active_contract() -> None:
    with seeded(60) as db:
        ids = list(db.execute(select(HrEmployee.id)).scalars())
        hires = dict(
            db.execute(
                select(HrJobHistory.employee_id, func.count())
                .where(HrJobHistory.change_type == "hire")
                .group_by(HrJobHistory.employee_id)
            ).all()
        )
        active = dict(
            db.execute(
                select(HrContract.employee_id, func.count())
                .where(HrContract.status == "active")
                .group_by(HrContract.employee_id)
            ).all()
        )
        assert all(hires.get(i) == 1 for i in ids)
        assert all(active.get(i) == 1 for i in ids)
        assert db.scalar(select(func.count()).select_from(HrQualification)) > 0
        assert not db.scalars(
            select(HrJobHistory).where(HrJobHistory.source != "synthetic_seed")
        ).all()


def test_baseline_hire_row_matches_the_employee_record() -> None:
    with seeded(60) as db:
        for e in db.execute(select(HrEmployee)).scalars():
            hire = db.execute(
                select(HrJobHistory).where(
                    HrJobHistory.employee_id == e.id, HrJobHistory.change_type == "hire"
                )
            ).scalar_one()
            assert hire.effective_date == e.hire_date
            assert (hire.department_id, hire.manager_id) == (e.department_id, e.manager_id)
            assert e.job_title.endswith(hire.job_title) or hire.job_title == e.job_title


def test_contractors_hold_a_current_fixed_term_contract() -> None:
    with seeded(200) as db:
        rows = db.execute(
            select(HrEmployee, HrContract)
            .join(HrContract, HrContract.employee_id == HrEmployee.id)
            .where(HrEmployee.employment_type == "contractor")
        ).all()
        assert rows
        for e, c in rows:
            assert c.contract_type == "fixed_term" and c.end_date is not None
            assert c.start_date <= HISTORY_AS_OF <= c.end_date
            assert c.start_date >= e.hire_date


def test_baseline_does_not_shift_existing_seed_values(monkeypatch: pytest.MonkeyPatch) -> None:
    models = (HrEmployee, HrCompensation, HrLeaveBalance)
    with seeded(80) as db:
        with_hris = [digest(db, m) for m in models]
        accounts = db.scalar(select(func.count()).select_from(UserAccount))
    monkeypatch.setattr("app.modules.core_hr.seed_m1.seed_hris", lambda *a, **k: None)
    with seeded(80) as db:
        without = [digest(db, m) for m in models]
        assert db.scalar(select(func.count()).select_from(HrContract)) == 0
    assert with_hris == without
    assert accounts == 6


def test_default_seed_terminates_nobody() -> None:
    with seeded(80) as db:
        assert (
            db.scalar(
                select(func.count()).select_from(HrEmployee).where(HrEmployee.status != "active")
            )
            == 0
        )


def test_history_is_opt_in_through_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(HISTORY_ENV, "1")
    with seeded(120) as db:
        terminated = db.scalar(
            select(func.count()).select_from(HrEmployee).where(HrEmployee.status == "terminated")
        )
        assert terminated and terminated > 0
    monkeypatch.setenv(HISTORY_ENV, "0")
    with seeded(120) as db:
        assert (
            db.scalar(
                select(func.count())
                .select_from(HrEmployee)
                .where(HrEmployee.status == "terminated")
            )
            == 0
        )


# --- 24-month history -------------------------------------------------------------------


def test_history_is_deterministic() -> None:
    results = []
    for _ in range(2):
        with seeded(120) as db:
            summary = history(db)
            results.append((summary, digest(db, HrEmployee), digest(db, HrJobHistory)))
    assert results[0] == results[1]
    assert results[0][0].voluntary_leavers > 0


def test_history_does_not_touch_base_columns_of_survivors() -> None:
    with seeded(120) as db:
        before = {
            e.id: (e.first_name, e.work_email, e.hire_date, e.birth_date, e.phone, e.job_title)
            for e in db.execute(select(HrEmployee)).scalars()
        }
        history(db)
        for e in db.execute(select(HrEmployee).where(HrEmployee.id.in_(before))).scalars():
            assert before[e.id] == (
                e.first_name,
                e.work_email,
                e.hire_date,
                e.birth_date,
                e.phone,
                e.job_title,
            )


def test_history_leavers_are_consistent_240() -> None:
    with seeded(240) as db:
        summary = history(db)
        leavers = (
            db.execute(select(HrEmployee).where(HrEmployee.status == "terminated")).scalars().all()
        )
        assert len(leavers) == summary.voluntary_leavers + summary.involuntary_leavers
        # Annual rate between 6% and 25% of the starting workforce.
        assert 0.12 * 240 <= len(leavers) <= 0.5 * 240
        assert summary.voluntary_leavers > summary.involuntary_leavers > 0
        for e in leavers:
            assert e.termination_date is not None
            assert START <= e.termination_date <= HISTORY_AS_OF
            assert e.termination_date > e.hire_date
            assert e.termination_reason in TERMINATION_REASONS
            assert e.manager_id is None
            rows = (
                db.execute(
                    select(HrJobHistory).where(
                        HrJobHistory.employee_id == e.id, HrJobHistory.change_type == "termination"
                    )
                )
                .scalars()
                .all()
            )
            assert len(rows) == 1
            assert rows[0].effective_date == e.termination_date
            assert rows[0].termination_type == TERMINATION_REASONS[e.termination_reason]
            assert rows[0].source == "synthetic_seed"
            assert rows[0].manager_id is not None  # the line is kept in history
            contracts = (
                db.execute(select(HrContract).where(HrContract.employee_id == e.id)).scalars().all()
            )
            assert all(c.status == "ended" for c in contracts)
            assert all(
                c.end_date is not None and c.end_date <= e.termination_date for c in contracts
            )


def test_history_keeps_headcount_close_to_requested_size() -> None:
    with seeded(240) as db:
        summary = history(db)
        assert abs(summary.active_after - 240) <= 0.05 * 240
        assert summary.active_after == db.scalar(
            select(func.count()).select_from(HrEmployee).where(HrEmployee.status == "active")
        )
        # One active contract per active employee, none for leavers.
        assert summary.active_after == db.scalar(
            select(func.count()).select_from(HrContract).where(HrContract.status == "active")
        )


def test_history_new_hires_are_complete_and_inside_the_window() -> None:
    with seeded(240) as db:
        summary = history(db)
        newcomers = (
            db.execute(select(HrEmployee).where(HrEmployee.employee_number > "CV-10240"))
            .scalars()
            .all()
        )
        assert len(newcomers) == summary.hires > 0
        numbers = [e.employee_number for e in newcomers]
        assert len(set(numbers)) == len(numbers)
        emails = {e.work_email for e in db.execute(select(HrEmployee)).scalars()}
        assert len(emails) == db.scalar(select(func.count()).select_from(HrEmployee))
        assert all(e.work_email.endswith("@corvane.example") for e in newcomers)
        for e in newcomers:
            assert START <= e.hire_date <= HISTORY_AS_OF
            assert db.get(HrCompensation, e.id) is not None
            assert (
                db.scalar(
                    select(func.count())
                    .select_from(HrLeaveBalance)
                    .where(HrLeaveBalance.employee_id == e.id)
                )
                == 3
            )
            hire = db.execute(
                select(HrJobHistory).where(
                    HrJobHistory.employee_id == e.id, HrJobHistory.change_type == "hire"
                )
            ).scalar_one()
            assert hire.effective_date == e.hire_date


def test_history_never_ends_the_line_at_a_leaver_or_a_demo_account() -> None:
    with seeded(240) as db:
        history(db)
        status = dict(db.execute(select(HrEmployee.id, HrEmployee.status)).all())
        for e in db.execute(select(HrEmployee).where(HrEmployee.status == "active")).scalars():
            assert e.manager_id is None or status[e.manager_id] == "active"
        demo = db.execute(select(UserAccount.employee_id)).scalars().all()
        assert demo and all(status[i] == "active" for i in demo)


def test_leavers_leave_sooner_than_stayers_as_the_hidden_model_says() -> None:
    assert HIDDEN_COEFFICIENTS["short_tenure"] > 0 and HIDDEN_COEFFICIENTS["low_pay_position"] > 0
    with seeded(240) as db:
        history(db)
        gone = [
            (e.termination_date - e.hire_date).days
            for e in db.execute(
                select(HrEmployee).where(HrEmployee.status == "terminated")
            ).scalars()
            if e.termination_date
        ]
        stayed = [
            (HISTORY_AS_OF - e.hire_date).days
            for e in db.execute(select(HrEmployee).where(HrEmployee.status == "active")).scalars()
        ]
        assert median(gone) < 0.75 * median(stayed)


def test_history_works_at_5000_employees() -> None:
    with seeded(5000) as db:
        summary = history(db)
        assert summary.active_before == 5000
        assert abs(summary.active_after - 5000) <= 0.03 * 5000
        leavers = summary.voluntary_leavers + summary.involuntary_leavers
        assert 0.12 * 5000 <= leavers <= 0.4 * 5000
        assert (
            db.scalar(
                select(func.count()).select_from(HrContract).where(HrContract.status == "active")
            )
            == summary.active_after
        )


# --- Ports over the history -------------------------------------------------------------


def test_employment_history_port_returns_leavers_with_type_and_line() -> None:
    with seeded(240) as db:
        summary = history(db)
        spells = SqlEmploymentHistory(db).spells(start=START, end=HISTORY_AS_OF)
        leavers = [s for s in spells if s.termination_date is not None]
        assert len(leavers) == summary.voluntary_leavers + summary.involuntary_leavers
        assert {s.termination_type for s in leavers} == {"voluntary", "involuntary"}
        assert (
            sum(1 for s in leavers if s.termination_type == "voluntary")
            == summary.voluntary_leavers
        )
        assert all(s.manager_id is not None for s in leavers)
        assert all(s.pay_grade for s in spells)
        assert {str(s.fte) for s in spells} <= {"1.0", "0.5", "0"}
        # A window after everyone left a spell excludes the leavers.
        recent = SqlEmploymentHistory(db).spells(start=HISTORY_AS_OF, end=HISTORY_AS_OF)
        assert all(
            s.termination_date is None or s.termination_date >= HISTORY_AS_OF for s in recent
        )


def test_workforce_facts_snapshot_matches_a_manual_count() -> None:
    with seeded(240) as db:
        history(db)
        for months_back in (0, 12, 24):
            as_of = HISTORY_AS_OF - timedelta(days=30 * months_back)
            manual = db.scalar(
                select(func.count())
                .select_from(HrEmployee)
                .where(
                    HrEmployee.hire_date <= as_of,
                    (HrEmployee.termination_date.is_(None)) | (HrEmployee.termination_date > as_of),
                )
            )
            facts = SqlWorkforceFacts(db).employees_as_of(as_of)
            assert len(facts) == manual
            assert {f.status for f in facts} == {"active"}
        # Headcount grows over the window: the base seed keeps hiring.
        assert len(SqlWorkforceFacts(db).employees_as_of(HISTORY_AS_OF)) > len(
            SqlWorkforceFacts(db).employees_as_of(START)
        )


def test_workforce_job_events_cover_hires_and_exits() -> None:
    with seeded(240) as db:
        summary = history(db)
        events = SqlWorkforceFacts(db).job_events(START, HISTORY_AS_OF)
        by_type: dict[str, int] = {}
        for ev in events:
            by_type[ev.change_type] = by_type.get(ev.change_type, 0) + 1
        assert by_type["termination"] == summary.voluntary_leavers + summary.involuntary_leavers
        assert by_type["hire"] >= summary.hires
        assert all(START <= ev.effective_date <= HISTORY_AS_OF for ev in events)
        assert [e.effective_date for e in events] == sorted(e.effective_date for e in events)
