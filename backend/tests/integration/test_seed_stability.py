"""The default seed keeps its existing values (plan risk R3).

The base seed is driven by ``Random(411)``. Modules 1 to 3 add their own generators, so the
people, pay, leave balances and skills of the base seed must not move, and Module 4 reference
data must stay as it was. A pinned digest of those rows catches any drift. The digest was
computed on ``main`` before the Module 1 org assignment was added, so it proves the new
position assignments changed nothing else.

If a change to the base seed is intended, recompute the digests with ``digest()`` and say why
in the commit message. Never edit a digest to make a test pass.
"""

from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from unittest.mock import patch

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.clock import FrozenClock
from app.core.db import build_engine, build_session_factory
from app.models_registry import metadata
from app.modules.core_hr.models import HrCompensation, HrDepartment, HrEmployee, HrLeaveBalance
from app.modules.experience.decision.models import XpRoleRequirement
from app.modules.experience.workflows.models import XpWorkflowDefinition
from app.modules.talent.models import TaCourse, TaSkill
from app.platform.identity.passwords import PasswordHasher
from app.seed import seed

# Columns of the base seed. ``position_id`` and ``hr_department.parent_id`` are set by the
# Module 1 org seed on purpose, so they are not part of the digest.
EMPLOYEE_COLUMNS = (
    "employee_number",
    "first_name",
    "last_name",
    "work_email",
    "job_title",
    "department_id",
    "manager_id",
    "location",
    "hire_date",
    "employment_type",
    "birth_date",
    "phone",
    "home_city",
)

# Recomputed on 2026-12-10 for one intended addition: the example request type
# ``equipment_purchase`` (FR-WORKFLOW-013) is a new ``xp_workflow_definition`` row. With that
# one row left out, the digests equal the earlier pins
# (40: c873c4433ee8...0d36b64, 240: d6f6fdabf531...379cd05), so nothing else moved.
PINNED = {
    40: "e3a3093e57e31b3507fb9a83b145c76e70cd7cd02cfc6bfb82455ee224136a96",
    240: "60ae851c1d5983d6140494a78ba071170746ed3423af8ee6666529f26deeef45",
}


def _plain(value: object) -> object:
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, date):
        return value.isoformat()
    return value


def digest(db: Session) -> str:
    rows: list[object] = []
    for e in db.execute(select(HrEmployee).order_by(HrEmployee.id)).scalars():
        rows.append(["employee", *(_plain(getattr(e, c)) for c in EMPLOYEE_COLUMNS)])
    for d in db.execute(select(HrDepartment).order_by(HrDepartment.id)).scalars():
        rows.append(["department", d.code, d.name, d.head_employee_id])
    for c in db.execute(select(HrCompensation).order_by(HrCompensation.employee_id)).scalars():
        rows.append(
            [
                "pay",
                c.employee_id,
                c.currency,
                _plain(c.annual_base),
                _plain(c.bonus_target_pct),
                c.pay_grade,
                _plain(c.effective_from),
            ]
        )
    for b in db.execute(select(HrLeaveBalance).order_by(HrLeaveBalance.id)).scalars():
        rows.append(
            [
                "balance",
                b.employee_id,
                b.leave_type,
                b.year,
                _plain(b.entitled_days),
                _plain(b.used_days),
            ]
        )
    for s in db.execute(select(TaSkill).order_by(TaSkill.key)).scalars():
        rows.append(["skill", s.key, s.name, s.category])
    for k in db.execute(select(TaCourse).order_by(TaCourse.key)).scalars():
        rows.append(["course", k.key, k.title, k.skill_key, k.target_level, k.hours])
    for r in db.execute(select(XpRoleRequirement).order_by(XpRoleRequirement.key)).scalars():
        rows.append(["role", r.key, r.title, r.skills])
    for w in db.execute(select(XpWorkflowDefinition).order_by(XpWorkflowDefinition.key)).scalars():
        rows.append(["workflow", w.key, w.name, w.category])
    blob = json.dumps(rows, sort_keys=True, ensure_ascii=True, default=str)
    return hashlib.sha256(blob.encode()).hexdigest()


def _seed_frozen(factory: sessionmaker[Session], employees: int) -> None:
    """The base seed reads the system clock for leave entitlements. Freeze it, or the digest
    would change once an employee passes five years of service."""
    with patch("app.seed.SystemClock", FrozenClock), factory() as db, db.begin():
        seed(
            db,
            employees=employees,
            password="Digest-only-411",
            hasher=PasswordHasher(n=2**10),
            year=2026,
        )


def _seeded(employees: int) -> str:
    engine = build_engine("sqlite+pysqlite:///:memory:")
    metadata.create_all(engine)
    factory = build_session_factory(engine)
    try:
        _seed_frozen(factory, employees)
        with factory() as db:
            return digest(db)
    finally:
        engine.dispose()


@pytest.mark.parametrize("employees", sorted(PINNED))
def test_base_seed_values_have_not_moved(employees: int) -> None:
    assert _seeded(employees) == PINNED[employees]


def test_digest_notices_a_changed_value() -> None:
    """Mutation check: the digest is sensitive to a single changed salary."""
    engine = build_engine("sqlite+pysqlite:///:memory:")
    metadata.create_all(engine)
    factory = build_session_factory(engine)
    _seed_frozen(factory, 40)
    with factory() as db:
        before = digest(db)
    with factory() as db, db.begin():
        pay = (
            db.execute(select(HrCompensation).order_by(HrCompensation.employee_id))
            .scalars()
            .first()
        )
        assert pay is not None
        pay.annual_base += 1000
    with factory() as db:
        assert digest(db) != before
    engine.dispose()
