"""SQL adapters for the HRIS ports (MODULE1_PLAN.md section 8, MODULE3_PLAN.md section 8.2).

Wired in ``app/container.py``. Ports carry no authorization: the calling module applies its
own policy. ``EmployeeLifecycle`` runs the same service code as the HTTP endpoints, so a
hire or a termination from another module writes the same audit events.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.clock import Clock, SystemClock
from app.core.exceptions import NotFound
from app.modules.core_hr.adapters import SqlCoreHRDirectory
from app.modules.core_hr.hris import domain as rules
from app.modules.core_hr.hris.models import HrJobHistory, HrQualification
from app.modules.core_hr.hris.repository import HrisRepository
from app.modules.core_hr.hris.service import Actor, HireInput, HrisService
from app.modules.core_hr.models import HrCompensation, HrEmployee
from app.modules.core_hr.ports import (
    AGE_BANDS,
    EmployeeDTO,
    EmployeeFactDTO,
    EmploymentSpellDTO,
    HireCommand,
    JobEventDTO,
    JobMoveCommand,
    QualificationDTO,
)
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory, SqlAccountAdmin


class SqlEmployeeLifecycle:
    def __init__(self, db: Session, clock: Clock | None = None) -> None:
        self._db = db
        self._clock = clock or SystemClock()

    def _service(self) -> HrisService:
        return HrisService(
            HrisRepository(self._db),
            SqlCoreHRDirectory(self._db),
            AuditService(self._db, self._clock),
            self._clock,
            RequestMeta(),
            accounts=SqlAccountAdmin(self._db, self._clock),
        )

    def _actor(self, user_id: int) -> Actor:
        account = AccountDirectory(self._db).by_ids([user_id]).get(user_id)
        return Actor(user_id, account.display_name if account else "system")

    def hire(self, cmd: HireCommand, *, actor_user_id: int) -> EmployeeDTO:
        # The port has no personal fields, so birth date, phone and city are placeholders
        # that HR completes in the employee file.
        data = HireInput(
            first_name=cmd.first_name,
            last_name=cmd.last_name,
            work_email=cmd.work_email,
            job_title=cmd.job_title,
            department_id=cmd.department_id,
            manager_id=cmd.manager_id,
            position_id=cmd.position_id,
            location=cmd.location,
            employment_type=cmd.employment_type,
            contract_type=cmd.contract_type,
            start_date=cmd.start_date,
            end_date=cmd.end_date,
            birth_date=rules.PLACEHOLDER_BIRTH_DATE,
            phone="",
            home_city="",
        )
        emp = self._service().hire_for(self._actor(actor_user_id), data)
        dto = SqlCoreHRDirectory(self._db).get(emp.id)
        assert dto is not None  # the row was flushed by hire_for
        return dto

    def terminate(self, employee_id: int, on: date, reason: str, *, actor_user_id: int) -> None:
        emp = HrisRepository(self._db).employee(employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        self._service().terminate_for(self._actor(actor_user_id), emp, on, reason)


class SqlJobMoves(SqlEmployeeLifecycle):
    """``JobMoves`` port: an internal move from Module 2 through the HRIS service rules.

    Shares the service and actor wiring of ``SqlEmployeeLifecycle``, so the move writes the
    same job-history rows and audit event as an HR edit of the employee file.
    """

    def apply(self, cmd: JobMoveCommand, *, actor_user_id: int) -> list[str]:
        emp = HrisRepository(self._db).employee(cmd.employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        return self._service().move_for(
            self._actor(actor_user_id),
            emp,
            {
                "job_title": cmd.job_title,
                "department_id": cmd.department_id,
                "manager_id": cmd.manager_id,
            },
            position_id=cmd.position_id,
            promotion=cmd.promotion,
            effective=cmd.effective_date,
            note=cmd.note,
        )


class SqlQualificationDirectory:
    def __init__(self, db: Session) -> None:
        self._db = db

    def qualifications(self, employee_id: int) -> list[QualificationDTO]:
        rows = self._db.execute(
            select(HrQualification)
            .where(HrQualification.employee_id == employee_id)
            .order_by(HrQualification.awarded_on.desc(), HrQualification.id.desc())
        ).scalars()
        return [
            QualificationDTO(q.employee_id, q.kind, q.title, q.awarded_on, q.expires_on)
            for q in rows
        ]


class SqlWorkforceFacts:
    def __init__(self, db: Session) -> None:
        self._db = db

    def employees_as_of(self, as_of: date) -> list[EmployeeFactDTO]:
        """Everyone employed on ``as_of``. Department and position come from job history."""
        rows = self._db.execute(
            select(HrEmployee, HrCompensation.pay_grade)
            .select_from(HrEmployee)
            .outerjoin(HrCompensation, HrCompensation.employee_id == HrEmployee.id)
            .where(
                HrEmployee.hire_date <= as_of,
                or_(HrEmployee.termination_date.is_(None), HrEmployee.termination_date > as_of),
            )
            .order_by(HrEmployee.id)
        ).all()
        latest: dict[int, tuple[int, int | None]] = {}
        history = self._db.execute(
            select(HrJobHistory.employee_id, HrJobHistory.department_id, HrJobHistory.position_id)
            .where(HrJobHistory.effective_date <= as_of)
            .order_by(HrJobHistory.effective_date, HrJobHistory.id)
        )
        for employee_id, department_id, position_id in history:
            latest[employee_id] = (department_id, position_id)
        facts = []
        for e, pay_grade in rows:
            department_id, position_id = latest.get(e.id, (e.department_id, e.position_id))
            facts.append(
                EmployeeFactDTO(
                    employee_id=e.id,
                    department_id=department_id,
                    position_id=position_id,
                    pay_grade=pay_grade,
                    employment_type=e.employment_type,
                    hire_date=e.hire_date,
                    termination_date=e.termination_date,
                    status="active",  # employed on the as-of date by the filter above
                )
            )
        return facts

    def job_events(self, start: date, end: date) -> list[JobEventDTO]:
        rows = self._db.execute(
            select(HrJobHistory)
            .where(HrJobHistory.effective_date >= start, HrJobHistory.effective_date <= end)
            .order_by(HrJobHistory.effective_date, HrJobHistory.id)
        ).scalars()
        return [
            JobEventDTO(r.employee_id, r.effective_date, r.change_type, r.department_id)
            for r in rows
        ]


MAX_PLAUSIBLE_AGE = 100


def age_band(born: date | None, on: date) -> str | None:
    """The band of a person born on ``born``, as of ``on``. ``None`` when there is no usable
    birth date: missing, the 1900-01-01 placeholder a hire from Module 2 starts with, in the
    future, or older than 100."""
    if born is None or born == rules.PLACEHOLDER_BIRTH_DATE or born > on:
        return None
    years = on.year - born.year - ((on.month, on.day) < (born.month, born.day))
    if years > MAX_PLAUSIBLE_AGE:
        return None
    if years < 30:
        return AGE_BANDS[0]
    return AGE_BANDS[1] if years < 45 else AGE_BANDS[2]


class SqlEmploymentHistory:
    """One spell per employment. A transfer does not split it (plan: "one spell is fine")."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def spells(self, *, start: date, end: date) -> list[EmploymentSpellDTO]:
        # Plain columns, not ORM objects: this runs for every analytics read (QA-PERF-008).
        rows = self._db.execute(
            select(
                HrEmployee.id,
                HrEmployee.department_id,
                HrEmployee.manager_id,
                HrEmployee.hire_date,
                HrEmployee.termination_date,
                HrEmployee.employment_type,
                HrCompensation.pay_grade,
            )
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
        for emp_id, dept_id, row_manager, hired, ended, emp_type, pay_grade in rows:
            manager_id, kind = (row_manager, None)
            if ended is not None:
                manager_id, kind = exits.get(emp_id, (row_manager, None))
            spells.append(
                EmploymentSpellDTO(
                    employee_id=emp_id,
                    department_id=dept_id,
                    manager_id=manager_id,
                    hire_date=hired,
                    termination_date=ended,
                    termination_type=kind,
                    fte=rules.fte_of(emp_type),
                    pay_grade=pay_grade or "",
                )
            )
        return spells

    def age_bands(self, *, as_of: date) -> dict[int, str]:
        out: dict[int, str] = {}
        for employee_id, born, left in self._db.execute(
            select(HrEmployee.id, HrEmployee.birth_date, HrEmployee.termination_date)
        ):
            band = age_band(born, min(as_of, left) if left is not None else as_of)
            if band is not None:
                out[employee_id] = band
        return out


class SqlJobChangeRecorder:
    """Writes the job-history rows for changes made in the org slice (``JobChangeRecorder``).

    A department transfer through a position and a new manager land in ``hr_job_history``
    through the same repository the HRIS screens read, so the employee file shows them.
    """

    def __init__(self, db: Session, clock: Clock | None = None) -> None:
        self._db = db
        self._clock = clock or SystemClock()

    def record(
        self,
        *,
        employee_id: int,
        change_type: str,
        effective_date: date,
        department_id: int,
        manager_id: int | None,
        position_id: int | None,
        actor_user_id: int,
    ) -> None:
        repo = HrisRepository(self._db)
        emp = repo.employee(employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        repo.add_history(
            HrJobHistory(
                employee_id=employee_id,
                effective_date=effective_date,
                change_type=change_type,
                job_title=emp.job_title,
                department_id=department_id,
                manager_id=manager_id,
                position_id=position_id,
                note=None,
                termination_type=None,
                source="user",
                recorded_by_user_id=actor_user_id,
                recorded_at=self._clock.now(),
            )
        )
