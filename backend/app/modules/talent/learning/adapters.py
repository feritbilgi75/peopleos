"""SQL adapter for the LearningFacts port. Skeleton: WP-2d implements every method.

Wired in ``app/container.py``. Nothing calls it until WP-2d lands.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.modules.talent.ports import CertificationDTO, EnrolmentDTO

_TODO = "Not built yet: WP-2d (MODULE2_PLAN.md section 3.4)"


class SqlLearningFacts:
    def __init__(self, db: Session) -> None:
        self._db = db

    def enrolments(self, *, since: date, until: date) -> list[EnrolmentDTO]:
        raise NotImplementedError(_TODO)

    def certifications(self, *, as_of: date) -> list[CertificationDTO]:
        raise NotImplementedError(_TODO)

    def skill_supply(self) -> dict[str, dict[int, int]]:
        raise NotImplementedError(_TODO)
