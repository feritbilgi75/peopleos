"""QA-PERF-008: the faster Module 3 read paths must give exactly the same answers as the old ones.

The attrition score list and summary, the skill supply and gaps, and the scenario simulation
were made cheaper (December 2026): plain column reads instead of ORM objects in the shared
adapters (``spells``, the directory ``search``, skill ``profiles``), the score list reads
the stored contributions of the shown page only, and skill supply is counted in one pass.
This file keeps the old implementations, copied verbatim, as the reference and checks that
the new code returns equal values on

1. the ``seed --history`` data (240 people, a trained and active attrition model), plus a few
   edge rows written into it: a person without compensation (empty pay grade), a leaver
   without a termination row (manager from the employee row), a person with no skills;
2. adapter outputs for several windows, queries, pages and id sets;
3. the HTTP answers and the audit events of several roles and scopes, denials and 404s
   included (k = 5 suppression, authorization and audit must stay the same); and
4. ``supply_by_skill`` against per-skill ``skill_supply`` on random profiles with
   out-of-range levels, duplicates and missing people.

Equality is ``==`` on DTO lists and JSON bodies (order included).
"""

from __future__ import annotations

import math
import os
import random
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.models_registry import metadata
from app.modules.analytics.attrition.repository import AttritionRepository
from app.modules.analytics.attrition.service import (
    RISK_VIEWED,
    SCORES_LISTED,
    AttritionService,
    ScorePage,
    ScoreRow,
    SummaryCell,
    SummaryView,
    factors_from,
)
from app.modules.analytics.domain import add_months, suppress_cells, visible
from app.modules.analytics.models import PaRiskScore
from app.modules.analytics.skills.service import (
    SkillsService,
    SupplyCell,
    SupplyGroup,
    SupplyView,
)
from app.modules.analytics.skills.supply import SUPPLY_LEVEL, skill_supply, supply_by_skill
from app.modules.analytics.support import record
from app.modules.core_hr.adapters import SqlCoreHRDirectory, _escape_like
from app.modules.core_hr.hris import domain as rules
from app.modules.core_hr.hris.adapters import SqlEmploymentHistory
from app.modules.core_hr.hris.models import HrJobHistory
from app.modules.core_hr.models import HrCompensation, HrEmployee
from app.modules.core_hr.ports import EmployeeDTO, EmploymentSpellDTO
from app.modules.talent.adapters import SqlSkillsDirectory
from app.modules.talent.models import TaEmployeeSkill
from app.platform.audit.models import AuditEventRow
from app.platform.identity.permissions import Permission, Principal, Role
from app.seed import DEFAULT_DEMO_PASSWORD, DEMO_ACCOUNTS, seed_database

# --- The old implementations (reference), copied verbatim -----------------------------------


def ref_spells(self: Any, *, start: date, end: date) -> list[EmploymentSpellDTO]:
    rows = self._db.execute(
        select(HrEmployee, HrCompensation.pay_grade)
        .select_from(HrEmployee)
        .outerjoin(HrCompensation, HrCompensation.employee_id == HrEmployee.id)
        .where(
            HrEmployee.hire_date <= end,
            or_(HrEmployee.termination_date.is_(None), HrEmployee.termination_date >= start),
        )
        .order_by(HrEmployee.id)
    ).all()
    # A leaver has no manager on the employee row. The termination row keeps the line.
    exits = {
        employee_id: (manager_id, termination_type)
        for employee_id, manager_id, termination_type in self._db.execute(
            select(
                HrJobHistory.employee_id,
                HrJobHistory.manager_id,
                HrJobHistory.termination_type,
            ).where(HrJobHistory.change_type == "termination")
        )
    }
    spells = []
    for e, pay_grade in rows:
        manager_id, kind = (e.manager_id, None)
        if e.termination_date is not None:
            manager_id, kind = exits.get(e.id, (e.manager_id, None))
        spells.append(
            EmploymentSpellDTO(
                employee_id=e.id,
                department_id=e.department_id,
                manager_id=manager_id,
                hire_date=e.hire_date,
                termination_date=e.termination_date,
                termination_type=kind,
                fte=rules.fte_of(e.employment_type),
                pay_grade=pay_grade or "",
            )
        )
    return spells


def ref_search(
    self: Any, *, query: str | None, department_id: int | None, limit: int, offset: int
) -> tuple[list[EmployeeDTO], int]:
    # Terminated employees drop out of search; get() still returns them (plan section 2.1).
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


def ref_profiles(self: Any, employee_ids: Any) -> dict[int, dict[str, int]]:
    from collections import defaultdict

    ids = list(set(employee_ids))
    out: dict[int, dict[str, int]] = defaultdict(dict)
    # Chunk to stay well below driver parameter limits for large organisations.
    for i in range(0, len(ids), 500):
        rows = self._db.execute(
            select(TaEmployeeSkill).where(TaEmployeeSkill.employee_id.in_(ids[i : i + 500]))
        ).scalars()
        for r in rows:
            out[r.employee_id][r.skill_key] = r.level
    return dict(out)


def ref_supply_by_skill(skill_keys: Any, members: Any, profiles: Any) -> dict[str, Any]:
    ids = list(dict.fromkeys(members))
    return {key: skill_supply(key, ids, profiles) for key in skill_keys}


def ref_attrition_summary(self: Any, p: Principal) -> SummaryView:
    """Mean risk and high-risk share per department, k-suppressed."""
    self._need(p, Permission.ANALYTICS_READ_ALL, "attrition:summary")
    run = self._active()
    dept_of = self._departments_today()
    names = {d.id: d.name for d in self._src.directory.departments()}
    groups: dict[int, list[PaRiskScore]] = {d: [] for d in names}
    scores = [s for s in self._repo.scores(run.id) if s.employee_id in dept_of]
    for s in scores:
        groups.setdefault(dept_of[s.employee_id], []).append(s)
    hidden, total_ok = suppress_cells(
        {d: len(v) for d, v in groups.items()}, self._k, total_shown=True
    )

    def cell(dept: int | None, label: str, items: list[PaRiskScore], shown: bool) -> SummaryCell:
        if not shown or not items:
            return SummaryCell(dept, label, None, None, None, True)
        mean = math.fsum(s.probability for s in items) / len(items)
        high = sum(1 for s in items if s.band == "high") / len(items)
        return SummaryCell(dept, label, len(items), round(mean, 4), round(high, 4), False)

    total = cell(None, "Company", scores, total_ok and len(scores) >= self._k)
    cells = [
        cell(
            d,
            names.get(d, f"Department {d}"),
            groups[d],
            d not in hidden and len(groups[d]) >= self._k,
        )
        for d in sorted(groups)
    ]
    record(
        self._audit,
        self._meta,
        p,
        RISK_VIEWED,
        "attrition:summary",
        {"by": "department", "model_run_id": run.id},
    )
    return SummaryView(run.id, self._k, total, cells)


def ref_list_scores(
    self: Any,
    p: Principal,
    *,
    department_id: int | None,
    band: str | None,
    limit: int,
    offset: int,
) -> ScorePage:
    self._need(p, Permission.ATTRITION_READ, "attrition:scores")
    run = self._active()
    dept_of = self._departments_today()
    rows = [
        s
        for s in self._repo.scores(run.id)
        if (department_id is None or dept_of.get(s.employee_id) == department_id)
        and (band is None or s.band == band)
    ]
    page = rows[offset : offset + limit]
    items = []
    for s in page:
        factors = factors_from(s.contributions, 1)
        items.append(
            ScoreRow(
                s.employee_id,
                self._name(s.employee_id),
                dept_of.get(s.employee_id),
                round(s.probability, 4),
                s.band,
                factors[0] if factors else None,
            )
        )
    record(
        self._audit,
        self._meta,
        p,
        SCORES_LISTED,
        "attrition:scores",
        {
            "department_id": department_id,
            "band": band,
            "count": len(items),
            "model_run_id": run.id,
        },
    )
    return ScorePage(run.id, len(rows), items)


def ref_supply(self: Any, p: Principal, department_id: int | None) -> SupplyView:
    scope = self._scope(p, department_id, "analytics:skills:supply")
    groups, total = self._groups(scope, self._department_names())
    catalogue = self._src.skills.skills()
    shown = [g for g in ([total] if total else []) + groups if not g.suppressed]
    profiles = self._src.skills.profiles({m for g in shown for m in g.members})
    out = []
    for g in ([total] if total else []) + groups:
        if g.suppressed:
            cells = [SupplyCell(s.key, None, None, None) for s in catalogue]
            out.append(SupplyGroup(g.department_id, g.label, None, True, cells))
            continue
        cells = []
        for s in catalogue:
            sup = skill_supply(s.key, g.members, profiles)
            mean = sup.mean_level if visible(sup.assessed, self._k) else None
            cells.append(SupplyCell(s.key, sup.holders(), sup.share(), mean))
        out.append(SupplyGroup(g.department_id, g.label, len(g.members), False, cells))
    return SupplyView(scope, self._k, SUPPLY_LEVEL, [(s.key, s.name) for s in catalogue], out)


def use_reference(m: pytest.MonkeyPatch) -> None:
    m.setattr(SqlEmploymentHistory, "spells", ref_spells)
    m.setattr(SqlCoreHRDirectory, "search", ref_search)
    m.setattr(SqlSkillsDirectory, "profiles", ref_profiles)
    m.setattr(AttritionService, "summary", ref_attrition_summary)
    m.setattr(AttritionService, "list_scores", ref_list_scores)
    m.setattr(SkillsService, "supply", ref_supply)


# --- Fixture: the seed --history company with a few edge rows ------------------------------


@pytest.fixture
def history_app() -> Iterator[Any]:
    url = os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    app = create_app(
        Settings(environment="test", database_url=url, scrypt_n=2**10, log_level="WARNING")
    )
    engine = app.state.container.engine
    metadata.drop_all(engine)
    metadata.create_all(engine)
    seed_database(app.state.container.session_factory, employees=240, history=True)
    with app.state.container.session_factory() as db, db.begin():
        _edge_rows(db)
    yield app
    metadata.drop_all(engine)
    engine.dispose()


def _edge_rows(db: Session) -> None:
    active = list(
        db.execute(
            select(HrEmployee.id)
            .where(HrEmployee.status != "terminated")
            .order_by(HrEmployee.id.desc())
            .limit(3)
        ).scalars()
    )
    # A person without compensation: the spell gets an empty pay grade.
    db.execute(delete(HrCompensation).where(HrCompensation.employee_id == active[0]))
    # A person with no assessed skills: counts in headcount, not in any level.
    db.execute(delete(TaEmployeeSkill).where(TaEmployeeSkill.employee_id == active[1]))
    # A leaver without a termination row: manager and type come from the employee row.
    leaver = db.execute(
        select(HrEmployee.id)
        .where(HrEmployee.termination_date.is_not(None))
        .order_by(HrEmployee.id)
        .limit(1)
    ).scalar_one()
    db.execute(
        delete(HrJobHistory).where(
            HrJobHistory.employee_id == leaver, HrJobHistory.change_type == "termination"
        )
    )


def _clients(app: Any) -> dict[str, TestClient]:
    email = {d.role: d.email for d in DEMO_ACCOUNTS}
    out: dict[str, TestClient] = {}
    for name, role in (
        ("admin", Role.HR_ADMIN),
        ("manager", Role.MANAGER),
        ("specialist", Role.HR_SPECIALIST),
    ):
        c = TestClient(app)
        r = c.post(
            "/api/v1/auth/login", json={"email": email[role], "password": DEFAULT_DEMO_PASSWORD}
        )
        assert r.status_code == 200, r.text
        out[name] = c
    return out


# --- 2. Adapters ----------------------------------------------------------------------------


def _same_adapter_answers(db: Session, today: date) -> dict[str, int]:
    history = SqlEmploymentHistory(db)
    directory = SqlCoreHRDirectory(db)
    skills = SqlSkillsDirectory(db)
    sizes = {"spells": 0, "search": 0, "profiles": 0}
    for start, end in (
        (today, today),
        (add_months(today, -12), today),
        (add_months(today, -36), today),
        (add_months(today, -40), add_months(today, -20)),
        (date(1990, 1, 1), date(1990, 12, 31)),
    ):
        new = history.spells(start=start, end=end)
        assert new == ref_spells(history, start=start, end=end), (start, end)
        sizes["spells"] += len(new)
    depts = sorted({d.id for d in directory.departments()})
    for query, dept, limit, offset in (
        (None, None, 5000, 0),
        (None, None, 7, 3),
        (None, depts[0], 50, 0),
        (None, depts[-1], 3, 2),
        ("a", None, 25, 0),
        ("  ENGINEER ", None, 100, 0),
        ("50%_x\\", None, 10, 0),
        ("zzzz-nobody", None, 10, 0),
        (None, None, 10, 100_000),
    ):
        got = directory.search(query=query, department_id=dept, limit=limit, offset=offset)
        ref = ref_search(directory, query=query, department_id=dept, limit=limit, offset=offset)
        assert got == ref, (query, dept, limit, offset)
        sizes["search"] += len(got[0])
    every = [
        e.id for e in directory.search(query=None, department_id=None, limit=5000, offset=0)[0]
    ]
    for ids in (every, every[:3], [], [10**9], [*every[::7], 10**9], every + every):
        new_p = skills.profiles(ids)
        assert new_p == ref_profiles(skills, ids)
        sizes["profiles"] += sum(len(v) for v in new_p.values())
    return sizes


# --- 3. HTTP answers and audit events -------------------------------------------------------


def _calls(dept: int, other_dept: int, score_id: int, sim_dept: int) -> dict[str, Any]:
    sim = {
        "levers": {
            "compensation": [{"percent": 3, "scope": "all", "month": 7}],
            "hiring": [
                {"department_id": sim_dept, "month": 6, "count": 2, "annual_cost_per_hire": 60000}
            ],
        }
    }
    sim_restructure = {
        "levers": {
            "restructuring": [
                {
                    "from_department_id": sim_dept,
                    "to_department_id": other_dept,
                    "positions_removed": 1,
                    "month": 3,
                    "severance_months": 2,
                }
            ],
            "compensation": [
                {"percent": 2, "scope": "department", "scope_value": str(dept), "month": 1}
            ],
        }
    }
    a = "/api/v1/analytics/attrition"
    s = "/api/v1/analytics/skills"
    return {
        "scores": ("admin", "GET", f"{a}/scores", {}),
        "scores_high": ("admin", "GET", f"{a}/scores", {"band": "high"}),
        "scores_medium_page": (
            "admin",
            "GET",
            f"{a}/scores",
            {"band": "medium", "limit": 10, "offset": 5},
        ),
        "scores_low_200": ("admin", "GET", f"{a}/scores", {"band": "low", "limit": 200}),
        "scores_dept": ("admin", "GET", f"{a}/scores", {"department_id": dept}),
        "scores_other_dept": ("admin", "GET", f"{a}/scores", {"department_id": other_dept}),
        "scores_unknown_dept": ("admin", "GET", f"{a}/scores", {"department_id": 99999}),
        "scores_past_end": ("admin", "GET", f"{a}/scores", {"offset": 100_000}),
        "scores_specialist_denied": ("specialist", "GET", f"{a}/scores", {}),
        "scores_manager_denied": ("manager", "GET", f"{a}/scores", {}),
        "score_detail": ("admin", "GET", f"{a}/scores/{score_id}", {}),
        "summary_admin": ("admin", "GET", f"{a}/summary", {}),
        "summary_specialist": ("specialist", "GET", f"{a}/summary", {}),
        "summary_manager_denied": ("manager", "GET", f"{a}/summary", {}),
        "supply_admin": ("admin", "GET", f"{s}/supply", {}),
        "supply_admin_dept": ("admin", "GET", f"{s}/supply", {"department_id": dept}),
        "supply_admin_unknown": ("admin", "GET", f"{s}/supply", {"department_id": 99999}),
        "supply_specialist": ("specialist", "GET", f"{s}/supply", {}),
        "supply_manager": ("manager", "GET", f"{s}/supply", {}),
        "supply_manager_dept_denied": ("manager", "GET", f"{s}/supply", {"department_id": dept}),
        "gaps_admin": ("admin", "GET", f"{s}/gaps", {}),
        "gaps_admin_dept": ("admin", "GET", f"{s}/gaps", {"department_id": other_dept}),
        "gaps_manager": ("manager", "GET", f"{s}/gaps", {}),
        "simulate": ("specialist", "POST", "/api/v1/analytics/scenarios/simulate", sim),
        "simulate_restructure": (
            "admin",
            "POST",
            "/api/v1/analytics/scenarios/simulate",
            sim_restructure,
        ),
        "simulate_invalid": (
            "admin",
            "POST",
            "/api/v1/analytics/scenarios/simulate",
            {
                "levers": {
                    "hiring": [
                        {"department_id": 99999, "month": 1, "count": 1, "annual_cost_per_hire": 1}
                    ]
                }
            },
        ),
        "directory": ("admin", "GET", "/api/v1/directory/employees", {"limit": 100}),
        "directory_query": ("admin", "GET", "/api/v1/directory/employees", {"q": "an"}),
        "directory_dept": (
            "admin",
            "GET",
            "/api/v1/directory/employees",
            {"department_id": dept, "offset": 2},
        ),
    }


def _answers(app: Any, clients: dict[str, TestClient], calls: dict[str, Any]) -> dict[str, Any]:
    factory = app.state.container.session_factory
    out: dict[str, Any] = {}
    for name, (who, method, path, params) in calls.items():
        with factory() as db:
            last = db.execute(select(func.max(AuditEventRow.id))).scalar_one() or 0
        c = clients[who]
        if method == "GET":
            r = c.get(path, params=params)
        else:
            r = c.post(path, json=params, headers={"X-PeopleOS-CSRF": c.cookies["peopleos_csrf"]})
        body = r.json()
        if isinstance(body, dict) and isinstance(body.get("error"), dict):
            body["error"].pop("request_id", None)  # differs per request by design
        with factory() as db:
            events = [
                (e.event_type, e.outcome, e.actor_user_id, e.target, e.details)
                for e in db.execute(
                    select(AuditEventRow).where(AuditEventRow.id > last).order_by(AuditEventRow.id)
                ).scalars()
            ]
        out[name] = (r.status_code, body, events)
    return out


def test_history_seed_gives_the_same_answers(
    history_app: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    container = history_app.state.container
    today = container.clock.now().date()
    with container.session_factory() as db:
        sizes = _same_adapter_answers(db, today)
        run = AttritionRepository(db).active_run()
        assert run is not None, "the seed trains and activates a model"
        rows = AttritionRepository(db).scores(run.id)
        assert rows == sorted(rows, key=lambda s: (-s.probability, s.employee_id))
        assert [(s.employee_id, s.probability, s.band) for s in rows] == AttritionRepository(
            db
        ).score_rows(run.id)
        spells = SqlEmploymentHistory(db).spells(start=today, end=today)
        by_dept: dict[int, int] = {}
        for sp in spells:
            by_dept[sp.department_id] = by_dept.get(sp.department_id, 0) + 1
    assert sizes["spells"] > 500 and sizes["search"] > 300 and sizes["profiles"] > 500
    depts = sorted(by_dept, key=lambda d: -by_dept[d])
    calls = _calls(depts[0], depts[-1], rows[0].employee_id, depts[0])
    clients = _clients(history_app)
    new = _answers(history_app, clients, calls)
    with monkeypatch.context() as m:
        use_reference(m)
        old = _answers(history_app, clients, calls)
    assert new.keys() == old.keys()
    for name in new:
        assert new[name] == old[name], name

    # Guards: the comparison looked at real data, at hidden cells and at denials.
    status = {name: v[0] for name, v in new.items()}
    assert status["scores"] == 200 and status["summary_admin"] == 200
    assert status["scores_specialist_denied"] == 403 and status["summary_manager_denied"] == 403
    assert status["simulate"] == 200 and status["simulate_invalid"] == 422
    assert status["supply_admin_unknown"] == 404
    assert len(new["scores"][1]["items"]) == 50 and new["scores"][1]["total"] > 200
    assert any(i["top_factor"] for i in new["scores_high"][1]["items"])
    assert all(v[2] for k, v in new.items() if k.startswith(("scores", "summary"))), "audited"
    assert any(not c["suppressed"] for c in new["summary_admin"][1]["cells"])
    supply_groups = new["supply_admin"][1]["groups"]
    assert any(g["headcount"] for g in supply_groups)


def test_the_edge_rows_are_really_there(history_app: Any) -> None:
    """Guard: the edge rows of the fixture exist, so the comparison covers them."""
    container = history_app.state.container
    today = container.clock.now().date()
    with container.session_factory() as db:
        spells = SqlEmploymentHistory(db).spells(start=add_months(today, -36), end=today)
        assert any(s.pay_grade == "" for s in spells), "a spell without pay grade"
        exits = set(
            db.execute(
                select(HrJobHistory.employee_id).where(HrJobHistory.change_type == "termination")
            ).scalars()
        )
        assert any(s.termination_date is not None and s.employee_id not in exits for s in spells), (
            "a leaver without a termination row"
        )
        active = [
            e.id
            for e in SqlCoreHRDirectory(db).search(
                query=None, department_id=None, limit=5000, offset=0
            )[0]
        ]
        profiles = SqlSkillsDirectory(db).profiles(active)
        assert any(i not in profiles for i in active), "a person without skills"


# --- 4. One-pass supply ---------------------------------------------------------------------


def test_one_pass_supply_matches_per_skill_supply() -> None:
    rng = random.Random(411)
    keys = [f"s{i}" for i in range(12)]
    for _ in range(300):
        people = list(range(rng.randint(0, 40)))
        profiles: dict[int, dict[str, int]] = {}
        for p in people:
            if rng.random() < 0.2:
                continue  # nobody assessed this person
            profiles[p] = {
                rng.choice([*keys, "not-in-catalogue"]): rng.choice([0, 1, 2, 3, 4, 5, 6, -1])
                for _ in range(rng.randint(0, 8))
            }
        members = people + rng.sample(people, k=min(len(people), 5)) + [999]  # dupes, unknown
        asked = rng.sample(keys, k=rng.randint(0, len(keys)))
        assert supply_by_skill(asked, members, profiles) == ref_supply_by_skill(
            asked, members, profiles
        )
        assert supply_by_skill(iter(asked), iter(members), profiles) == ref_supply_by_skill(
            asked, members, profiles
        )
