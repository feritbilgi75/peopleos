"""QA-PERF-004: the faster role ranking must give exactly the answers of the old code.

``DecisionService.match`` now reads the skill names, the course list and the profiles once
per call instead of once per returned person, ``SqlSkillsDirectory.profiles`` reads three
columns instead of ORM objects, ``SqlCoreHRDirectory.search`` reads columns instead of ORM
objects, and the manager path reads its team with ``get_many`` instead of one ``get`` per
person. ``search`` and ``get_many`` are also compared directly with the old reads (name and
job-title search, LIKE special characters, departments, paging, terminated and unknown ids).
This file keeps the old implementations, copied verbatim, as
the reference and compares whole ``AnalysisView`` lists with ``==`` (order, score, per-skill
breakdown, courses and explanation text) on

1. the ``seed --history`` data: every active role, every department, several limits, HR
   (whole company) and two managers (team path, one of them with the largest team); and
2. hand-made edge cases: people with no skills, people missing some skills, equal scores
   with equal last names (order then falls back to the id), terminated people, an empty
   role profile, a role with 12 skills, an inactive course, and a limit above the number
   of people.
"""

from __future__ import annotations

import heapq
import os
import random
from collections import defaultdict
from collections.abc import Iterable, Iterator
from typing import Any

import pytest
from sqlalchemy import delete, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.clock import SystemClock
from app.core.config import Settings
from app.main import create_app
from app.models_registry import metadata
from app.modules.core_hr.adapters import SqlCoreHRDirectory
from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.ports import EmployeeDTO
from app.modules.experience.decision import scoring
from app.modules.experience.decision.models import XpRoleRequirement
from app.modules.experience.decision.service import AnalysisView, DecisionService
from app.modules.talent.adapters import SqlSkillsDirectory
from app.modules.talent.models import TaCourse, TaEmployeeSkill
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Permission, Principal, Role
from app.seed import DEMO_ACCOUNTS, seed_database
from tests.conftest import Ctx

API = "/api/v1/decision"
ROLE = "senior_software_engineer"
EMAIL = {d.role: d.email for d in DEMO_ACCOUNTS}

# --- The old implementations (reference), copied verbatim -----------------------------------


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class RefCoreHRDirectory(SqlCoreHRDirectory):
    """Old ``SqlCoreHRDirectory.search`` (ORM objects) and the old team read (``get`` per id)."""

    def search(
        self, *, query: str | None, department_id: int | None, limit: int, offset: int
    ) -> tuple[list[EmployeeDTO], int]:
        q = self._base().where(HrEmployee.status != "terminated")
        if query:
            like = f"%{_escape_like(query.strip().lower())}%"
            full_name = func.lower(HrEmployee.first_name + " " + HrEmployee.last_name)
            q = q.where(
                or_(
                    full_name.like(like, escape="\\"),
                    func.lower(HrEmployee.job_title).like(like, escape="\\"),
                )
            )
        if department_id is not None:
            q = q.where(HrEmployee.department_id == department_id)
        total = self._db.execute(select(func.count()).select_from(q.subquery())).scalar_one()
        rows = self._db.execute(
            q.order_by(HrEmployee.last_name, HrEmployee.first_name, HrEmployee.id)
            .limit(limit)
            .offset(offset)
        ).all()
        return [self._to_dto(e, d) for e, d in rows], int(total)

    def get_many(self, employee_ids: Iterable[int]) -> list[EmployeeDTO]:
        return [e for i in employee_ids if (e := self.get(i)) is not None]


def ref_profiles(db: Session, employee_ids: Iterable[int]) -> dict[int, dict[str, int]]:
    """Old ``SqlSkillsDirectory.profiles``: ORM objects."""
    ids = list(set(employee_ids))
    out: dict[int, dict[str, int]] = defaultdict(dict)
    for i in range(0, len(ids), 500):
        rows = db.execute(
            select(TaEmployeeSkill).where(TaEmployeeSkill.employee_id.in_(ids[i : i + 500]))
        ).scalars()
        for r in rows:
            out[r.employee_id][r.skill_key] = r.level
    return dict(out)


def ref_analyse(svc: DecisionService, db: Session, emp: EmployeeDTO, role: Any) -> AnalysisView:
    """Old ``DecisionService._analyse``: three reads per person."""
    names = svc.skill_names()
    reqs = [scoring.RequiredSkill(s["skill_key"], s["level"], s["weight"]) for s in role.skills]
    result = scoring.score(ref_profiles(db, [emp.id]).get(emp.id, {}), reqs)
    courses = scoring.suggest_courses(result, svc._skills.courses())
    return AnalysisView(
        employee_id=emp.id,
        employee_name=f"{emp.first_name} {emp.last_name}",
        job_title=emp.job_title,
        role_key=role.key,
        role_title=role.title,
        score=result.score,
        breakdown=[
            {
                "skill_key": c.skill_key,
                "skill_name": names.get(c.skill_key, c.skill_key),
                "required": c.required,
                "actual": c.actual,
                "weight": c.weight,
                "max_points": c.max_points,
                "points": c.points,
                "gap": c.gap,
            }
            for c in result.contributions
        ],
        courses=[
            {
                "course_key": s.course.key,
                "title": s.course.title,
                "hours": s.course.hours,
                "target_level": s.course.target_level,
                "skill_key": s.addresses.skill_key,
                "skill_name": names.get(s.addresses.skill_key, s.addresses.skill_key),
                "gap": s.addresses.gap,
            }
            for s in courses
        ],
        explanation=scoring.explain(result, names),
    )


def ref_match(
    svc: DecisionService,
    db: Session,
    p: Principal,
    role_key: str,
    *,
    department_id: int | None,
    limit: int,
) -> list[AnalysisView]:
    """Old ``DecisionService.match`` over the old directory reads."""
    old_dir = RefCoreHRDirectory(db)
    role = svc._role(role_key)
    if p.has(Permission.EMPLOYEE_READ_ALL):
        emps, _ = old_dir.search(query=None, department_id=department_id, limit=10_000, offset=0)
    else:
        team = svc._team(p)
        emps = [e for i in sorted(team) if (e := old_dir.get(i)) is not None]
        if department_id is not None:
            emps = [e for e in emps if e.department_id == department_id]
    reqs = [scoring.RequiredSkill(s["skill_key"], s["level"], s["weight"]) for s in role.skills]
    profiles = ref_profiles(db, (e.id for e in emps))
    scorer = scoring.make_scorer(reqs)
    scores = {e.id: scorer(profiles.get(e.id, {})) for e in emps}
    ranked = heapq.nsmallest(limit, emps, key=lambda e: (-scores[e.id], e.last_name, e.id))
    return [ref_analyse(svc, db, e, role) for e in ranked]


# --- Helpers ---------------------------------------------------------------------------------


def service(db: Session) -> DecisionService:
    return DecisionService(
        db,
        SqlCoreHRDirectory(db),
        SqlSkillsDirectory(db),
        AccountDirectory(db),
        AuditService(db, SystemClock()),
        SystemClock(),
        RequestMeta(),
    )


def hr() -> Principal:
    return Principal(1, "hr@example.test", "HR", Role.HR_ADMIN, None, 1)


def manager(employee_id: int) -> Principal:
    return Principal(2, "m@example.test", "M", Role.MANAGER, employee_id, 1)


def demo_manager(db: Session) -> int:
    return db.execute(
        select(HrEmployee.id).where(HrEmployee.work_email == EMAIL[Role.MANAGER])
    ).scalar_one()


def biggest_manager(db: Session) -> int:
    """The person with the most direct reports (the top of the tree in the seed)."""
    return db.execute(
        select(HrEmployee.manager_id)
        .where(HrEmployee.manager_id.is_not(None))
        .group_by(HrEmployee.manager_id)
        .order_by(func.count().desc(), HrEmployee.manager_id)
        .limit(1)
    ).scalar_one()


def assert_same(
    db: Session, p: Principal, role_key: str, department_id: int | None, limit: int
) -> list[AnalysisView]:
    svc = service(db)
    new = svc.match(p, role_key, department_id=department_id, limit=limit)
    old = ref_match(svc, db, p, role_key, department_id=department_id, limit=limit)
    assert new == old, (role_key, department_id, limit, p.role)
    return new


def assert_profiles_same(db: Session) -> None:
    ids = [*db.execute(select(HrEmployee.id)).scalars(), 10**9]  # one unknown id
    new = SqlSkillsDirectory(db).profiles(ids)
    old = ref_profiles(db, ids)
    # Same keys and levels, in the same order (one consumer iterates ``.items()``).
    assert [(k, list(v.items())) for k, v in new.items()] == [
        (k, list(v.items())) for k, v in old.items()
    ]


def assert_directory_same(db: Session) -> None:
    """New column-based ``search`` and ``get_many`` against the old ORM reads."""
    new, old = SqlCoreHRDirectory(db), RefCoreHRDirectory(db)
    emps = list(db.execute(select(HrEmployee).order_by(HrEmployee.id)).scalars())
    depts = sorted({e.department_id for e in emps})
    sample = emps[len(emps) // 2]
    queries = [
        None,
        "",
        "  ",
        sample.first_name.upper(),
        f" {sample.last_name.lower()} ",
        f"{sample.first_name} {sample.last_name}",
        sample.job_title[:5],
        "e",
        "%",
        "_",
        "\\",
        "no such person",
    ]
    for query in queries:
        for dept in [None, *depts[:3], 10**9]:
            for limit, offset in ((10_000, 0), (5, 0), (5, 3), (7, 10_000)):
                kw = {"query": query, "department_id": dept, "limit": limit, "offset": offset}
                assert new.search(**kw) == old.search(**kw), kw  # type: ignore[arg-type]
    ids = [e.id for e in emps]
    terminated = [e.id for e in emps if e.status == "terminated"]
    for asked in (
        [],
        ids,
        list(reversed(ids)),
        [*terminated, 10**9, *ids[:3], ids[0], -1],
    ):
        assert new.get_many(asked) == old.get_many(dict.fromkeys(asked)), asked


# --- 0. Scorer and HTTP ranking (kept from the first batching change) ------------------------


def test_scorer_equals_score_for_random_inputs() -> None:
    rng = random.Random(7)
    keys = [f"s{i}" for i in range(14)]
    for _ in range(400):
        reqs = [
            scoring.RequiredSkill(k, rng.randint(1, 5), rng.randint(1, 5))
            for k in rng.sample(keys, rng.randint(1, 12))
        ]
        levels = {k: rng.randint(1, 5) for k in keys if rng.random() < 0.6}
        assert scoring.make_scorer(reqs)(levels) == scoring.score(levels, reqs).score
    assert scoring.make_scorer([])({}) == scoring.score({}, []).score == 0.0


def test_match_ranking_equals_reference_ranking(ctx: Ctx) -> None:
    hr_client = ctx.as_role("hr_specialist")
    with ctx.db() as db:
        directory, skills = SqlCoreHRDirectory(db), SqlSkillsDirectory(db)
        emps, _ = directory.search(query=None, department_id=None, limit=10_000, offset=0)
        profiles = skills.profiles(e.id for e in emps)
        role = next(r for r in hr_client.get(f"{API}/roles").json() if r["key"] == ROLE)
    reqs = [scoring.RequiredSkill(s["skill_key"], s["level"], s["weight"]) for s in role["skills"]]
    reference = sorted(
        emps, key=lambda e: (-scoring.score(profiles.get(e.id, {}), reqs).score, e.last_name, e.id)
    )
    for limit in (1, 5, 10, 50):
        got = hr_client.get(f"{API}/roles/{ROLE}/matches", params={"limit": limit}).json()
        assert [m["employee_id"] for m in got] == [e.id for e in reference[:limit]]
        assert [m["score"] for m in got] == [
            scoring.score(profiles.get(e.id, {}), reqs).score for e in reference[:limit]
        ]


# --- 1. The seed --history data -------------------------------------------------------------


@pytest.fixture
def history_db() -> Iterator[Any]:
    url = os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    app = create_app(
        Settings(environment="test", database_url=url, scrypt_n=2**10, log_level="WARNING")
    )
    engine = app.state.container.engine
    metadata.drop_all(engine)
    metadata.create_all(engine)
    seed_database(app.state.container.session_factory, employees=120, history=True)
    yield app.state.container.session_factory
    metadata.drop_all(engine)
    engine.dispose()


def test_history_seed_gives_the_same_matches(history_db: Any) -> None:
    with history_db() as db:
        assert_profiles_same(db)
        assert_directory_same(db)
        assert db.execute(
            select(func.count()).where(HrEmployee.status == "terminated")
        ).scalar_one()  # leavers are in the data, so the status filter is exercised
        roles = [r.key for r in service(db).roles()]
        depts = sorted(set(db.execute(select(HrEmployee.department_id)).scalars()))
        assert len(roles) >= 3 and len(depts) >= 3
        principals = [hr(), manager(demo_manager(db)), manager(biggest_manager(db))]
        compared = 0
        for role_key in roles:
            for p in principals:
                for limit in (1, 10, 50):
                    compared += len(assert_same(db, p, role_key, None, limit))
            for dept in depts:
                compared += len(assert_same(db, hr(), role_key, dept, 50))
        assert compared > 500
        # Single analyses take the same path as before.
        svc = service(db)
        role = svc._role(roles[0])
        for emp_id in list(db.execute(select(HrEmployee.id).limit(20)).scalars()):
            emp = svc._dir.get(emp_id)
            assert emp is not None
            assert svc.analyse(hr(), emp_id, roles[0]) == ref_analyse(svc, db, emp, role)


# --- 2. Edge cases ---------------------------------------------------------------------------


def test_edge_cases_give_the_same_matches(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        svc = service(db)
        skill_keys = sorted(svc.skill_names())
        ids = list(db.execute(select(HrEmployee.id).order_by(HrEmployee.id)).scalars())
        # No skills at all.
        db.execute(delete(TaEmployeeSkill).where(TaEmployeeSkill.employee_id.in_(ids[:4])))
        # Only some of the skills.
        db.execute(
            delete(TaEmployeeSkill).where(
                TaEmployeeSkill.employee_id.in_(ids[4:10]),
                TaEmployeeSkill.skill_key.in_(skill_keys[::2]),
            )
        )
        # Equal profiles and equal last names: the order falls back to the id.
        twins = ids[10:16]
        db.execute(delete(TaEmployeeSkill).where(TaEmployeeSkill.employee_id.in_(twins)))
        for e in twins:
            for k in skill_keys[:6]:
                db.add(TaEmployeeSkill(employee_id=e, skill_key=k, level=5))
        db.execute(update(HrEmployee).where(HrEmployee.id.in_(twins)).values(last_name="Same"))
        # A terminated person with a perfect profile stays out.
        db.execute(update(HrEmployee).where(HrEmployee.id == twins[0]).values(status="terminated"))
        # An inactive course is never suggested.
        first_course = db.execute(select(TaCourse).order_by(TaCourse.key).limit(1)).scalar_one()
        first_course.active = False
        # An empty role profile and a role with 12 skills.
        now = ctx.clock.now()
        db.add(
            XpRoleRequirement(
                key="empty",
                title="Empty",
                description="",
                skills=[],
                is_active=True,
                updated_at=now,
            )
        )
        svc.save_role(
            None,
            key="wide",
            title="Wide",
            description="Twelve skills",
            skills=[
                {"skill_key": k, "level": 1 + i % 5, "weight": 1 + (i * 3) % 5}
                for i, k in enumerate(skill_keys[:12])
            ],
        )
        db.flush()
        assert_profiles_same(db)
        assert_directory_same(db)
        roles = [r.key for r in svc.roles()]
        assert {"empty", "wide"} <= set(roles)
        depts = sorted(set(db.execute(select(HrEmployee.department_id)).scalars()))
        principals = [hr(), manager(demo_manager(db)), manager(biggest_manager(db))]
        for role_key in roles:
            for p in principals:
                for limit in (1, 3, 50):
                    assert_same(db, p, role_key, None, limit)
            for dept in depts[:3]:
                assert_same(db, hr(), role_key, dept, 50)
            assert_same(db, hr(), role_key, 10**9, 10)  # unknown department: nobody
        # The cases really happened.
        empty = assert_same(db, hr(), "empty", None, 50)
        assert {a.score for a in empty} == {0.0}
        wide = assert_same(db, hr(), "wide", None, 50)
        assert twins[0] not in [a.employee_id for a in wide]
        same = [a.employee_id for a in wide if a.employee_name.endswith(" Same")]
        assert same == sorted(same) and len(same) == len(twins) - 1
        assert any(a.score == 0.0 and a.courses for a in wide)
        assert all(c["course_key"] != first_course.key for a in wide for c in a.courses)
        db.rollback()
