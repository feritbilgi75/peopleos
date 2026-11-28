"""SQL adapter for the LearningFacts port (read-only, ids and codes only).

Wired in ``app/container.py``. Module 3 reads training, certification and skill supply
facts through it. Per-person skill levels come from ``SkillsDirectory.profiles()``.
No notes, evidence references or assessor ids leave Module 2.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.clock import as_utc
from app.modules.talent.learning.models import TaEmployeeCertification, TaEnrolment
from app.modules.talent.models import TaCourse, TaEmployeeSkill
from app.modules.talent.ports import CertificationDTO, EnrolmentDTO

_ONE_DAY = timedelta(days=1)


def _start(day: date) -> datetime:
    return datetime.combine(day, time.min, tzinfo=UTC)


class SqlLearningFacts:
    def __init__(self, db: Session) -> None:
        self._db = db

    def enrolments(self, *, since: date, until: date) -> list[EnrolmentDTO]:
        """Enrolments created from ``since`` to ``until``, both days included."""
        rows = self._db.execute(
            select(TaEnrolment, TaCourse.skill_key, TaCourse.hours)
            .join(TaCourse, TaCourse.key == TaEnrolment.course_key)
            .where(
                TaEnrolment.enrolled_at >= _start(since),
                TaEnrolment.enrolled_at < _start(until) + _ONE_DAY,
            )
            .order_by(TaEnrolment.id)
        ).all()
        return [
            EnrolmentDTO(
                e.employee_id,
                e.course_key,
                skill_key,
                e.status,
                e.outcome,
                hours,
                as_utc(e.enrolled_at).date(),
                None if e.completed_at is None else as_utc(e.completed_at).date(),
            )
            for e, skill_key, hours in rows
        ]

    def certifications(self, *, as_of: date) -> list[CertificationDTO]:
        """Certifications valid on ``as_of``: issued, not expired, not revoked by then."""
        c = TaEmployeeCertification
        rows = self._db.execute(
            select(c)
            .where(
                c.issued_on <= as_of,
                or_(c.expires_on.is_(None), c.expires_on >= as_of),
                or_(c.revoked_at.is_(None), c.revoked_at >= _start(as_of) + _ONE_DAY),
            )
            .order_by(c.id)
        ).scalars()
        return [
            CertificationDTO(r.employee_id, r.type_key, r.issued_on, r.expires_on) for r in rows
        ]

    def skill_supply(self) -> dict[str, dict[int, int]]:
        rows = self._db.execute(
            select(TaEmployeeSkill.skill_key, TaEmployeeSkill.level, func.count())
            .group_by(TaEmployeeSkill.skill_key, TaEmployeeSkill.level)
            .order_by(TaEmployeeSkill.skill_key, TaEmployeeSkill.level)
        ).all()
        out: dict[str, dict[int, int]] = {}
        for key, level, n in rows:
            out.setdefault(key, {})[level] = n
        return out
