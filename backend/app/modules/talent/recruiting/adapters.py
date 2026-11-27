"""SQL adapters for the recruiting ports. Skeleton: WP-2a implements every method.

Wired in ``app/container.py``. Nothing calls them until WP-2a lands.
Counts and dates only: candidate identities never leave Module 2.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.modules.talent.ports import HireDTO, RequisitionDTO, StageCountDTO

_TODO = "Not built yet: WP-2a (MODULE2_PLAN.md section 3.1)"


class SqlRecruitingFacts:
    def __init__(self, db: Session) -> None:
        self._db = db

    def pipeline(self, *, as_of: date, department_id: int | None = None) -> list[StageCountDTO]:
        raise NotImplementedError(_TODO)

    def hires(self, *, since: date, until: date) -> list[HireDTO]:
        raise NotImplementedError(_TODO)

    def open_requisitions(self, *, as_of: date) -> list[tuple[int, int, int]]:
        raise NotImplementedError(_TODO)


class SqlRecruitingPipeline:
    def __init__(self, db: Session) -> None:
        self._db = db

    def requisitions(self, *, start: date, end: date) -> list[RequisitionDTO]:
        raise NotImplementedError(_TODO)
