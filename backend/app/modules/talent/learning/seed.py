"""Module 2 learning and development: fictional demo data.

Called once by ``seed_talent`` with its own generator (``Random(4134)``), so the existing
seed values (``Random(411)``) never move. Rows are bulk inserted and deterministic for one
organisation size and one calendar date (240 and 5,000 employees both run in seconds).

Module 4 must see the same data as before, so this seed never touches the existing
skill, course or employee-skill rows and adds no active course. Every "passed" record
and every certification that grants a level goes only to people who already have that
level. A retired (inactive) course shows the catalogue filter at work.

What it writes:
- One retired course, three training programs over the existing courses.
- Enrolments: open, passed, failed and withdrawn, for about a quarter of the workforce.
- Assessment history that matches the current levels (manager and self lines).
- Five certification types and certifications, some close to expiry or expired.
"""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.core.clock import SystemClock
from app.modules.talent.learning import levels
from app.modules.talent.learning.models import (
    TaCertificationType,
    TaCompetencyAssessment,
    TaEmployeeCertification,
    TaEnrolment,
    TaProgramCourse,
    TaTrainingProgram,
)
from app.modules.talent.models import TaCourse, TaEmployeeSkill
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Role

if TYPE_CHECKING:
    from app.container import Ports

CHUNK = 5000
ENROLMENT_SHARE = 0.26
CERTIFICATION_SHARE = 0.14
ASSESSMENT_SHARE = 0.18

RETIRED_COURSE = ("py-101", "Python basics (retired)", "python", 2, 12)
PROGRAMS = [
    (
        "eng-foundations",
        "Engineering foundations",
        "Core practice for engineers: production Python, tests and secure coding.",
        ["py-201", "test-201", "sec-201"],
    ),
    (
        "new-manager",
        "New manager path",
        "First steps in leading a team: management, coaching and clear writing.",
        ["lead-101", "coach-201", "comm-201"],
    ),
    (
        "data-practitioner",
        "Data practitioner",
        "Working with data: relational modelling and analysis.",
        ["sql-201", "data-201"],
    ),
]
# key, name, skill, level granted, validity in months
CERT_TYPES: list[tuple[str, str, str | None, int | None, int | None]] = [
    ("cloud-practitioner", "Cloud practitioner", "cloud", 3, 24),
    ("secure-coding", "Secure coding practitioner", "security", 3, 24),
    ("first-aid", "Workplace first aid", None, None, 24),
    ("data-protection", "Data protection essentials", None, None, 12),
    ("scrum-master", "Scrum master", "stakeholder_management", 3, 36),
]
OUTCOMES = (("pass", 58), ("fail", 7), ("open", 25), ("withdrawn", 10))


def _at(day: date, hour: int = 9) -> datetime:
    return datetime.combine(day, time(hour, 0), tzinfo=UTC)


def _bulk(db: Session, model: type, rows: list[dict[str, object]]) -> None:
    for i in range(0, len(rows), CHUNK):
        db.execute(insert(model), rows[i : i + CHUNK])


def seed_learning(db: Session, rng: random.Random, ports: Ports) -> None:
    """Called once by the module seed entry point."""
    today = SystemClock().now().date()
    skills: dict[int, dict[str, int]] = defaultdict(dict)
    for emp, key, level in db.execute(
        select(
            TaEmployeeSkill.employee_id, TaEmployeeSkill.skill_key, TaEmployeeSkill.level
        ).order_by(TaEmployeeSkill.employee_id, TaEmployeeSkill.skill_key)
    ):
        skills[emp][key] = level
    if not skills:
        return
    courses = {c.key: c for c in db.execute(select(TaCourse).order_by(TaCourse.key)).scalars()}
    people = sorted(skills)

    db.add(
        TaCourse(
            key=RETIRED_COURSE[0],
            title=RETIRED_COURSE[1],
            skill_key=RETIRED_COURSE[2],
            target_level=RETIRED_COURSE[3],
            hours=RETIRED_COURSE[4],
            active=False,
            provider="Corvane Academy",
            delivery="classroom",
        )
    )
    for key, title, description, members in PROGRAMS:
        db.add(TaTrainingProgram(key=key, title=title, description=description, active=True))
        db.flush()
        for position, course_key in enumerate((k for k in members if k in courses), start=1):
            db.add(TaProgramCourse(program_key=key, course_key=course_key, position=position))
    db.add_all(
        TaCertificationType(key=k, name=n, skill_key=s, grants_level=lvl, validity_months=months)
        for k, n, s, lvl, months in CERT_TYPES
    )
    db.flush()

    demo = _demo_people(db, ports)
    _enrolments(db, rng, today, people, skills, courses, demo)
    _assessments(db, rng, today, people, skills)
    _certifications(db, rng, today, people, skills, demo)
    db.flush()


def _demo_people(db: Session, ports: Ports) -> dict[str, list[int]]:
    """Employee ids of the demo employee, the demo manager and the manager's reports."""
    accounts = AccountDirectory(db)
    employee = [a.employee_id for a in accounts.with_roles([Role.EMPLOYEE]) if a.employee_id]
    manager = [a.employee_id for a in accounts.with_roles([Role.MANAGER]) if a.employee_id]
    reports = sorted(ports.core_hr(db).reports_of(manager[0])) if manager else []
    return {"employee": employee[:1], "manager": manager[:1], "reports": reports}


def _enrolments(
    db: Session,
    rng: random.Random,
    today: date,
    people: list[int],
    skills: dict[int, dict[str, int]],
    courses: dict[str, TaCourse],
    demo: dict[str, list[int]],
) -> None:
    active = sorted(k for k, c in courses.items() if c.active)
    rows: list[dict[str, object]] = []
    focus = set(demo["employee"]) | set(demo["reports"][:6])
    for emp in people:
        if emp not in focus and rng.random() > ENROLMENT_SHARE:
            continue
        picked = rng.sample(active, k=rng.randint(1, 3))
        have = skills[emp]
        for course_key in picked:
            course = courses[course_key]
            outcome = rng.choices([o for o, _ in OUTCOMES], [w for _, w in OUTCOMES])[0]
            enrolled = today - timedelta(days=rng.randint(12, 520))
            done = enrolled + timedelta(days=rng.randint(7, 70))
            if outcome == "open":
                enrolled = today - timedelta(days=rng.randint(1, 30))
            elif outcome == "pass" and have.get(course.skill_key, 0) < course.target_level:
                outcome = "open"  # a pass would raise the level: keep Module 4 data unchanged
                enrolled = today - timedelta(days=rng.randint(1, 30))
            row: dict[str, object] = {
                "employee_id": emp,
                "course_key": course_key,
                "program_key": None,
                "status": "enrolled",
                "enrolled_by_user_id": None,
                "enrolled_at": _at(enrolled),
                "completed_at": None,
                "completed_by_user_id": None,
                "outcome": None,
            }
            if outcome in ("pass", "fail"):
                row.update(status="completed", outcome=outcome, completed_at=_at(done, 16))
            elif outcome == "withdrawn":
                row.update(status="withdrawn")
            rows.append(row)
    _bulk(db, TaEnrolment, rows)


def _assessments(
    db: Session,
    rng: random.Random,
    today: date,
    people: list[int],
    skills: dict[int, dict[str, int]],
) -> None:
    """History lines that agree with the current levels (no level moves)."""
    rows: list[dict[str, object]] = []
    for emp in people:
        if rng.random() > ASSESSMENT_SHARE:
            continue
        for key in rng.sample(sorted(skills[emp]), k=min(2, len(skills[emp]))):
            level = skills[emp][key]
            when = today - timedelta(days=rng.randint(20, 400))
            rows.append(_assessment(emp, key, level, "manager", when))
            if rng.random() < 0.5:
                self_level = min(5, max(1, level + rng.choice((-1, 0, 1))))
                rows.append(_assessment(emp, key, self_level, "self", when + timedelta(days=1)))
    _bulk(db, TaCompetencyAssessment, rows)


def _assessment(emp: int, key: str, level: int, source: str, day: date) -> dict[str, object]:
    return {
        "employee_id": emp,
        "skill_key": key,
        "level": level,
        "source": source,
        "assessor_user_id": None,
        "note": None,
        "assessed_at": _at(day, 11),
    }


def _certifications(
    db: Session,
    rng: random.Random,
    today: date,
    people: list[int],
    skills: dict[int, dict[str, int]],
    demo: dict[str, list[int]],
) -> None:
    types = {t[0]: t for t in CERT_TYPES}
    rows: list[dict[str, object]] = []

    def add(emp: int, type_key: str, issued: date, *, expires: date | None = None) -> None:
        _, _, _, _, months = types[type_key]
        end = expires
        if end is None and months is not None:
            end = levels.add_months(issued, months)
        rows.append(
            {
                "employee_id": emp,
                "type_key": type_key,
                "issued_on": issued,
                "expires_on": end,
                "evidence_ref": f"CERT-{emp}-{type_key}",
                "verified_by_user_id": None,
                "revoked_at": None,
            }
        )

    # Demo cases: near expiry, one expired.
    if demo["employee"]:
        emp = demo["employee"][0]
        add(emp, "first-aid", today - timedelta(days=700), expires=today + timedelta(days=25))
        add(emp, "data-protection", today - timedelta(days=330), expires=today + timedelta(days=40))
    for emp in demo["reports"][:3]:
        add(emp, "data-protection", today - timedelta(days=400), expires=today - timedelta(days=35))
    taken = {(r["employee_id"], r["type_key"]) for r in rows}
    for emp in people:
        if rng.random() > CERTIFICATION_SHARE:
            continue
        type_key = rng.choice(sorted(types))
        _, _, skill, grants, months = types[type_key]
        if (emp, type_key) in taken:
            continue
        if grants is not None and skill is not None and skills[emp].get(skill, 0) < grants:
            continue  # a certification would raise the level: keep Module 4 data unchanged
        issued = today - timedelta(days=rng.randint(30, 900))
        end = None if months is None else levels.add_months(issued, months)
        if end is not None and end < today - timedelta(days=200):
            continue
        add(emp, type_key, issued)
        taken.add((emp, type_key))
    _bulk(db, TaEmployeeCertification, rows)
