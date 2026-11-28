"""Module 2 career and succession: fictional demo data.

Called once by ``seed_talent`` with its own generator (``Random(4135)``), so the existing
seed values (``Random(411)``) never move. Only new rows are written. No existing ``ta_`` row
is touched, and the demo accounts get no target, nomination or application, so the learning
screens keep their first-run state.

Small test organisations (under ``MIN_EMPLOYEES`` people) get no career data: the learning
tests there expect an empty path list. A larger demo (240 or 5,000 employees) gets:
- four career paths of three steps each, with skill requirements;
- career targets for about two dozen people, from their current job title;
- critical positions (department heads and two team leads), five succession plans with
  ranked successors, one vacant post and two without any plan, so the warnings show;
- five potential nominations from released ratings, some decided by HR;
- internal openings, internal applications at several stages and one earlier internal hire.

Deterministic for one organisation size and one calendar date. Rows go in as small batches.
"""

from __future__ import annotations

import random
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import SystemClock
from app.modules.core_hr.ports import CoreHRDirectory, DepartmentDTO, EmployeeDTO, EmployeeFactDTO
from app.modules.talent.career import potential as rules
from app.modules.talent.career.models import (
    TaCareerPath,
    TaCareerStep,
    TaCareerStepSkill,
    TaCareerTarget,
    TaCriticalPosition,
    TaInternalApplication,
    TaInternalNotice,
    TaPotentialNomination,
    TaSuccessionPlan,
    TaSuccessor,
)
from app.modules.talent.recruiting.models import (
    TaApplication,
    TaApplicationEvent,
    TaHireDecision,
    TaRequisition,
    TaRequisitionSkill,
)
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Role

if TYPE_CHECKING:
    from app.container import Ports

MIN_EMPLOYEES = 100
TARGETS_PER_PATH = 6

# key, name, description, steps: (title, summary, [(skill, required level, weight)])
PATHS: list[tuple[str, str, str, list[tuple[str, str, list[tuple[str, int, int]]]]]] = [
    (
        "eng-track",
        "Engineering craft",
        "From building features to shaping the technical direction of a team.",
        [
            (
                "Software Engineer",
                "Delivers well-tested features with some guidance.",
                [("python", 3, 3), ("sql", 2, 2), ("testing", 2, 1), ("communication", 2, 1)],
            ),
            (
                "Senior Software Engineer",
                "Owns services end to end and reviews the work of others.",
                [
                    ("python", 4, 3),
                    ("cloud", 3, 2),
                    ("testing", 3, 2),
                    ("security", 3, 1),
                    ("communication", 3, 1),
                ],
            ),
            (
                "Staff Engineer",
                "Sets technical direction across several teams.",
                [
                    ("python", 5, 3),
                    ("cloud", 4, 3),
                    ("security", 4, 2),
                    ("stakeholder_management", 3, 2),
                    ("coaching", 3, 1),
                ],
            ),
        ],
    ),
    (
        "management-track",
        "People management",
        "From leading a small team to leading a function.",
        [
            (
                "Team Lead",
                "Guides a small team and keeps delivery on track.",
                [("leadership", 3, 3), ("communication", 3, 2), ("coaching", 2, 2)],
            ),
            (
                "Manager",
                "Builds a team, grows people and handles trade-offs.",
                [
                    ("leadership", 4, 3),
                    ("coaching", 4, 2),
                    ("stakeholder_management", 3, 2),
                    ("communication", 4, 1),
                ],
            ),
            (
                "Head of function",
                "Leads managers and answers for a whole function.",
                [
                    ("leadership", 5, 3),
                    ("stakeholder_management", 4, 2),
                    ("negotiation", 4, 2),
                    ("coaching", 4, 1),
                ],
            ),
        ],
    ),
    (
        "data-track",
        "Analysis and finance",
        "From reporting to leading the analysis that decisions rest on.",
        [
            (
                "Financial Analyst",
                "Prepares reliable reports and models.",
                [
                    ("data_analysis", 3, 3),
                    ("sql", 3, 2),
                    ("financial_modelling", 3, 2),
                    ("communication", 2, 1),
                ],
            ),
            (
                "Senior Analyst",
                "Designs the analysis and explains it to decision makers.",
                [
                    ("data_analysis", 4, 3),
                    ("sql", 4, 2),
                    ("financial_modelling", 4, 2),
                    ("stakeholder_management", 3, 1),
                ],
            ),
            (
                "Lead Analyst",
                "Sets the analytical approach for a department.",
                [
                    ("data_analysis", 5, 3),
                    ("financial_modelling", 4, 2),
                    ("stakeholder_management", 4, 2),
                    ("coaching", 3, 1),
                ],
            ),
        ],
    ),
    (
        "product-track",
        "Product and design",
        "From shaping features to owning a product area.",
        [
            (
                "Product Designer",
                "Turns research into clear, usable designs.",
                [
                    ("ux_research", 3, 3),
                    ("product_discovery", 3, 2),
                    ("communication", 3, 1),
                    ("customer_empathy", 3, 1),
                ],
            ),
            (
                "Product Manager",
                "Owns a product area and its outcomes.",
                [
                    ("product_discovery", 4, 3),
                    ("ux_research", 3, 2),
                    ("data_analysis", 3, 2),
                    ("stakeholder_management", 3, 1),
                    ("customer_empathy", 4, 1),
                ],
            ),
            (
                "Senior Product Manager",
                "Leads several product areas and mentors other managers.",
                [
                    ("product_discovery", 5, 3),
                    ("stakeholder_management", 4, 2),
                    ("negotiation", 3, 2),
                    ("data_analysis", 4, 1),
                    ("coaching", 3, 1),
                ],
            ),
        ],
    ),
]
CRITICAL_REASONS = [
    "The department cannot run without this role for more than a few weeks.",
    "Few people hold the skills and the trust this role needs.",
    "A long notice period and a hard market make this post slow to refill.",
]
# (title, department code, status, headcount, visibility, [(skill, min level, weight, required)])
OPENINGS: list[tuple[str, str, str, int, str, list[tuple[str, int, int, bool]]]] = [
    (
        "Senior Software Engineer",
        "ENG",
        "open",
        1,
        "internal",
        [("python", 4, 4, True), ("cloud", 3, 3, False), ("testing", 3, 2, False)],
    ),
    (
        "Product Manager",
        "PRD",
        "open",
        1,
        "both",
        [("product_discovery", 4, 4, True), ("data_analysis", 3, 2, False)],
    ),
    (
        "Senior Analyst",
        "FIN",
        "open",
        2,
        "internal",
        [("data_analysis", 4, 4, True), ("sql", 4, 3, False), ("financial_modelling", 3, 2, False)],
    ),
    (
        "Team Lead",
        "OPS",
        "closed",
        1,
        "internal",
        [("leadership", 3, 4, True), ("communication", 3, 2, False)],
    ),
]
HIRE_REASON = (
    "Strong interviews and a clear fit for the team; the move was agreed with both managers."
)


def _at(day: date, hour: int = 9) -> datetime:
    return datetime.combine(day, time(hour, 0), tzinfo=UTC)


def seed_career(
    db: Session, rng: random.Random, ports: Ports, *, min_employees: int = MIN_EMPLOYEES
) -> None:
    """Called once by the module seed entry point."""
    today = SystemClock().now().date()
    workforce = {f.employee_id: f for f in ports.workforce_facts(db).employees_as_of(today)}
    if len(workforce) < min_employees:
        return
    directory = ports.core_hr(db)
    accounts = AccountDirectory(db)
    demo_ids = {a.employee_id for a in accounts.all_workforce() if a.employee_id}
    steps = _paths(db)
    _targets(db, rng, directory, steps, demo_ids)
    departments = {d.code: d for d in directory.departments()}
    _succession(db, rng, ports, departments, workforce, steps, demo_ids, accounts)
    _nominations(db, rng, ports, workforce, steps, demo_ids, accounts, today)
    _internal(db, rng, ports, departments, workforce, demo_ids, accounts, today)
    db.flush()


def _paths(db: Session) -> dict[str, list[int]]:
    """Create the paths. Returns step ids by path key, in step order."""
    out: dict[str, list[int]] = {}
    for key, name, description, steps in PATHS:
        db.add(TaCareerPath(key=key, name=name, description=description, active=True))
        db.flush()
        out[key] = []
        for position, (title, summary, requirements) in enumerate(steps, start=1):
            step = TaCareerStep(path_key=key, position=position, title=title, summary=summary)
            db.add(step)
            db.flush()
            out[key].append(step.id)
            db.add_all(
                TaCareerStepSkill(step_id=step.id, skill_key=s, required_level=lvl, weight=w)
                for s, lvl, w in requirements
            )
    db.flush()
    return out


def _targets(
    db: Session,
    rng: random.Random,
    directory: CoreHRDirectory,
    steps: dict[str, list[int]],
    demo_ids: set[int],
) -> None:
    """People whose job title is step 1 or 2 of a path aim for the next step."""
    now = SystemClock().now()
    taken: set[int] = set()
    for key, _name, _description, path_steps in PATHS:
        pool: list[tuple[int, int]] = []  # (employee id, target step id)
        for index, (title, _summary, _req) in enumerate(path_steps[:2]):
            found, _total = directory.search(query=title, department_id=None, limit=200, offset=0)
            for e in found:
                if e.job_title.strip().lower() == title.lower() and e.id not in demo_ids | taken:
                    pool.append((e.id, steps[key][index + 1]))
        for emp, step_id in rng.sample(pool, k=min(len(pool), TARGETS_PER_PATH)):
            db.add(TaCareerTarget(employee_id=emp, step_id=step_id, set_at=now))
            taken.add(emp)
    db.flush()


def _profile_pct(ports: Ports, db: Session, step_id: int, emp: int) -> float:
    reqs = [
        rules.StepSkill(r.skill_key, r.skill_key, r.required_level, r.weight)
        for r in db.execute(
            select(TaCareerStepSkill).where(TaCareerStepSkill.step_id == step_id)
        ).scalars()
    ]
    return rules.readiness(reqs, ports.skills(db).profile(emp)).pct


def _succession(
    db: Session,
    rng: random.Random,
    ports: Ports,
    departments: dict[str, DepartmentDTO],
    workforce: dict[int, EmployeeFactDTO],
    steps: dict[str, list[int]],
    demo_ids: set[int],
    accounts: AccountDirectory,
) -> None:
    hr = accounts.with_roles([Role.HR_ADMIN, Role.HR_SPECIALIST])
    owner = hr[0].user_id if hr else 1
    now = SystemClock().now()
    positions = {p.code: p for p in ports.org(db).positions(department_id=None, status="active")}
    wanted: list[tuple[str, bool, int, str]] = []  # code, plan?, target step index, risk
    codes = sorted(departments)
    for i, code in enumerate(codes[:5]):
        wanted.append((f"{code}-01", True, 2, ("high", "medium", "medium", "low", "high")[i]))
    wanted.append(("ENG-02", True, 1, "medium"))  # vacant: no incumbent named
    wanted.append(("OPS-02", False, 1, "medium"))  # critical, no plan yet
    wanted.append((f"{codes[5]}-01", False, 2, "medium"))  # critical, no plan yet
    members = ports.core_hr(db)
    plan_index = 0
    for code, with_plan, step_index, risk in wanted:
        pos = positions.get(code)
        if pos is None:
            continue
        db.add(
            TaCriticalPosition(
                position_id=pos.id,
                department_id=pos.department_id,
                reason=CRITICAL_REASONS[rng.randrange(len(CRITICAL_REASONS))],
                marked_by_user_id=owner,
                marked_at=now - timedelta(days=rng.randint(20, 200)),
            )
        )
        if not with_plan:
            continue
        dept = next(d for d in departments.values() if d.id == pos.department_id)
        vacant = code == "ENG-02"
        incumbent = None if vacant or code.endswith("-02") else dept.head_employee_id
        target = steps["management-track"][step_index]
        plan = TaSuccessionPlan(
            position_id=pos.id,
            incumbent_employee_id=incumbent,
            target_step_id=target,
            risk_of_loss=risk,
            owner_user_id=owner,
            created_at=now - timedelta(days=rng.randint(5, 60)),
            updated_at=now - timedelta(days=rng.randint(0, 5)),
        )
        db.add(plan)
        db.flush()
        pool = [
            e
            for e, f in workforce.items()
            if f.department_id == pos.department_id and e != incumbent and e not in demo_ids
        ]
        chosen = rng.sample(pool, k=min(len(pool), rng.randint(2, 4)))
        for rank, emp in enumerate(chosen, start=1):
            level = rules.suggest_readiness(_profile_pct(ports, db, target, emp))
            if plan_index == 0 and rank == 1:
                level = rules.READY_NOW  # one plan always shows a ready successor
            elif plan_index == 1:
                level = rules.ONE_TO_TWO  # one plan has nobody ready now
            person: EmployeeDTO | None = members.get(emp)
            db.add(
                TaSuccessor(
                    plan_id=plan.id,
                    employee_id=emp,
                    readiness=level,
                    rank=rank,
                    note="" if person is None else f"Current role: {person.job_title}.",
                )
            )
        plan_index += 1
    db.flush()


def _nominations(
    db: Session,
    rng: random.Random,
    ports: Ports,
    workforce: dict[int, EmployeeFactDTO],
    steps: dict[str, list[int]],
    demo_ids: set[int],
    accounts: AccountDirectory,
    today: date,
) -> None:
    cycles = ports.performance_facts(db).released_cycles()
    specialist = accounts.with_roles([Role.HR_SPECIALIST])
    admin = accounts.with_roles([Role.HR_ADMIN])
    if not cycles or not specialist or not admin:
        return
    cycle_id = cycles[-1][0]
    strong = sorted(
        r.employee_id
        for r in ports.performance_facts(db).ratings(cycle_id)
        if r.overall >= 4 and r.employee_id in workforce and r.employee_id not in demo_ids
    )
    if not strong:
        return
    passed: dict[int, int] = {}
    for e in ports.learning_facts(db).enrolments(since=today - timedelta(days=730), until=today):
        recent = e.completed_on is not None and e.completed_on >= today - timedelta(days=365)
        if e.status == "completed" and e.outcome == "pass" and recent:
            passed[e.employee_id] = passed.get(e.employee_id, 0) + 1
    progress = {r.employee_id: r for r in ports.performance_facts(db).ratings(cycle_id)}
    targets = dict(db.execute(select(TaCareerTarget.employee_id, TaCareerTarget.step_id)).all())
    states = ["confirmed", "confirmed", "nominated", "nominated", "declined"]
    for emp, state in zip(
        rng.sample(strong, k=min(len(strong), len(states))), states, strict=False
    ):
        rating = progress[emp]
        pct = _profile_pct(ports, db, targets[emp], emp) if emp in targets else None
        assessment = rules.assess_potential(
            rules.PotentialFacts(
                rating.overall, rating.goal_progress_pct, pct, None, passed.get(emp, 0)
            )
        )
        decided = state in ("confirmed", "declined")
        db.add(
            TaPotentialNomination(
                employee_id=emp,
                cycle_id=cycle_id,
                rule_snapshot={
                    "met_count": assessment.met_count,
                    "suggested": assessment.suggested,
                    "criteria": [
                        {
                            "key": c.key,
                            "label": c.label,
                            "rule": c.rule,
                            "met": c.met,
                            "has_data": c.has_data,
                            "value": c.value,
                            "detail": c.detail,
                        }
                        for c in assessment.criteria
                    ],
                },
                rule_version=rules.RULE_VERSION,
                status=state,
                nominated_by_user_id=specialist[0].user_id,
                nominated_by_employee_id=specialist[0].employee_id,
                reason="Delivered above the team bar this cycle and helps colleagues grow.",
                decided_by_user_id=admin[0].user_id if decided else None,
                decided_at=_at(today - timedelta(days=rng.randint(1, 20))) if decided else None,
                decision_note=(
                    "Confirmed after reading the rule reasons and talking to the line manager."
                    if state == "confirmed"
                    else "Declined for now; revisit after the next review cycle."
                )
                if decided
                else None,
                created_at=_at(today - timedelta(days=rng.randint(21, 40))),
            )
        )
    db.flush()


def _internal(
    db: Session,
    rng: random.Random,
    ports: Ports,
    departments: dict[str, DepartmentDTO],
    workforce: dict[int, EmployeeFactDTO],
    demo_ids: set[int],
    accounts: AccountDirectory,
    today: date,
) -> None:
    admin = accounts.with_roles([Role.HR_ADMIN])
    if not admin:
        return
    user = admin[0].user_id
    directory = ports.core_hr(db)
    pool_by_dept: dict[int, list[int]] = {}
    for e, f in sorted(workforce.items()):
        if e not in demo_ids:
            pool_by_dept.setdefault(f.department_id, []).append(e)
    stages = [
        ("applied",),
        ("applied", "screening"),
        ("applied", "screening", "interview"),
        ("applied", "screening", "interview", "offer"),
    ]
    for index, (title, code, status, headcount, visibility, skills) in enumerate(OPENINGS):
        dept = departments.get(code)
        if dept is None or dept.head_employee_id is None:
            continue
        opened = today - timedelta(days=rng.randint(8, 30) + (60 if status == "closed" else 0))
        req = TaRequisition(
            title=title,
            department_id=dept.id,
            position_id=None,
            hiring_manager_employee_id=dept.head_employee_id,
            headcount=headcount,
            status=status,
            visibility=visibility,
            created_by_user_id=user,
            approved_by_user_id=user,
            created_at=_at(opened - timedelta(days=3)),
            opened_at=_at(opened),
            closed_at=_at(today - timedelta(days=45)) if status == "closed" else None,
        )
        db.add(req)
        db.flush()
        db.add_all(
            TaRequisitionSkill(
                requisition_id=req.id, skill_key=s, min_level=lvl, weight=w, required=need
            )
            for s, lvl, w, need in skills
        )
        # Applicants come from other departments, so the move is a real change of team.
        others = [
            e
            for d, people in sorted(pool_by_dept.items())
            if d != dept.id
            for e in people
            if e != dept.head_employee_id
        ]
        count = 1 if status == "closed" else rng.randint(2, 4)
        for n, emp in enumerate(rng.sample(others, k=min(len(others), count))):
            path = (
                ("applied", "screening", "interview", "offer", "hired")
                if status == "closed"
                else stages[(index + n) % len(stages)]
            )
            _application(
                db, directory, req, emp, path, opened, today, user, hire=status == "closed"
            )
    db.flush()


def _application(
    db: Session,
    directory: CoreHRDirectory,
    req: TaRequisition,
    employee_id: int,
    path: tuple[str, ...],
    opened: date,
    today: date,
    user: int,
    *,
    hire: bool,
) -> None:
    person = directory.get(employee_id)
    if person is None:
        return
    start = opened + timedelta(days=2)
    row = TaApplication(
        candidate_id=None,
        employee_id=employee_id,
        requisition_id=req.id,
        stage=path[-1],
        cv_text="",
        created_by_user_id=None,
        applied_at=_at(start),
        updated_at=_at(min(today, start + timedelta(days=3 * (len(path) - 1)))),
    )
    db.add(row)
    db.flush()
    db.add(
        TaInternalApplication(
            application_id=row.id,
            employee_id=employee_id,
            from_department_id=person.department_id,
            from_job_title=person.job_title,
            created_at=_at(start),
        )
    )
    previous: str | None = None
    for step, stage in enumerate(path):
        event = TaApplicationEvent(
            application_id=row.id,
            from_stage=previous,
            to_stage=stage,
            actor_user_id=user,
            reason=None,
            at=_at(min(today, start + timedelta(days=3 * step))),
        )
        db.add(event)
        db.flush()
        if previous is not None:
            # Handled already: the scan must not notify anyone about demo history.
            db.add(TaInternalNotice(application_event_id=event.id, handled_at=event.at))
        previous = stage
    if hire:
        db.add(
            TaHireDecision(
                application_id=row.id,
                outcome="hire",
                reason=HIRE_REASON,
                start_date=today - timedelta(days=30),
                decided_by_user_id=user,
                decided_at=_at(today - timedelta(days=45), 15),
            )
        )
