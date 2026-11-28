"""Helpers shared by the Module 2 career tests (no tests live here).

The demo organisation has 40 people and no career data: the career seed skips small
organisations. Ratings and passed courses come from small fakes behind the Module 2
ports, so each test states exactly the facts the high potential rule reads.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select, update

from app.modules.core_hr.adapters import SqlCoreHRDirectory
from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.org.adapters import SqlOrgDirectory
from app.modules.talent.career.models import (
    TaCareerPath,
    TaCareerStep,
    TaCareerStepSkill,
    TaCareerTarget,
)
from app.modules.talent.models import TaEmployeeSkill
from app.modules.talent.performance.models import TaReviewCycle
from app.modules.talent.ports import EnrolmentDTO, RatingDTO
from app.modules.talent.recruiting.models import TaRequisition, TaRequisitionSkill
from app.platform.audit.models import AuditEventRow
from app.platform.identity.accounts import AccountDirectory
from app.platform.notifications.models import NtfNotification, NtfOutboxEvent
from tests.conftest import Ctx

API = "/api/v1/talent/career"
RECRUITING = "/api/v1/talent/recruiting"
LEARNING = "/api/v1/talent/learning"


# --- Fakes behind the Module 2 ports ------------------------------------------------------------


@dataclass
class Facts:
    """What the fake ports return. A test changes it before it calls the API."""

    ratings: dict[int, tuple[int, float | None]] = field(default_factory=dict)
    passed: dict[int, int] = field(default_factory=dict)


class FakePerformance:
    def __init__(self, cycle_id: int, facts: Facts) -> None:
        self._cycle, self._facts = cycle_id, facts

    def released_cycles(self) -> list[tuple[int, str, date, date]]:
        return [(self._cycle, "Test cycle", date(2026, 1, 1), date(2026, 6, 30))]

    def ratings(self, cycle_id: int) -> list[RatingDTO]:
        return [
            RatingDTO(emp, self._cycle, rating, progress)
            for emp, (rating, progress) in sorted(self._facts.ratings.items())
        ]

    def latest_rating(self, employee_id: int) -> RatingDTO | None:
        found = self._facts.ratings.get(employee_id)
        return None if found is None else RatingDTO(employee_id, self._cycle, *found)


class FakeLearning:
    def __init__(self, today: date, facts: Facts) -> None:
        self._today, self._facts = today, facts

    def enrolments(self, *, since: date, until: date) -> list[EnrolmentDTO]:
        day = self._today - timedelta(days=30)
        return [
            EnrolmentDTO(emp, f"c{i}", "python", "completed", "pass", 8, day, day)
            for emp, n in sorted(self._facts.passed.items())
            for i in range(n)
        ]

    def certifications(self, *, as_of: date) -> list[Any]:
        return []

    def skill_supply(self) -> dict[str, dict[int, int]]:
        return {}


def install_fakes(ctx: Ctx) -> Facts:
    """Swap the performance and learning ports of this test's app for fakes."""
    with ctx.db() as db:
        cycle_id = db.execute(
            select(TaReviewCycle.id).where(TaReviewCycle.status == "released").limit(1)
        ).scalar_one()
    facts = Facts()
    ports = ctx.client.app.state.container.ports
    ports.performance_facts = lambda db: FakePerformance(cycle_id, facts)
    ports.learning_facts = lambda db: FakeLearning(ctx.clock.now().date(), facts)
    return facts


# --- People -------------------------------------------------------------------------------------


def reports_of(ctx: Ctx, role: str) -> set[int]:
    with ctx.db() as db:
        return set(SqlCoreHRDirectory(db).reports_of(ctx.employee_id(role)))


def demo_ids(ctx: Ctx) -> set[int]:
    with ctx.db() as db:
        return {a.employee_id for a in AccountDirectory(db).all_workforce() if a.employee_id}


def strangers(ctx: Ctx, count: int = 3) -> list[int]:
    """Active employees who are not demo accounts and not in the manager's reporting line."""
    skip = reports_of(ctx, "manager") | demo_ids(ctx) | {ctx.employee_id("manager")}
    with ctx.db() as db:
        rows = db.execute(
            select(HrEmployee.id).where(HrEmployee.status != "terminated").order_by(HrEmployee.id)
        ).scalars()
        return [e for e in rows if e not in skip][:count]


def team_members(ctx: Ctx, count: int = 2) -> list[int]:
    """Reports of the manager who are not demo accounts (Ayla is a demo account)."""
    skip = demo_ids(ctx)
    return [e for e in sorted(reports_of(ctx, "manager")) if e not in skip][:count]


def terminate(ctx: Ctx, employee_id: int) -> None:
    with ctx.db() as db, db.begin():
        db.execute(
            update(HrEmployee)
            .where(HrEmployee.id == employee_id)
            .values(status="terminated", termination_date=date(2026, 1, 1))
        )


def positions(ctx: Ctx, count: int = 2) -> list[Any]:
    with ctx.db() as db:
        return SqlOrgDirectory(db).positions(department_id=None, status="active")[:count]


# --- Career data --------------------------------------------------------------------------------


def make_path(
    ctx: Ctx,
    key: str = "eng",
    steps: list[tuple[str, list[tuple[str, int, int]]]] | None = None,
    active: bool = True,
) -> list[int]:
    """A career path. ``steps``: (title, [(skill, required level, weight)]). Returns step ids."""
    steps = steps or [
        ("Engineer", [("python", 3, 2), ("sql", 2, 1)]),
        ("Senior Engineer", [("python", 4, 3), ("sql", 3, 2), ("cloud", 3, 1)]),
    ]
    ids: list[int] = []
    with ctx.db() as db, db.begin():
        db.add(TaCareerPath(key=key, name=f"Path {key}", active=active))
        for position, (title, skills) in enumerate(steps, start=1):
            step = TaCareerStep(path_key=key, position=position, title=title)
            db.add(step)
            db.flush()
            ids.append(step.id)
            db.add_all(
                TaCareerStepSkill(step_id=step.id, skill_key=s, required_level=lvl, weight=w)
                for s, lvl, w in skills
            )
    return ids


def set_target(ctx: Ctx, employee_id: int, step_id: int) -> None:
    with ctx.db() as db, db.begin():
        db.add(TaCareerTarget(employee_id=employee_id, step_id=step_id, set_at=ctx.clock.now()))


def set_level(ctx: Ctx, employee_id: int, skill: str, level: int | None) -> None:
    with ctx.db() as db, db.begin():
        row = db.get(TaEmployeeSkill, (employee_id, skill))
        if row is not None:
            db.delete(row)
            db.flush()
        if level is not None:
            db.add(TaEmployeeSkill(employee_id=employee_id, skill_key=skill, level=level))


def make_requisition(
    ctx: Ctx,
    *,
    title: str = "Senior Engineer",
    visibility: str = "internal",
    status: str = "open",
    hiring_manager: int | None = None,
    skills: list[tuple[str, int, int, bool]] | None = None,
) -> int:
    """A requisition written straight into the recruiting table."""
    manager = hiring_manager if hiring_manager is not None else ctx.employee_id("hr_admin")
    now = ctx.clock.now()
    with ctx.db() as db, db.begin():
        with_dept = db.execute(select(HrEmployee.department_id).limit(1)).scalar_one()
        req = TaRequisition(
            title=title,
            department_id=with_dept,
            hiring_manager_employee_id=manager,
            headcount=1,
            status=status,
            visibility=visibility,
            created_by_user_id=ctx.user_id("hr_admin"),
            created_at=now,
            opened_at=now if status == "open" else None,
        )
        db.add(req)
        db.flush()
        db.add_all(
            TaRequisitionSkill(
                requisition_id=req.id, skill_key=s, min_level=lvl, weight=w, required=need
            )
            for s, lvl, w, need in skills or []
        )
        return req.id


# --- Reading the audit log and notifications ----------------------------------------------------


def audit(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow)
                .where(AuditEventRow.event_type == event_type)
                .order_by(AuditEventRow.id)
            ).scalars()
        )


def denials(ctx: Ctx, reason: str) -> list[AuditEventRow]:
    return [e for e in audit(ctx, "access.denied") if (e.details or {}).get("reason") == reason]


def notices(ctx: Ctx, role: str, title: str | None = None) -> list[NtfNotification]:
    user = ctx.user_id(role)
    with ctx.db() as db:
        rows = db.execute(
            select(NtfNotification).where(NtfNotification.recipient_user_id == user)
        ).scalars()
        return [n for n in rows if title is None or n.title == title]


def events(ctx: Ctx, event_type: str) -> list[NtfOutboxEvent]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(NtfOutboxEvent)
                .where(NtfOutboxEvent.event_type == event_type)
                .order_by(NtfOutboxEvent.id)
            ).scalars()
        )
