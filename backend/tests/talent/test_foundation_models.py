"""WP-2.0 foundation: M2-0 tables and columns, the hire hook and the audit helpers."""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
from sqlalchemy import create_engine, inspect, select, text
from sqlalchemy.exc import IntegrityError

from app.modules.talent.career.models import (
    TaCareerPath,
    TaCareerStep,
    TaCareerStepSkill,
    TaCareerTarget,
)
from app.modules.talent.hooks import HireListener, LifecycleHireListener, NoopHireListener
from app.modules.talent.models import TaCourse, TaEmployeeSkill, TaSkill
from app.modules.talent.ports import CourseDTO, SkillsDirectory
from app.modules.talent.support import AuditedDenial, committing_denials, deny
from tests.conftest import Ctx

BACKEND = Path(__file__).resolve().parents[2]
PRE_M2_REVISION = "m1_core_columns"  # the revision M2-0 sits on (later revisions may follow it)


# --- migration -------------------------------------------------------------------------


def _alembic(url: str, *args: str) -> str:
    env = {**os.environ, "PEOPLEOS_DATABASE_URL": url, "DISABLE_SQLALCHEMY_CEXT_RUNTIME": "1"}
    r = subprocess.run(  # noqa: S603
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout + r.stderr


def test_m2_0_migration_keeps_existing_rows_valid_and_round_trips(tmp_path: Path) -> None:
    url = f"sqlite+pysqlite:///{tmp_path / 'm2.db'}"
    _alembic(url, "upgrade", PRE_M2_REVISION)
    engine = create_engine(url)
    with engine.begin() as c:
        c.execute(
            text("INSERT INTO ta_skill (key, name, category) VALUES ('py', 'Python', 'tech')")
        )
        c.execute(
            text(
                "INSERT INTO ta_course (key, title, skill_key, target_level, hours) "
                "VALUES ('c1', 'Python 2', 'py', 3, 8)"
            )
        )
        c.execute(
            text(
                "INSERT INTO ta_employee_skill (employee_id, skill_key, level) VALUES (1, 'py', 2)"
            )
        )

    _alembic(url, "upgrade", "head")
    with engine.connect() as c:
        skill = c.execute(text("SELECT keywords FROM ta_skill")).one()
        course = c.execute(text("SELECT active, provider, delivery, capacity FROM ta_course")).one()
        level = c.execute(text("SELECT level, source, assessed_at FROM ta_employee_skill")).one()
    assert skill.keywords is None
    assert (course.active, course.provider, course.delivery, course.capacity) == (
        1,
        None,
        None,
        None,
    )
    assert (level.level, level.source, level.assessed_at) == (2, "seed", None)

    tables = set(inspect(engine).get_table_names())
    assert {
        "ta_career_path",
        "ta_career_step",
        "ta_career_step_skill",
        "ta_career_target",
    } <= tables
    assert "no new upgrade operations" in _alembic(url, "check").lower()

    _alembic(url, "downgrade", PRE_M2_REVISION)
    assert "ta_career_path" not in set(inspect(engine).get_table_names())
    with engine.connect() as c:  # the old columns and rows survive the round trip
        assert c.execute(text("SELECT level FROM ta_employee_skill")).scalar_one() == 2
    _alembic(url, "upgrade", "head")
    engine.dispose()


# --- models ----------------------------------------------------------------------------


def test_new_columns_have_defaults_and_seed_rows_are_unchanged(ctx: Ctx) -> None:
    with ctx.db() as db:
        courses = db.execute(select(TaCourse)).scalars().all()
        levels = db.execute(select(TaEmployeeSkill)).scalars().all()
        skills = db.execute(select(TaSkill)).scalars().all()
    assert courses and levels and skills
    assert all(c.active is True for c in courses)
    assert all(c.provider is None and c.delivery is None and c.capacity is None for c in courses)
    assert all(row.source == "seed" and row.assessed_at is None for row in levels)
    assert all(s.keywords is None for s in skills)


def test_skills_directory_port_still_returns_the_frozen_shape(ctx: Ctx) -> None:
    with ctx.db() as db:
        port: SkillsDirectory = ctx.client.app.state.container.ports.skills(db)
        courses = port.courses()
        assert courses
        assert set(CourseDTO.__dataclass_fields__) == {
            "key",
            "title",
            "skill_key",
            "target_level",
            "hours",
        }
        assert all(isinstance(c, CourseDTO) for c in courses)
        employee_id = ctx.employee_id("employee")
        assert port.profile(employee_id)  # seeded demo employee still has levels


def _skill_key(ctx: Ctx) -> str:
    with ctx.db() as db:
        return db.execute(select(TaSkill.key).limit(1)).scalar_one()


def test_career_path_tables_store_an_ordered_path_with_skills_and_a_target(ctx: Ctx) -> None:
    skill = _skill_key(ctx)
    with ctx.db() as db, db.begin():
        db.add(TaCareerPath(key="eng", name="Engineering"))
        db.flush()
        step = TaCareerStep(path_key="eng", position=1, title="Engineer")
        db.add(step)
        db.flush()
        db.add(TaCareerStepSkill(step_id=step.id, skill_key=skill, required_level=3))
        db.add(TaCareerTarget(employee_id=1, step_id=step.id, set_at=ctx.clock.now()))
    with ctx.db() as db:
        path = db.get(TaCareerPath, "eng")
        assert path is not None and path.active is True and path.description == ""
        link = db.execute(select(TaCareerStepSkill)).scalar_one()
        assert link.weight == 1  # default
        assert db.get(TaCareerTarget, 1) is not None


def test_career_step_position_is_unique_within_a_path(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        db.add(TaCareerPath(key="eng", name="Engineering"))
        db.flush()
        db.add(TaCareerStep(path_key="eng", position=1, title="Engineer"))
    with pytest.raises(IntegrityError), ctx.db() as db, db.begin():
        db.add(TaCareerStep(path_key="eng", position=1, title="Duplicate"))


@pytest.mark.parametrize("level, weight", [(0, 1), (6, 1), (3, 0), (3, 6)])
def test_career_step_skill_levels_and_weights_are_bounded(
    ctx: Ctx, level: int, weight: int
) -> None:
    skill = _skill_key(ctx)
    with ctx.db() as db, db.begin():
        db.add(TaCareerPath(key="eng", name="Engineering"))
        db.flush()
        step = TaCareerStep(path_key="eng", position=1, title="Engineer")
        db.add(step)
        db.flush()
        step_id = step.id
    with pytest.raises(IntegrityError), ctx.db() as db, db.begin():
        db.add(
            TaCareerStepSkill(step_id=step_id, skill_key=skill, required_level=level, weight=weight)
        )


def test_career_step_needs_an_existing_path(ctx: Ctx) -> None:
    with pytest.raises(IntegrityError), ctx.db() as db, db.begin():
        db.add(TaCareerStep(path_key="missing", position=1, title="Orphan"))


# --- hook and support ------------------------------------------------------------------


def test_container_wires_the_lifecycle_hire_listener(ctx: Ctx) -> None:
    """WP-2b swapped the no-op for the lifecycle listener (hooks.py, plan section 7.2)."""
    with ctx.db() as db:
        listener: HireListener = ctx.client.app.state.container.ports.hire_listener(db)
    assert isinstance(listener, LifecycleHireListener)


def test_noop_hire_listener_still_does_nothing() -> None:
    assert NoopHireListener().on_hired(1, date(2026, 12, 1)) is None


class _FakeAudit:
    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []

    def record(self, *args: object, **kwargs: object) -> None:
        self.calls.append((*args, kwargs))


class _FakeDb:
    def __init__(self) -> None:
        self.commits = 0

    def commit(self) -> None:
        self.commits += 1


def test_deny_writes_access_denied_and_committing_denials_commits_before_reraising() -> None:
    audit = _FakeAudit()
    p = SimpleNamespace(user_id=7, email="x@corvane.example")
    db = _FakeDb()

    def attempt() -> None:
        raise deny(audit, SimpleNamespace(), p, "ta_course/c1", "not_in_scope")  # type: ignore[arg-type]

    with pytest.raises(AuditedDenial):
        committing_denials(db, attempt)  # type: ignore[arg-type]
    assert db.commits == 1
    assert len(audit.calls) == 1
    assert audit.calls[0][0] == "access.denied"
    assert audit.calls[0][-1]["details"] == {"reason": "not_in_scope"}  # type: ignore[index]


def test_committing_denials_does_not_commit_on_success() -> None:
    db = _FakeDb()
    assert committing_denials(db, lambda: 5) == 5  # type: ignore[arg-type]
    assert db.commits == 0
