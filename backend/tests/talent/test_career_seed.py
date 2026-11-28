"""Module 2 career: the demo seed (PDF 2.2.5 data, MODULE2_PLAN.md section 2.6).

The seed gives larger organisations career paths, critical positions, plans, nominations
and internal mobility, from its own generator. Existing seed values must not move.
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from sqlalchemy import DateTime, Table, create_engine, func, select
from sqlalchemy.orm import Session

from app.models_registry import metadata
from app.modules.talent import seed_m2
from app.modules.talent.career import models as m
from app.modules.talent.career.seed import seed_career
from app.modules.talent.recruiting.models import TaApplication, TaRequisition
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.passwords import PasswordHasher
from app.seed import seed
from tests.conftest import Ctx

CAREER_TABLES = (
    m.TaCareerPath,
    m.TaCareerStep,
    m.TaCareerStepSkill,
    m.TaCareerTarget,
    m.TaCriticalPosition,
    m.TaSuccessionPlan,
    m.TaSuccessor,
    m.TaPotentialNomination,
    m.TaInternalApplication,
    m.TaInternalNotice,
)
# Recruiting rows the career seed adds to (new rows only).
SHARED_WITH_RECRUITING = {
    "ta_requisition",
    "ta_requisition_skill",
    "ta_application",
    "ta_application_event",
    "ta_hire_decision",
}
MY_TABLES = {t.__tablename__ for t in CAREER_TABLES}
SIZE = 120  # the career seed needs at least 100 people


@contextmanager
def seeded(size: int = SIZE, *, career: bool = True) -> Iterator[Session]:
    engine = create_engine("sqlite+pysqlite:///:memory:")
    metadata.create_all(engine)
    original = seed_m2.seed_career
    if not career:
        seed_m2.seed_career = lambda *a, **k: None  # type: ignore[assignment]
    try:
        with Session(engine) as db, db.begin():
            seed(db, employees=size, password="x", hasher=PasswordHasher(n=2**10), year=2026)
            yield db
    finally:
        seed_m2.seed_career = original  # type: ignore[assignment]
        engine.dispose()


def dump(db: Session, table: Table) -> dict[Any, tuple[Any, ...]]:
    """Rows by primary key. Clock-stamped columns are left out: the seed reads the real clock."""
    keys = [c.name for c in table.primary_key.columns]
    cols = [c for c in table.c if not isinstance(c.type, DateTime)]
    rows = db.execute(select(*cols).order_by(*table.primary_key.columns)).all()
    index = {c.name: i for i, c in enumerate(cols)}
    return {tuple(r[index[k]] for k in keys): tuple(r) for r in rows}


def count(db: Session, model: type) -> int:
    return int(db.execute(select(func.count()).select_from(model)).scalar_one())


def test_small_organisations_get_no_career_data(ctx: Ctx) -> None:
    with ctx.db() as db:
        assert {m.__tablename__: count(db, m) for m in CAREER_TABLES} == {t: 0 for t in MY_TABLES}


def test_the_seed_can_be_forced_for_a_small_organisation() -> None:
    with seeded(40) as db:
        assert count(db, m.TaCareerPath) == 0
        from app.container import Ports

        seed_career(db, random.Random(4135), Ports(), min_employees=0)
        assert count(db, m.TaCareerPath) == 4


def test_the_demo_has_paths_plans_nominations_and_internal_mobility() -> None:
    with seeded(240) as db:
        assert count(db, m.TaCareerPath) == 4 and count(db, m.TaCareerStep) == 12
        assert count(db, m.TaCareerStepSkill) >= 40
        assert 12 <= count(db, m.TaCareerTarget) <= 24
        assert count(db, m.TaCriticalPosition) >= 7
        plans = list(db.execute(select(m.TaSuccessionPlan)).scalars())
        assert len(plans) >= 5 and len(plans) < count(db, m.TaCriticalPosition)
        by_plan: dict[int, list[m.TaSuccessor]] = {}
        for s in db.execute(select(m.TaSuccessor).order_by(m.TaSuccessor.rank)).scalars():
            by_plan.setdefault(s.plan_id, []).append(s)
        assert any(s.readiness == "ready_now" for rows in by_plan.values() for s in rows)
        for plan in plans:
            rows = by_plan.get(plan.id, [])
            assert len(rows) <= 5 and [s.rank for s in rows] == list(range(1, len(rows) + 1))
            assert plan.incumbent_employee_id not in {s.employee_id for s in rows}
        assert any(p.incumbent_employee_id is None for p in plans)  # one vacant post
        states = {n.status for n in db.execute(select(m.TaPotentialNomination)).scalars()}
        assert {"confirmed", "nominated", "declined"} <= states
        for n in db.execute(select(m.TaPotentialNomination)).scalars():
            assert n.rule_snapshot["criteria"] and n.rule_version
            assert n.decided_by_user_id != n.nominated_by_user_id
        internal = list(
            db.execute(
                select(TaApplication).where(TaApplication.employee_id.is_not(None))
            ).scalars()
        )
        # The recruiting seed opens few requisitions to employees, so the 240 demo is modest.
        assert len(internal) >= 3 and len({a.stage for a in internal}) >= 2
        assert count(db, m.TaInternalApplication) == len(internal)
        # They sit on requisitions that recruiting's own seed opened to employees.
        visible = set(
            db.execute(
                select(TaRequisition.id).where(TaRequisition.visibility != "external")
            ).scalars()
        )
        assert {a.requisition_id for a in internal} <= visible
        assert any(a.stage == "hired" for a in internal)


def test_the_demo_accounts_keep_a_clean_first_run() -> None:
    """No target, nomination, application or successor slot for the demo people."""
    with seeded() as db:
        demo = {a.employee_id for a in AccountDirectory(db).all_workforce()}
        assert demo
        assert not db.execute(
            select(m.TaCareerTarget).where(m.TaCareerTarget.employee_id.in_(demo))
        ).first()
        assert not db.execute(
            select(m.TaPotentialNomination).where(m.TaPotentialNomination.employee_id.in_(demo))
        ).first()
        assert not db.execute(
            select(m.TaSuccessor).where(m.TaSuccessor.employee_id.in_(demo))
        ).first()
        assert not db.execute(
            select(TaApplication).where(TaApplication.employee_id.in_(demo))
        ).first()


def test_seeded_stage_history_is_already_handled_by_the_scan() -> None:
    """The scan must not send notices for demo history."""
    with seeded() as db:
        from app.modules.talent.recruiting.models import TaApplicationEvent

        history = db.execute(
            select(func.count())
            .select_from(TaApplicationEvent)
            .join(TaApplication, TaApplication.id == TaApplicationEvent.application_id)
            .where(
                TaApplication.employee_id.is_not(None), TaApplicationEvent.from_stage.is_not(None)
            )
        ).scalar_one()
        assert history == count(db, m.TaInternalNotice) > 0


def test_the_career_seed_is_deterministic() -> None:
    with seeded() as first:
        a = {t.__tablename__: dump(first, t.__table__) for t in CAREER_TABLES}  # type: ignore[attr-defined]
    with seeded() as second:
        b = {t.__tablename__: dump(second, t.__table__) for t in CAREER_TABLES}  # type: ignore[attr-defined]
    assert a == b and a["ta_successor"]


def test_the_career_seed_does_not_move_existing_values() -> None:
    """Rows that exist without the career seed are identical with it."""
    with seeded(career=False) as base:
        before = {
            t.name: dump(base, t)
            for t in metadata.sorted_tables
            if t.name.startswith(("hr_", "ta_")) and t.name not in MY_TABLES
        }
    with seeded() as full:
        for table in metadata.sorted_tables:
            if table.name not in before:
                continue
            after = dump(full, table)
            if table.name in SHARED_WITH_RECRUITING:
                moved = {k: v for k, v in before[table.name].items() if after.get(k) != v}
                assert not moved, f"{table.name}: existing rows changed"
                assert len(after) >= len(before[table.name])
            else:
                assert after == before[table.name], f"{table.name} changed"
        # No requisition is created: recruiting's own seed counts stay the same.
        assert len(dump(full, TaRequisition.__table__)) == len(before["ta_requisition"])  # type: ignore[attr-defined]


@pytest.mark.parametrize("size", [100, 240])
def test_the_seed_works_at_the_documented_sizes(size: int) -> None:
    with seeded(size) as db:
        assert count(db, m.TaCareerPath) == 4 and count(db, m.TaSuccessionPlan) >= 5
