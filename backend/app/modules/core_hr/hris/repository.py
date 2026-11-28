"""HRIS persistence: the only file besides adapters and seed that runs SQL for these tables.

``autoflush`` is off in this app, so every write flushes before the next read.
"""

from __future__ import annotations

from collections.abc import Iterable

from sqlalchemy import func, select
from sqlalchemy.orm import Session, defer

from app.modules.core_hr.hris.domain import EMPLOYEE_NUMBER_PREFIX
from app.modules.core_hr.hris.models import (
    HrContract,
    HrDocument,
    HrJobHistory,
    HrQualification,
)
from app.modules.core_hr.models import HrDepartment, HrEmployee


class HrisRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    # --- employees ---
    def employee(self, employee_id: int) -> HrEmployee | None:
        return self._db.get(HrEmployee, employee_id)

    def employee_by_email(self, email: str) -> HrEmployee | None:
        return self._db.execute(
            select(HrEmployee).where(func.lower(HrEmployee.work_email) == email.lower())
        ).scalar_one_or_none()

    def department(self, department_id: int) -> HrDepartment | None:
        return self._db.get(HrDepartment, department_id)

    def department_name(self, department_id: int) -> str:
        return self._db.execute(
            select(HrDepartment.name).where(HrDepartment.id == department_id)
        ).scalar_one()

    def names(self, employee_ids: Iterable[int]) -> dict[int, str]:
        ids = set(employee_ids)
        if not ids:
            return {}
        rows = self._db.execute(
            select(HrEmployee.id, HrEmployee.first_name, HrEmployee.last_name).where(
                HrEmployee.id.in_(ids)
            )
        )
        return {i: f"{f} {last}" for i, f, last in rows}

    def department_names(self) -> dict[int, str]:
        return dict(self._db.execute(select(HrDepartment.id, HrDepartment.name)).all())

    def manager_of(self, employee_id: int) -> int | None:
        return self._db.execute(
            select(HrEmployee.manager_id).where(HrEmployee.id == employee_id)
        ).scalar_one_or_none()

    def next_employee_number(self) -> str:
        top = self._db.execute(
            select(func.max(HrEmployee.employee_number)).where(
                HrEmployee.employee_number.like(f"{EMPLOYEE_NUMBER_PREFIX}%")
            )
        ).scalar_one()
        last = int(top[len(EMPLOYEE_NUMBER_PREFIX) :]) if top else 10000
        return f"{EMPLOYEE_NUMBER_PREFIX}{last + 1}"

    def add_employee(self, employee: HrEmployee) -> HrEmployee:
        self._db.add(employee)
        self._db.flush()
        return employee

    def active_reports(self, manager_id: int) -> list[HrEmployee]:
        return list(
            self._db.execute(
                select(HrEmployee)
                .where(HrEmployee.manager_id == manager_id, HrEmployee.status != "terminated")
                .order_by(HrEmployee.id)
            ).scalars()
        )

    def flush(self) -> None:
        self._db.flush()

    # --- contracts ---
    def active_contract(self, employee_id: int) -> HrContract | None:
        return self._db.execute(
            select(HrContract).where(
                HrContract.employee_id == employee_id, HrContract.status == "active"
            )
        ).scalar_one_or_none()

    def add_contract(self, contract: HrContract) -> HrContract:
        self._db.add(contract)
        self._db.flush()
        return contract

    def contracts(self, employee_id: int) -> list[HrContract]:
        return list(
            self._db.execute(
                select(HrContract)
                .where(HrContract.employee_id == employee_id)
                .order_by(HrContract.start_date.desc(), HrContract.id.desc())
            ).scalars()
        )

    # --- job history (append only) ---
    def add_history(self, row: HrJobHistory) -> HrJobHistory:
        self._db.add(row)
        self._db.flush()
        return row

    def history(self, employee_id: int) -> list[HrJobHistory]:
        return list(
            self._db.execute(
                select(HrJobHistory)
                .where(HrJobHistory.employee_id == employee_id)
                .order_by(HrJobHistory.effective_date.desc(), HrJobHistory.id.desc())
            ).scalars()
        )

    # --- qualifications ---
    def add_qualification(self, q: HrQualification) -> HrQualification:
        self._db.add(q)
        self._db.flush()
        return q

    def qualifications(self, employee_id: int) -> list[HrQualification]:
        return list(
            self._db.execute(
                select(HrQualification)
                .where(HrQualification.employee_id == employee_id)
                .order_by(HrQualification.awarded_on.desc(), HrQualification.id.desc())
            ).scalars()
        )

    def qualification(self, employee_id: int, qualification_id: int) -> HrQualification | None:
        return self._db.execute(
            select(HrQualification).where(
                HrQualification.id == qualification_id, HrQualification.employee_id == employee_id
            )
        ).scalar_one_or_none()

    def delete_qualification(self, q: HrQualification) -> None:
        self._db.delete(q)
        self._db.flush()

    # --- documents ---
    def add_document(self, doc: HrDocument) -> HrDocument:
        self._db.add(doc)
        self._db.flush()
        return doc

    def documents(self, employee_id: int, visibilities: Iterable[str]) -> list[HrDocument]:
        """Metadata only: the ``content`` column is deferred and never loaded for lists."""
        return list(
            self._db.execute(
                select(HrDocument)
                .options(defer(HrDocument.content))
                .where(
                    HrDocument.employee_id == employee_id,
                    HrDocument.deleted_at.is_(None),
                    HrDocument.visibility.in_(set(visibilities)),
                )
                .order_by(HrDocument.uploaded_at.desc(), HrDocument.id.desc())
            ).scalars()
        )

    def document_usage(self, employee_id: int) -> tuple[int, int]:
        """(files, bytes) the employee keeps, every visibility, deleted files excluded."""
        count, size = self._db.execute(
            select(
                func.count(HrDocument.id), func.coalesce(func.sum(HrDocument.size_bytes), 0)
            ).where(HrDocument.employee_id == employee_id, HrDocument.deleted_at.is_(None))
        ).one()
        return int(count), int(size)

    def document(self, employee_id: int, document_id: int) -> HrDocument | None:
        return self._db.execute(
            select(HrDocument).where(
                HrDocument.id == document_id,
                HrDocument.employee_id == employee_id,
                HrDocument.deleted_at.is_(None),
            )
        ).scalar_one_or_none()

    def document_meta(self, employee_id: int, document_id: int) -> HrDocument | None:
        return self._db.execute(
            select(HrDocument)
            .options(defer(HrDocument.content))
            .where(
                HrDocument.id == document_id,
                HrDocument.employee_id == employee_id,
                HrDocument.deleted_at.is_(None),
            )
        ).scalar_one_or_none()
