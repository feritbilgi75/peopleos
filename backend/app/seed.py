"""Seed a FICTIONAL organisation ("Corvane Industries") for demos, tests and benchmarks.

Every person, salary and address is invented. E-mail addresses use the reserved
``.example`` TLD (RFC 2606). The generator is deterministic (fixed RNG seed) so
benchmarks are reproducible for a given ``--employees`` size.

Usage:  uv run python -m app.seed [--employees 240] [--reset] [--history]

``--history`` adds 24 months of leavers and replacements (Module 1 workforce history). Module 3
trains its attrition model on it. Without it the data is the small default that tests use.
"""

from __future__ import annotations

import argparse
import os
import random
import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import MetaData, delete, func, select, update
from sqlalchemy import text as sql_text
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.sql.compiler import IdentifierPreparer

from app.container import Ports
from app.core.clock import Clock, SystemClock
from app.core.config import get_settings
from app.core.db import Base, build_engine, build_session_factory

# Registers every module's tables in Base.metadata. Without it ``_reset`` only deletes the
# tables whose models this file happens to import and leaves rows that point at hr_employee.
from app.models_registry import metadata as _all_models_metadata  # noqa: F401  # isort: skip
from app.modules.analytics.seed_m3 import seed_analytics
from app.modules.core_hr.adapters import SqlCoreHRDirectory, SqlLeaveLedger
from app.modules.core_hr.hris.seed import HISTORY_ENV
from app.modules.core_hr.models import HrCompensation, HrDepartment, HrEmployee, HrLeaveBalance
from app.modules.core_hr.seed_m1 import seed_core_hr
from app.modules.experience import reference_data as ref
from app.modules.experience.copilot.models import XpPolicyChunk, XpPolicyDocument
from app.modules.experience.copilot.text import chunk_markdown
from app.modules.experience.decision.models import XpRoleRequirement
from app.modules.experience.engagement.models import (
    XpRecognition,
    XpSurveyAnswer,
    XpSurveyResponse,
)
from app.modules.experience.engagement.sentiment import analyse as sentiment_of
from app.modules.experience.engagement.service import EngagementService
from app.modules.experience.workflows.models import XpWorkflowDefinition, XpWorkflowStep
from app.modules.experience.workflows.repository import WorkflowRepository
from app.modules.experience.workflows.service import WorkflowService
from app.modules.talent.models import TaCourse, TaEmployeeSkill, TaSkill
from app.modules.talent.seed_m2 import seed_talent
from app.platform.audit.models import AuditChainHead, AuditEventRow
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.models import UserAccount, UserSession
from app.platform.identity.passwords import PasswordHasher
from app.platform.identity.permissions import Principal, Role
from app.platform.notifications.service import EventPublisher

DEMO_DOMAIN = "corvane.example"
DEFAULT_DEMO_PASSWORD = "PeopleOS-demo-2026"  # fictional local demo accounts only

DEPARTMENTS = [
    ("ENG", "Engineering"),
    ("PRD", "Product"),
    ("PPL", "People & Culture"),
    ("FIN", "Finance"),
    ("OPS", "Operations"),
    ("SAL", "Sales"),
    ("SUP", "Customer Support"),
    ("ITS", "IT & Security"),
]
TITLES = {
    "ENG": ["Software Engineer", "Senior Software Engineer", "QA Engineer", "Data Engineer"],
    "PRD": ["Product Manager", "Product Designer", "UX Researcher"],
    "PPL": ["HR Specialist", "Talent Partner", "Learning Coordinator"],
    "FIN": ["Financial Analyst", "Payroll Specialist", "Internal Auditor"],
    "OPS": ["Operations Analyst", "Logistics Coordinator", "Facilities Lead"],
    "SAL": ["Account Executive", "Sales Engineer", "Partner Manager"],
    "SUP": ["Support Specialist", "Support Engineer", "Customer Success Manager"],
    "ITS": ["Systems Administrator", "Security Analyst", "IT Support Technician"],
}
FIRST = [
    "Ayla",
    "Mert",
    "Selin",
    "Deniz",
    "Emre",
    "Zeynep",
    "Can",
    "Elif",
    "Kerem",
    "Ece",
    "Jonas",
    "Maya",
    "Liam",
    "Nora",
    "Ravi",
    "Priya",
    "Tomás",
    "Lucía",
    "Kenji",
    "Aiko",
    "Omar",
    "Leila",
    "Sven",
    "Ingrid",
    "Marek",
    "Hana",
    "Felix",
    "Clara",
    "Amara",
    "Kofi",
]
LAST = [
    "Demir",
    "Kaya",
    "Aydın",
    "Arslan",
    "Yılmaz",
    "Şahin",
    "Koç",
    "Öztürk",
    "Brandt",
    "Okafor",
    "Lindqvist",
    "Novak",
    "Moreau",
    "Haddad",
    "Iyer",
    "Tanaka",
    "Silva",
    "Costa",
    "Fischer",
    "Mensah",
    "Kowalski",
    "Petrov",
    "Rossi",
    "Nakamura",
    "Ortega",
]
CITIES = ["Ankara", "Istanbul", "Izmir", "Berlin", "Lisbon", "Remote"]
LOCATIONS = ["Ankara HQ", "Istanbul Office", "Berlin Office", "Remote"]


@dataclass(frozen=True)
class DemoAccount:
    email: str
    role: Role
    first: str
    last: str
    title: str
    dept: str


DEMO_ACCOUNTS = [
    DemoAccount(
        f"ayla.demir@{DEMO_DOMAIN}", Role.EMPLOYEE, "Ayla", "Demir", "Software Engineer", "ENG"
    ),
    DemoAccount(
        f"mert.kaya@{DEMO_DOMAIN}", Role.MANAGER, "Mert", "Kaya", "Engineering Manager", "ENG"
    ),
    DemoAccount(
        f"selin.aydin@{DEMO_DOMAIN}", Role.HR_SPECIALIST, "Selin", "Aydın", "HR Specialist", "PPL"
    ),
    DemoAccount(
        f"deniz.arslan@{DEMO_DOMAIN}",
        Role.HR_ADMIN,
        "Deniz",
        "Arslan",
        "Head of People Operations",
        "PPL",
    ),
    DemoAccount(
        f"ops.admin@{DEMO_DOMAIN}",
        Role.SYSTEM_ADMIN,
        "Kerem",
        "Koç",
        "Systems Administrator",
        "ITS",
    ),
    DemoAccount(
        f"audit@{DEMO_DOMAIN}", Role.AUDITOR, "Ingrid", "Lindqvist", "Internal Auditor", "FIN"
    ),
]


# Example cross-department request type (FR-WORKFLOW-013): line manager, then the
# IT & Security queue, then the Finance queue. Each queue is the department's people who
# hold workflow:approve.
EQUIPMENT_REQUEST: dict[str, Any] = {
    "key": "equipment_purchase",
    "name": "Equipment purchase",
    "description": "Ask for a laptop, monitor or other work equipment. IT and Finance approve it.",
    "category": "general",
    "fields": [
        {"name": "item", "label": "What do you need", "type": "text"},
        {"name": "estimated_cost", "label": "Estimated cost (TRY)", "type": "number"},
        {"name": "reason", "label": "Why you need it", "type": "textarea"},
    ],
    "steps": [
        {"name": "Line manager approval", "assignee": "manager"},
        {"name": "IT review", "assignee": "dept:ITS"},
        {"name": "Finance approval", "assignee": "dept:FIN"},
    ],
}
# With demo activity, the heads of these departments get a fictional manager account, so the
# IT and Finance queues of the example have someone who can act. Without demo activity
# nobody holds those queues and the example is refused with 409 ``no_approver``.
TEAM_APPROVER_ACCOUNTS = [
    ("ITS", f"it.approvals@{DEMO_DOMAIN}"),
    ("FIN", f"finance.approvals@{DEMO_DOMAIN}"),
]


def _reset(db: Session) -> None:
    module_tables = [
        t
        for t in reversed(Base.metadata.sorted_tables)
        if t.name.startswith(("xp_", "ntf_", "ta_", "pa_"))
    ]
    for table in module_tables:
        db.execute(table.delete())
    for model in (
        UserSession,
        UserAccount,
        AuditEventRow,
        AuditChainHead,
    ):
        db.execute(delete(model))
    db.execute(update(HrEmployee).values(manager_id=None))
    db.execute(update(HrDepartment).values(head_employee_id=None))
    # Every hr_ table, children first, so new Module 1 tables need no edit here.
    for table in reversed(Base.metadata.sorted_tables):
        if table.name.startswith("hr_"):
            db.execute(table.delete())


def id_sequence_statements(metadata: MetaData, preparer: IdentifierPreparer) -> list[str]:
    """One ``setval`` statement per table with an auto-increment integer key (PostgreSQL).

    Table and column names come from the ORM metadata, never from user input."""
    statements = []
    for table in metadata.sorted_tables:
        column = table.autoincrement_column
        if column is None or table.schema is not None:
            continue
        t, c = preparer.quote(table.name), preparer.quote(column.name)
        statements.append(
            f"SELECT setval(pg_get_serial_sequence('{t}', '{column.name}'), "  # noqa: S608
            f"COALESCE(MAX({c}), 1), MAX({c}) IS NOT NULL) FROM {t}"
        )
    return statements


def sync_id_sequences(db: Session) -> int:
    """Move every PostgreSQL id sequence up to the table's largest id.

    Seed generators insert rows with explicit ids, which leaves the sequence at 1; the next
    insert through the API would then collide. SQLite has no sequences: no-op, returns 0."""
    bind = db.get_bind()
    if bind.dialect.name != "postgresql":
        return 0
    statements = id_sequence_statements(Base.metadata, bind.dialect.identifier_preparer)
    for statement in statements:
        db.execute(sql_text(statement))
    return len(statements)


def seed(
    db: Session,
    *,
    employees: int = 240,
    password: str | None = None,
    hasher: PasswordHasher | None = None,
    year: int | None = None,
    demo_activity: bool = False,
    clock: Clock | None = None,
) -> dict[str, int]:
    """Create departments, employees, compensation, leave balances, demo users and the
    Module 4 reference data. ``demo_activity`` adds sample requests, a survey with
    synthetic responses and recognition posts for live demos."""
    rng = random.Random(411)
    hasher = hasher or PasswordHasher(n=get_settings().scrypt_n)
    password = password or os.environ.get("PEOPLEOS_DEMO_PASSWORD", DEFAULT_DEMO_PASSWORD)
    year = year or SystemClock().now().year
    now = SystemClock().now()

    depts = {code: HrDepartment(code=code, name=name) for code, name in DEPARTMENTS}
    db.add_all(depts.values())
    db.flush()

    counter = 0

    def new_employee(
        first: str,
        last: str,
        title: str,
        dept: str,
        manager: HrEmployee | None,
        email: str | None = None,
    ) -> HrEmployee:
        nonlocal counter
        counter += 1
        e = HrEmployee(
            employee_number=f"CV-{10000 + counter}",
            first_name=first,
            last_name=last,
            work_email=email
            or f"{first}.{last}.{counter}@{DEMO_DOMAIN}".lower()
            .replace("ı", "i")
            .replace("ş", "s")
            .replace("ö", "o")
            .replace("ç", "c")
            .replace("ü", "u")
            .replace("ğ", "g")
            .replace("á", "a")
            .replace("í", "i")
            .replace("ó", "o")
            .replace("é", "e")
            .replace("ú", "u"),
            job_title=title,
            department_id=depts[dept].id,
            manager_id=manager.id if manager else None,
            location=rng.choice(LOCATIONS),
            hire_date=date(2014, 1, 1) + timedelta(days=rng.randint(0, 4300)),
            employment_type=rng.choices(["full_time", "part_time", "contractor"], [88, 7, 5])[0],
            birth_date=date(1965, 1, 1) + timedelta(days=rng.randint(0, 13000)),
            phone=f"+90 5{rng.randint(30, 59)} {rng.randint(100, 999)} {rng.randint(1000, 9999)}",
            home_city=rng.choice(CITIES),
        )
        db.add(e)
        db.flush()
        return e

    # Leadership: a CEO and one head per department.
    ceo = new_employee("Hana", "Tanaka", "Chief Executive Officer", "OPS", None)
    heads: dict[str, HrEmployee] = {}
    demo_by_email: dict[str, HrEmployee] = {}
    for code, name in DEPARTMENTS:
        if code == "PPL":
            d = DEMO_ACCOUNTS[3]
            heads[code] = new_employee(d.first, d.last, d.title, code, ceo, d.email)
            demo_by_email[d.email] = heads[code]
        else:
            heads[code] = new_employee(
                rng.choice(FIRST), rng.choice(LAST), f"Head of {name}", code, ceo
            )
        depts[code].head_employee_id = heads[code].id

    # Demo accounts (other than the People head created above).
    mert = new_employee(
        "Mert", "Kaya", "Engineering Manager", "ENG", heads["ENG"], DEMO_ACCOUNTS[1].email
    )
    demo_by_email[DEMO_ACCOUNTS[1].email] = mert
    for d in DEMO_ACCOUNTS:
        if d.email in demo_by_email:
            continue
        manager = mert if d.email.startswith("ayla") else heads[d.dept]
        demo_by_email[d.email] = new_employee(d.first, d.last, d.title, d.dept, manager, d.email)

    # Fill the organisation up to the requested size, two levels deep under heads.
    team_leads: list[HrEmployee] = [mert]
    while counter < employees:
        code = rng.choice(DEPARTMENTS)[0]
        if rng.random() < 0.12 or not any(t.department_id == depts[code].id for t in team_leads):
            lead = new_employee(
                rng.choice(FIRST),
                rng.choice(LAST),
                f"Team Lead, {depts[code].name}",
                code,
                heads[code],
            )
            team_leads.append(lead)
            continue
        leads = [t for t in team_leads if t.department_id == depts[code].id]
        new_employee(
            rng.choice(FIRST), rng.choice(LAST), rng.choice(TITLES[code]), code, rng.choice(leads)
        )

    all_emps = db.execute(select(HrEmployee)).scalars().all()
    for e in all_emps:
        grade = (
            "E5"
            if "Chief" in e.job_title or "Head" in e.job_title
            else (
                "E4"
                if "Lead" in e.job_title or "Manager" in e.job_title
                else rng.choice(["E1", "E2", "E3"])
            )
        )
        base = {"E1": 540_000, "E2": 780_000, "E3": 1_020_000, "E4": 1_380_000, "E5": 2_100_000}[
            grade
        ] * rng.uniform(0.9, 1.15)
        db.add(
            HrCompensation(
                employee_id=e.id,
                currency="TRY",
                annual_base=Decimal(round(base, -3)),
                bonus_target_pct=Decimal({"E5": 25, "E4": 15}.get(grade, 8)),
                pay_grade=grade,
                effective_from=date(year, 1, 1),
            )
        )
        entitled = Decimal(14 if (now.date() - e.hire_date).days < 5 * 365 else 20)
        db.add_all(
            [
                HrLeaveBalance(
                    employee_id=e.id,
                    leave_type="annual",
                    year=year,
                    entitled_days=entitled,
                    used_days=Decimal(rng.randint(0, int(entitled))),
                ),
                HrLeaveBalance(
                    employee_id=e.id,
                    leave_type="sick",
                    year=year,
                    entitled_days=Decimal(10),
                    used_days=Decimal(rng.randint(0, 4)),
                ),
                HrLeaveBalance(
                    employee_id=e.id,
                    leave_type="personal",
                    year=year,
                    entitled_days=Decimal(3),
                    used_days=Decimal(rng.randint(0, 3)),
                ),
            ]
        )

    # The demo employee gets a fixed, realistic annual balance so the leave demo works
    # regardless of the random draw (10 of 14 days left).
    ayla = demo_by_email[DEMO_ACCOUNTS[0].email]
    db.flush()
    db.execute(
        update(HrLeaveBalance)
        .where(HrLeaveBalance.employee_id == ayla.id, HrLeaveBalance.leave_type == "annual")
        .values(entitled_days=Decimal(14), used_days=Decimal(4))
    )

    password_hash = hasher.hash(password)
    for d in DEMO_ACCOUNTS:
        emp = demo_by_email[d.email]
        db.add(
            UserAccount(
                email=d.email,
                display_name=f"{d.first} {d.last}",
                password_hash=password_hash,
                role=d.role.value,
                employee_id=emp.id,
                is_active=True,
                failed_attempts=0,
                created_at=now,
            )
        )
    db.flush()
    seed_core_hr(db, Ports())  # Module 1 hook: own generators, existing values unchanged
    seed_experience(db, rng, now, list(all_emps), {c: d for c, d in depts.items()})
    seed_talent(db, Ports())  # Module 2 hook: after skills and courses exist
    seed_analytics(db, Ports())  # Module 3 hook: after Modules 1, 2 and 4
    if demo_activity:
        seed_demo_activity(db, rng, clock or SystemClock(), demo_by_email)
    sync_id_sequences(db)  # after every module seed: explicit ids must not strand sequences
    return {
        "departments": len(depts),
        "employees": int(db.execute(select(func.count()).select_from(HrEmployee)).scalar_one()),
        "users": len(DEMO_ACCOUNTS),
    }


def seed_experience(
    db: Session,
    rng: random.Random,
    now: datetime,
    employees: list[HrEmployee],
    depts: dict[str, HrDepartment],
) -> None:
    """Module 4 reference data: request types, policy handbook, skills and role profiles."""
    for d in [*ref.WORKFLOW_DEFINITIONS, EQUIPMENT_REQUEST]:
        wd = XpWorkflowDefinition(
            key=d["key"],
            version=1,
            name=d["name"],
            description=d["description"],
            category=d["category"],
            fields=[{"required": True, **f} for f in d["fields"]],
            fulfilment_group=d.get("fulfilment_group"),
            fulfilment_name=d.get("fulfilment_name"),
            is_active=True,
            created_at=now,
        )
        db.add(wd)
        db.flush()
        for i, step in enumerate(d["steps"], start=1):
            db.add(
                XpWorkflowStep(
                    definition_id=wd.id, position=i, name=step["name"], assignee=step["assignee"]
                )
            )
    for pol in ref.POLICIES:
        doc = XpPolicyDocument(
            key=pol["key"],
            version=1,
            title=pol["title"],
            category=pol["category"],
            visibility=pol["visibility"],
            summary=pol["summary"],
            body=pol["body"],
            is_current=True,
            published_at=now,
        )
        db.add(doc)
        db.flush()
        for i, (heading, text) in enumerate(chunk_markdown(pol["body"])):
            db.add(
                XpPolicyChunk(
                    document_id=doc.id,
                    ordinal=i,
                    heading=heading,
                    text=text,
                    visibility=pol["visibility"],
                    is_current=True,
                )
            )
    db.add_all(TaSkill(key=k, name=n, category=c) for k, n, c in ref.SKILLS)
    db.flush()
    db.add_all(
        TaCourse(key=k, title=t, skill_key=s, target_level=lvl, hours=h)
        for k, t, s, lvl, h in ref.COURSES
    )
    code_of = {d.id: code for code, d in depts.items()}
    for e in employees:
        senior = (
            1
            if any(w in e.job_title for w in ("Senior", "Lead", "Head", "Manager", "Chief"))
            else 0
        )
        skills = ref.DEPARTMENT_SKILLS[code_of[e.department_id]]
        chosen = rng.sample(skills, k=min(len(skills), rng.randint(3, 5)))
        if senior:
            chosen = list(dict.fromkeys([*chosen, "leadership", "coaching"]))
        for key in chosen:
            level = min(5, max(1, rng.choices([1, 2, 3, 4, 5], [8, 22, 35, 25, 10])[0] + senior))
            db.add(TaEmployeeSkill(employee_id=e.id, skill_key=key, level=level))
    for role in ref.ROLE_REQUIREMENTS:
        db.add(
            XpRoleRequirement(
                key=role["key"],
                title=role["title"],
                description=role["description"],
                skills=role["skills"],
                is_active=True,
                updated_at=now,
            )
        )
    db.flush()


def _principal(db: Session, email: str) -> Principal:
    u = db.execute(select(UserAccount).where(UserAccount.email == email)).scalar_one()
    return Principal(u.id, u.email, u.display_name, Role(u.role), u.employee_id, 0)


def _seed_team_approvers(db: Session, clock: Clock) -> None:
    """Fictional manager accounts for the department heads of TEAM_APPROVER_ACCOUNTS.

    They share the demo password (copied hash of the first demo account)."""
    password_hash = db.execute(
        select(UserAccount.password_hash).where(UserAccount.email == DEMO_ACCOUNTS[0].email)
    ).scalar_one()
    for code, email in TEAM_APPROVER_ACCOUNTS:
        head = db.execute(
            select(HrEmployee)
            .join(HrDepartment, HrDepartment.head_employee_id == HrEmployee.id)
            .where(HrDepartment.code == code)
        ).scalar_one_or_none()
        if head is None:
            continue
        db.add(
            UserAccount(
                email=email,
                display_name=f"{head.first_name} {head.last_name}",
                password_hash=password_hash,
                role=Role.MANAGER.value,
                employee_id=head.id,
                is_active=True,
                failed_attempts=0,
                created_at=clock.now(),
            )
        )
    db.flush()


def seed_demo_activity(
    db: Session, rng: random.Random, clock: Clock, demo: dict[str, HrEmployee]
) -> None:
    """Sample activity so a fresh demo has something in every inbox. All synthetic."""
    meta = RequestMeta(request_id="seed")
    audit = AuditService(db, clock)
    publisher = EventPublisher(db, clock)
    accounts = AccountDirectory(db)
    directory = SqlCoreHRDirectory(db)
    wf = WorkflowService(
        WorkflowRepository(db),
        directory,
        SqlLeaveLedger(db),
        accounts,
        publisher,
        audit,
        clock,
        meta,
    )
    _seed_team_approvers(db, clock)
    ayla = _principal(db, DEMO_ACCOUNTS[0].email)
    mert = _principal(db, DEMO_ACCOUNTS[1].email)
    today = clock.now().date()
    start = today + timedelta(days=14 + (7 - today.weekday()) % 7)  # a Monday, two weeks out
    if start.year != today.year:
        start = today + timedelta(days=(7 - today.weekday()) % 7 or 7)
    end = start + timedelta(days=min(1, (date(start.year, 12, 31) - start).days))
    balances = {
        b.leave_type: b for b in directory.leave_balances(ayla.employee_id or 0, start.year)
    }
    if balances.get("annual") and balances["annual"].remaining_days >= 2:
        wf.submit(
            ayla,
            "leave_request",
            {
                "leave_type": "annual",
                "start_date": start.isoformat(),
                "end_date": end.isoformat(),
                "reason": "Family visit",
            },
            "seed-ayla-leave",
        )
    wf.submit(
        mert,
        "onboarding",
        {
            "starter_name": "Lena Hoffmann",
            "start_date": (today + timedelta(days=21)).isoformat(),
            "role_title": "Software Engineer",
            "equipment": "Developer laptop",
        },
        "seed-mert-onboarding",
    )

    eng = EngagementService(db, directory, accounts, publisher, audit, clock, meta, 5)
    survey = eng.create_survey(
        None,
        title=f"Quarterly pulse, Q4 {today.year}",
        description="Three short questions about your work. Answers are anonymous.",
        anonymous=True,
        audience_department_id=None,
        questions=[
            {"kind": "scale", "prompt": "How manageable is your workload?"},
            {"kind": "scale", "prompt": "How supported do you feel by your manager?"},
            {"kind": "text", "prompt": "What one thing would improve your work week?"},
        ],
        created_by_user_id=_principal(db, DEMO_ACCOUNTS[2].email).user_id,
    )
    eng.set_status(None, survey.id, "open")
    questions = sorted(eng._questions(survey.id), key=lambda q: q.ordinal)
    # Synthetic responses from fictional employees without login accounts.
    demo_ids = {e.id for e in demo.values()}
    pool = [e for e in db.execute(select(HrEmployee)).scalars() if e.id not in demo_ids]
    for e in rng.sample(pool, k=min(len(pool), 60)):
        rid = str(uuid.uuid4())
        db.add(
            XpSurveyResponse(
                id=rid,
                survey_id=survey.id,
                department_id=e.department_id,
                respondent_user_id=None,
                submitted_on=today,
            )
        )
        db.flush()
        for q in questions:
            if q.kind == "scale":
                db.add(
                    XpSurveyAnswer(
                        id=str(uuid.uuid4()),
                        response_id=rid,
                        question_id=q.id,
                        score=rng.choices([1, 2, 3, 4, 5], [5, 12, 30, 35, 18])[0],
                    )
                )
            elif rng.random() < 0.6:
                text = rng.choice(ref.SURVEY_TEXT_POOL)
                sent = sentiment_of(text)
                db.add(
                    XpSurveyAnswer(
                        id=str(uuid.uuid4()),
                        response_id=rid,
                        question_id=q.id,
                        text=text,
                        sentiment_label=sent.label,
                        sentiment_score=sent.score,
                    )
                )
    for giver, receiver, value, message in (
        (
            DEMO_ACCOUNTS[1].email,
            demo[DEMO_ACCOUNTS[0].email].id,
            "ownership",
            "Took the payroll export migration from idea to production without being asked.",
        ),
        (
            DEMO_ACCOUNTS[2].email,
            demo[DEMO_ACCOUNTS[1].email].id,
            "teamwork",
            "Thank you for running the onboarding sessions for the new support hires.",
        ),
    ):
        db.add(
            XpRecognition(
                from_user_id=_principal(db, giver).user_id,
                to_employee_id=receiver,
                value=value,
                message=message,
                created_at=clock.now(),
            )
        )
    db.flush()


def seed_database(
    factory: sessionmaker[Session],
    *,
    employees: int = 240,
    reset: bool = False,
    demo_activity: bool = True,
    history: bool = False,
) -> str:
    """The seed command without argument parsing. Safe to run twice: a seeded database is left
    alone unless ``reset`` is true; ``reset`` deletes everything first, then seeds again."""
    before = os.environ.get(HISTORY_ENV)
    if history:
        os.environ[HISTORY_ENV] = "1"  # read by the Module 1 HRIS seed
    try:
        with factory() as db, db.begin():
            seeded = db.execute(select(func.count()).select_from(UserAccount)).scalar_one()
            if seeded and not reset:
                return "Database already seeded; use --reset to recreate."
            if reset:
                _reset(db)
            return str(seed(db, employees=employees, demo_activity=demo_activity))
    finally:
        if history:  # leave the process environment as it was
            if before is None:
                os.environ.pop(HISTORY_ENV, None)
            else:
                os.environ[HISTORY_ENV] = before


def main() -> None:  # pragma: no cover - CLI
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--employees", type=int, default=240)
    parser.add_argument("--reset", action="store_true", help="delete all data first")
    parser.add_argument(
        "--no-demo-activity", action="store_true", help="skip sample requests and survey"
    )
    parser.add_argument(
        "--history",
        action="store_true",
        help="add 24 months of workforce history (needed to train the attrition model)",
    )
    args = parser.parse_args()
    settings = get_settings()
    if settings.environment == "production":
        raise SystemExit("Refusing to seed fictional data into a production environment.")
    factory = build_session_factory(build_engine(settings.database_url))
    print(
        seed_database(
            factory,
            employees=args.employees,
            reset=args.reset,
            demo_activity=not args.no_demo_activity,
            history=args.history,
        )
    )


if __name__ == "__main__":  # pragma: no cover
    main()
