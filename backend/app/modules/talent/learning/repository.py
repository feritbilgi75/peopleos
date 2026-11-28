"""Module 2 learning: repository (infrastructure). All SQL for the slice lives here.

Reads ``ta_`` tables of this module only (skills, courses and career steps included).
No authorization here: the service decides who may call which method.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.talent.career.models import (
    TaCareerPath,
    TaCareerStep,
    TaCareerStepSkill,
    TaCareerTarget,
)
from app.modules.talent.learning.levels import EXPIRY_WARNING_DAYS, Requirement
from app.modules.talent.learning.models import (
    TaCertificationReminder,
    TaCertificationType,
    TaCompetencyAssessment,
    TaEmployeeCertification,
    TaEnrolment,
    TaProgramCourse,
    TaTrainingProgram,
)
from app.modules.talent.models import TaCourse, TaEmployeeSkill, TaSkill

CHUNK = 500


def _chunks(values: list[int]) -> Iterable[list[int]]:
    for i in range(0, len(values), CHUNK):
        yield values[i : i + CHUNK]


def _escape_like(term: str) -> str:
    """Make ``%``, ``_`` and ``\\`` plain text in a LIKE pattern (use with ``escape="\\"``)."""
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class LearningRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    # --- skills and levels -----------------------------------------------------------

    def skills(self) -> list[TaSkill]:
        return list(
            self._db.execute(select(TaSkill).order_by(TaSkill.category, TaSkill.name)).scalars()
        )

    def skill(self, key: str) -> TaSkill | None:
        return self._db.get(TaSkill, key)

    def skill_names(self) -> dict[str, str]:
        return {k: n for k, n in self._db.execute(select(TaSkill.key, TaSkill.name)).all()}

    def employee_skill(self, employee_id: int, skill_key: str) -> TaEmployeeSkill | None:
        return self._db.get(TaEmployeeSkill, (employee_id, skill_key))

    def employee_skills(self, employee_id: int) -> list[TaEmployeeSkill]:
        return list(
            self._db.execute(
                select(TaEmployeeSkill).where(TaEmployeeSkill.employee_id == employee_id)
            ).scalars()
        )

    def levels_for(self, employee_ids: Iterable[int]) -> dict[int, dict[str, int]]:
        out: dict[int, dict[str, int]] = {}
        for chunk in _chunks(sorted(set(employee_ids))):
            rows = self._db.execute(
                select(
                    TaEmployeeSkill.employee_id, TaEmployeeSkill.skill_key, TaEmployeeSkill.level
                ).where(TaEmployeeSkill.employee_id.in_(chunk))
            ).all()
            for emp, key, level in rows:
                out.setdefault(emp, {})[key] = level
        return out

    def set_current_level(
        self, employee_id: int, skill_key: str, level: int, source: str, at: datetime
    ) -> None:
        row = self.employee_skill(employee_id, skill_key)
        if row is None:
            self._db.add(
                TaEmployeeSkill(
                    employee_id=employee_id,
                    skill_key=skill_key,
                    level=level,
                    source=source,
                    assessed_at=at,
                )
            )
        else:
            row.level = level
            row.source = source
            row.assessed_at = at
        self._db.flush()

    def add_assessment(
        self,
        *,
        employee_id: int,
        skill_key: str,
        level: int,
        source: str,
        assessor_user_id: int | None,
        note: str | None,
        at: datetime,
    ) -> TaCompetencyAssessment:
        row = TaCompetencyAssessment(
            employee_id=employee_id,
            skill_key=skill_key,
            level=level,
            source=source,
            assessor_user_id=assessor_user_id,
            note=note,
            assessed_at=at,
        )
        self._db.add(row)
        self._db.flush()
        return row

    def assessments(self, employee_id: int, limit: int = 50) -> list[TaCompetencyAssessment]:
        return list(
            self._db.execute(
                select(TaCompetencyAssessment)
                .where(TaCompetencyAssessment.employee_id == employee_id)
                .order_by(TaCompetencyAssessment.id.desc())
                .limit(limit)
            ).scalars()
        )

    def latest_self_levels(self, employee_id: int) -> dict[str, TaCompetencyAssessment]:
        rows = self._db.execute(
            select(TaCompetencyAssessment)
            .where(
                TaCompetencyAssessment.employee_id == employee_id,
                TaCompetencyAssessment.source == "self",
            )
            .order_by(TaCompetencyAssessment.id)
        ).scalars()
        return {r.skill_key: r for r in rows}  # later rows replace earlier ones

    # --- courses and programs ----------------------------------------------------------

    def course(self, key: str, *, lock: bool = False) -> TaCourse | None:
        q = select(TaCourse).where(TaCourse.key == key)
        if lock:
            q = q.with_for_update()
        return self._db.execute(q).scalar_one_or_none()

    def courses(
        self, *, include_inactive: bool, query: str | None, skill_key: str | None
    ) -> list[TaCourse]:
        q = select(TaCourse).order_by(TaCourse.title)
        if not include_inactive:
            q = q.where(TaCourse.active.is_(True))
        if skill_key:
            q = q.where(TaCourse.skill_key == skill_key)
        if query:
            like = f"%{_escape_like(query.lower())}%"
            q = q.where(
                or_(
                    func.lower(TaCourse.title).like(like, escape="\\"),
                    func.lower(TaCourse.key).like(like, escape="\\"),
                )
            )
        return list(self._db.execute(q.limit(300)).scalars())

    def active_courses(self) -> list[TaCourse]:
        return self.courses(include_inactive=False, query=None, skill_key=None)

    def add_course(self, course: TaCourse) -> None:
        self._db.add(course)
        self._db.flush()

    def open_counts(self) -> dict[str, int]:
        rows = self._db.execute(
            select(TaEnrolment.course_key, func.count())
            .where(TaEnrolment.status == "enrolled")
            .group_by(TaEnrolment.course_key)
        ).all()
        return {k: n for k, n in rows}

    def open_count(self, course_key: str) -> int:
        return int(
            self._db.execute(
                select(func.count())
                .select_from(TaEnrolment)
                .where(TaEnrolment.course_key == course_key, TaEnrolment.status == "enrolled")
            ).scalar_one()
        )

    def program(self, key: str) -> TaTrainingProgram | None:
        return self._db.get(TaTrainingProgram, key)

    def programs(self, *, include_inactive: bool) -> list[TaTrainingProgram]:
        q = select(TaTrainingProgram).order_by(TaTrainingProgram.title)
        if not include_inactive:
            q = q.where(TaTrainingProgram.active.is_(True))
        return list(self._db.execute(q).scalars())

    def add_program(self, program: TaTrainingProgram) -> None:
        self._db.add(program)
        self._db.flush()

    def program_courses(self) -> dict[str, list[str]]:
        rows = self._db.execute(
            select(TaProgramCourse.program_key, TaProgramCourse.course_key).order_by(
                TaProgramCourse.program_key, TaProgramCourse.position
            )
        ).all()
        out: dict[str, list[str]] = {}
        for program, course in rows:
            out.setdefault(program, []).append(course)
        return out

    def set_program_courses(self, program_key: str, course_keys: list[str]) -> None:
        for row in self._db.execute(
            select(TaProgramCourse).where(TaProgramCourse.program_key == program_key)
        ).scalars():
            self._db.delete(row)
        self._db.flush()  # free the (program, position) slots before the new rows
        for position, key in enumerate(course_keys, start=1):
            self._db.add(
                TaProgramCourse(program_key=program_key, course_key=key, position=position)
            )
        self._db.flush()

    # --- enrolments ---------------------------------------------------------------------

    def enrolment(self, enrolment_id: int, *, lock: bool = False) -> TaEnrolment | None:
        q = select(TaEnrolment).where(TaEnrolment.id == enrolment_id)
        if lock:
            q = q.with_for_update()
        return self._db.execute(q).scalar_one_or_none()

    def enrolments_for(self, employee_id: int) -> list[TaEnrolment]:
        return list(
            self._db.execute(
                select(TaEnrolment)
                .where(TaEnrolment.employee_id == employee_id)
                .order_by(TaEnrolment.id.desc())
            ).scalars()
        )

    def open_enrolment(self, employee_id: int, course_key: str) -> TaEnrolment | None:
        return self._db.execute(
            select(TaEnrolment).where(
                TaEnrolment.employee_id == employee_id,
                TaEnrolment.course_key == course_key,
                TaEnrolment.status == "enrolled",
            )
        ).scalar_one_or_none()

    def add_enrolment(self, row: TaEnrolment) -> None:
        self._db.add(row)
        self._db.flush()

    def team_enrolment_counts(self, employee_ids: Iterable[int]) -> dict[int, tuple[int, int]]:
        """employee id -> (open enrolments, passed courses)."""
        out: dict[int, tuple[int, int]] = {}
        for chunk in _chunks(sorted(set(employee_ids))):
            rows = self._db.execute(
                select(
                    TaEnrolment.employee_id, TaEnrolment.status, TaEnrolment.outcome, func.count()
                )
                .where(TaEnrolment.employee_id.in_(chunk))
                .group_by(TaEnrolment.employee_id, TaEnrolment.status, TaEnrolment.outcome)
            ).all()
            for emp, status, outcome, n in rows:
                open_n, passed = out.get(emp, (0, 0))
                if status == "enrolled":
                    open_n += n
                elif status == "completed" and outcome == "pass":
                    passed += n
                out[emp] = (open_n, passed)
        return out

    # --- career steps (tables owned by M2-0) -----------------------------------------

    def steps(self) -> list[tuple[TaCareerStep, str]]:
        """Steps of active paths with the path name, in path and step order."""
        rows = self._db.execute(
            select(TaCareerStep, TaCareerPath.name)
            .join(TaCareerPath, TaCareerPath.key == TaCareerStep.path_key)
            .where(TaCareerPath.active.is_(True))
            .order_by(TaCareerPath.name, TaCareerStep.position)
        ).all()
        return [(s, n) for s, n in rows]

    def step(self, step_id: int) -> tuple[TaCareerStep, str] | None:
        row = self._db.execute(
            select(TaCareerStep, TaCareerPath.name)
            .join(TaCareerPath, TaCareerPath.key == TaCareerStep.path_key)
            .where(TaCareerStep.id == step_id)
        ).first()
        return None if row is None else (row[0], row[1])

    def step_requirements(self, step_ids: Iterable[int]) -> dict[int, list[Requirement]]:
        ids = sorted(set(step_ids))
        out: dict[int, list[Requirement]] = {i: [] for i in ids}
        if not ids:
            return out
        rows = self._db.execute(
            select(
                TaCareerStepSkill.step_id,
                TaCareerStepSkill.skill_key,
                TaSkill.name,
                TaCareerStepSkill.required_level,
                TaCareerStepSkill.weight,
            )
            .join(TaSkill, TaSkill.key == TaCareerStepSkill.skill_key)
            .where(TaCareerStepSkill.step_id.in_(ids))
            .order_by(TaCareerStepSkill.weight.desc(), TaSkill.name)
        ).all()
        for step_id, key, name, required, weight in rows:
            out[step_id].append(Requirement(key, name, required, weight))
        return out

    def target_step_id(self, employee_id: int) -> int | None:
        row = self._db.get(TaCareerTarget, employee_id)
        return None if row is None else row.step_id

    def target_step_ids(self, employee_ids: Iterable[int]) -> dict[int, int]:
        out: dict[int, int] = {}
        for chunk in _chunks(sorted(set(employee_ids))):
            rows = self._db.execute(
                select(TaCareerTarget.employee_id, TaCareerTarget.step_id).where(
                    TaCareerTarget.employee_id.in_(chunk)
                )
            ).all()
            out.update({e: s for e, s in rows})
        return out

    # --- certifications -----------------------------------------------------------------

    def cert_types(self) -> list[TaCertificationType]:
        return list(
            self._db.execute(
                select(TaCertificationType).order_by(TaCertificationType.name)
            ).scalars()
        )

    def cert_type(self, key: str) -> TaCertificationType | None:
        return self._db.get(TaCertificationType, key)

    def add_cert_type(self, row: TaCertificationType) -> None:
        self._db.add(row)
        self._db.flush()

    def cert(self, cert_id: int, *, lock: bool = False) -> TaEmployeeCertification | None:
        q = select(TaEmployeeCertification).where(TaEmployeeCertification.id == cert_id)
        if lock:
            q = q.with_for_update()
        return self._db.execute(q).scalar_one_or_none()

    def cert_exists(self, employee_id: int, type_key: str, issued_on: date) -> bool:
        return (
            self._db.execute(
                select(TaEmployeeCertification.id).where(
                    TaEmployeeCertification.employee_id == employee_id,
                    TaEmployeeCertification.type_key == type_key,
                    TaEmployeeCertification.issued_on == issued_on,
                )
            ).first()
            is not None
        )

    def add_cert(self, row: TaEmployeeCertification) -> None:
        self._db.add(row)
        self._db.flush()

    def certs(
        self,
        *,
        employee_ids: list[int] | None,
        status: str | None,
        today: date,
        limit: int,
    ) -> list[TaEmployeeCertification]:
        """Certifications of the given people (None: everyone), soonest expiry first."""
        c = TaEmployeeCertification
        q = select(c)
        if employee_ids is not None:
            q = q.where(c.employee_id.in_(employee_ids))
        horizon = today + timedelta(days=EXPIRY_WARNING_DAYS)
        if status == "revoked":
            q = q.where(c.revoked_at.is_not(None))
        elif status == "expired":
            q = q.where(c.revoked_at.is_(None), c.expires_on < today)
        elif status == "expiring":
            q = q.where(c.revoked_at.is_(None), c.expires_on >= today, c.expires_on <= horizon)
        elif status == "valid":
            q = q.where(c.revoked_at.is_(None), or_(c.expires_on.is_(None), c.expires_on > horizon))
        q = q.order_by(c.expires_on.is_(None), c.expires_on, c.id).limit(limit)
        return list(self._db.execute(q).scalars())

    def certs_for(self, employee_id: int) -> list[TaEmployeeCertification]:
        return self.certs(employee_ids=[employee_id], status=None, today=date.min, limit=500)

    def certs_expiring(self, employee_ids: Iterable[int], today: date) -> dict[int, int]:
        """employee id -> certifications expiring within the warning window or already expired."""
        c = TaEmployeeCertification
        horizon = today + timedelta(days=EXPIRY_WARNING_DAYS)
        out: dict[int, int] = {}
        for chunk in _chunks(sorted(set(employee_ids))):
            rows = self._db.execute(
                select(c.employee_id, func.count())
                .where(
                    c.employee_id.in_(chunk),
                    c.revoked_at.is_(None),
                    c.expires_on.is_not(None),
                    c.expires_on <= horizon,
                )
                .group_by(c.employee_id)
            ).all()
            out.update({e: n for e, n in rows})
        return out

    def scan_candidates(self, today: date) -> list[TaEmployeeCertification]:
        """Not revoked, with an expiry date inside the warning window or already past."""
        c = TaEmployeeCertification
        horizon = today + timedelta(days=EXPIRY_WARNING_DAYS)
        return list(
            self._db.execute(
                select(c)
                .where(c.revoked_at.is_(None), c.expires_on.is_not(None), c.expires_on <= horizon)
                .order_by(c.id)
            ).scalars()
        )

    def reminders_sent(self, cert_ids: Iterable[int]) -> dict[int, set[int]]:
        ids = sorted(set(cert_ids))
        out: dict[int, set[int]] = {}
        for chunk in _chunks(ids):
            rows = self._db.execute(
                select(
                    TaCertificationReminder.certification_id, TaCertificationReminder.threshold_days
                ).where(TaCertificationReminder.certification_id.in_(chunk))
            ).all()
            for cert_id, threshold in rows:
                out.setdefault(cert_id, set()).add(threshold)
        return out

    def claim_reminder(self, cert_id: int, threshold: int, at: datetime) -> bool:
        """Insert the reminder row inside a savepoint. False when the pair already exists.

        The primary key (certification, threshold) is the exactly-once guard, also when
        two workers scan at the same time.
        """
        try:
            with self._db.begin_nested():
                self._db.add(
                    TaCertificationReminder(
                        certification_id=cert_id, threshold_days=threshold, sent_at=at
                    )
                )
                self._db.flush()
        except IntegrityError:
            return False
        return True
