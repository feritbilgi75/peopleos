"""SQL adapters for the HRIS ports. Skeleton: WP-1a implements every method.

Wired in ``app/container.py``. Nothing calls them until WP-1a lands.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.modules.core_hr.ports import (
    EmployeeDTO,
    EmployeeFactDTO,
    EmploymentSpellDTO,
    HireCommand,
    JobEventDTO,
    QualificationDTO,
)

_TODO = "Not built yet: WP-1a (MODULE1_PLAN.md section 3.1)"


class SqlEmployeeLifecycle:
    def __init__(self, db: Session) -> None:
        self._db = db

    def hire(self, cmd: HireCommand, *, actor_user_id: int) -> EmployeeDTO:
        raise NotImplementedError(_TODO)

    def terminate(self, employee_id: int, on: date, reason: str, *, actor_user_id: int) -> None:
        raise NotImplementedError(_TODO)


class SqlQualificationDirectory:
    def __init__(self, db: Session) -> None:
        self._db = db

    def qualifications(self, employee_id: int) -> list[QualificationDTO]:
        raise NotImplementedError(_TODO)


class SqlWorkforceFacts:
    def __init__(self, db: Session) -> None:
        self._db = db

    def employees_as_of(self, as_of: date) -> list[EmployeeFactDTO]:
        raise NotImplementedError(_TODO)

    def job_events(self, start: date, end: date) -> list[JobEventDTO]:
        raise NotImplementedError(_TODO)


class SqlEmploymentHistory:
    def __init__(self, db: Session) -> None:
        self._db = db

    def spells(self, *, start: date, end: date) -> list[EmploymentSpellDTO]:
        raise NotImplementedError(_TODO)
