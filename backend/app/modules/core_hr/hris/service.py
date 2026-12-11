"""HRIS application service (MODULE1_PLAN.md section 3.1).

The HTTP layer checks the coarse permission with ``require(...)``. This service applies the
resource rule (self, line manager, HR) and writes the audit trail. Audit details hold field
names only, never values. ``hire_for`` and ``terminate_for`` run the same code for the
``EmployeeLifecycle`` port, so both entry points write the same events.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.core.clock import Clock
from app.core.exceptions import Conflict, NotFound
from app.modules.core_hr import events
from app.modules.core_hr import policy as directory_policy
from app.modules.core_hr.hris import domain as rules
from app.modules.core_hr.hris.models import (
    HrContract,
    HrDocument,
    HrJobHistory,
    HrQualification,
)
from app.modules.core_hr.hris.repository import HrisRepository
from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.ports import CoreHRDirectory
from app.modules.core_hr.service import AccessDeniedAudited
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountActor, AccountAdmin
from app.platform.identity.permissions import Permission, Principal


@dataclass(frozen=True)
class Actor:
    """Who acts, for the audit trail. A port call has a user id and a label only."""

    user_id: int | None
    label: str

    @classmethod
    def of(cls, p: Principal) -> Actor:
        return cls(p.user_id, p.email)


@dataclass(frozen=True)
class HireInput:
    first_name: str
    last_name: str
    work_email: str
    job_title: str
    department_id: int
    manager_id: int | None
    position_id: int | None
    location: str
    employment_type: str
    contract_type: str
    start_date: date
    end_date: date | None
    birth_date: date
    phone: str
    home_city: str
    weekly_hours: Decimal | None = None
    probation_end: date | None = None


@dataclass(frozen=True)
class ContractInput:
    contract_type: str
    start_date: date
    end_date: date | None
    weekly_hours: Decimal
    probation_end: date | None


@dataclass(frozen=True)
class QualificationInput:
    kind: str
    title: str
    issuer: str
    awarded_on: date
    expires_on: date | None


@dataclass(frozen=True)
class EmployeeFile:
    id: int
    first_name: str
    last_name: str
    job_title: str
    department_id: int
    department_name: str
    work_email: str
    location: str
    manager_id: int | None
    status: str
    view: str
    relationship: str
    # Full view (self, line manager, HR)
    employee_number: str | None = None
    hire_date: date | None = None
    employment_type: str | None = None
    birth_date: date | None = None
    phone: str | None = None
    home_city: str | None = None
    position_id: int | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    # HR only
    termination_date: date | None = None
    termination_reason: str | None = None
    termination_type: str | None = None


@dataclass(frozen=True)
class ContractView:
    id: int
    contract_type: str
    start_date: date
    end_date: date | None
    weekly_hours: Decimal
    probation_end: date | None
    status: str


@dataclass(frozen=True)
class HistoryView:
    id: int
    effective_date: date
    change_type: str
    job_title: str
    department_id: int
    department_name: str
    manager_id: int | None
    manager_name: str | None
    note: str | None  # HR only
    termination_type: str | None  # HR only


@dataclass(frozen=True)
class QualificationView:
    id: int
    kind: str
    title: str
    issuer: str
    awarded_on: date
    expires_on: date | None


@dataclass(frozen=True)
class DocumentView:
    id: int
    category: str
    title: str
    filename: str
    content_type: str
    size_bytes: int
    sha256: str
    visibility: str
    uploaded_at: datetime


@dataclass(frozen=True)
class DocumentContent:
    filename: str
    content_type: str
    content: bytes


def _contract_view(c: HrContract) -> ContractView:
    return ContractView(
        c.id, c.contract_type, c.start_date, c.end_date, c.weekly_hours, c.probation_end, c.status
    )


def _document_view(d: HrDocument) -> DocumentView:
    return DocumentView(
        d.id,
        d.category,
        d.title,
        d.filename,
        d.content_type,
        d.size_bytes,
        d.sha256,
        d.visibility,
        d.uploaded_at,
    )


class HrisService:
    def __init__(
        self,
        repo: HrisRepository,
        directory: CoreHRDirectory,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
        *,
        accounts: AccountAdmin,
    ) -> None:
        self._repo = repo
        self._directory = directory
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._accounts = accounts

    # --- shared helpers ---------------------------------------------------------------

    def _today(self) -> date:
        return self._clock.now().date()

    def _team(self, p: Principal) -> frozenset[int]:
        if p.employee_id is None or not p.has(Permission.EMPLOYEE_READ_TEAM):
            return frozenset()
        return self._directory.reports_of(p.employee_id)

    def _deny(self, p: Principal, target: str, reason: str) -> AccessDeniedAudited:
        self._audit.record(
            AuditEventType.ACCESS_DENIED,
            AuditOutcome.DENIED,
            actor_user_id=p.user_id,
            actor_label=p.email,
            target=target,
            meta=self._meta,
            details={"reason": reason},
        )
        return AccessDeniedAudited("You do not have access to this resource.")

    def _event(
        self, actor: Actor, event: str, target: str, details: dict[str, Any] | None = None
    ) -> None:
        self._audit.record(
            event,
            AuditOutcome.SUCCESS,
            actor_user_id=actor.user_id,
            actor_label=actor.label,
            target=target,
            meta=self._meta,
            details=details or {},
        )

    def _employee(self, employee_id: int) -> HrEmployee:
        emp = self._repo.employee(employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        return emp

    def _guard_write(self, p: Principal, employee_id: int, what: str) -> HrEmployee:
        emp = self._employee(employee_id)
        reason = rules.write_denial(p, employee_id)
        if reason:
            raise self._deny(p, f"employee:{employee_id}:{what}", reason)
        return emp

    def _guard_read(
        self, p: Principal, employee_id: int, what: str, *, team_may_read: bool
    ) -> HrEmployee:
        emp = self._employee(employee_id)
        team = self._team(p) if team_may_read else frozenset()
        reason = rules.read_denial(p, employee_id, team, team_may_read=team_may_read)
        if reason:
            raise self._deny(p, f"employee:{employee_id}:{what}", reason)
        return emp

    def _check_department(self, department_id: int) -> None:
        if self._repo.department(department_id) is None:
            raise rules.InvalidInput(
                "Department not found.", code="department_not_found", field="department_id"
            )

    def _check_manager(self, employee_id: int | None, manager_id: int | None) -> None:
        if manager_id is None:
            return
        manager = self._repo.employee(manager_id)
        if manager is None:
            raise rules.InvalidInput(
                "Manager not found.", code="manager_not_found", field="manager_id"
            )
        if manager.status == "terminated":
            raise rules.InvalidInput(
                "The manager has left the company.", code="manager_inactive", field="manager_id"
            )
        if employee_id is not None and rules.creates_manager_cycle(
            employee_id, manager_id, self._repo.manager_of
        ):
            raise rules.InvalidInput(
                "That manager would create a reporting loop.",
                code="manager_cycle",
                field="manager_id",
            )

    def _history_row(
        self,
        actor: Actor,
        emp: HrEmployee,
        change_type: str,
        effective: date,
        *,
        manager_id: int | None,
        note: str | None = None,
        termination_type: str | None = None,
    ) -> None:
        self._repo.add_history(
            HrJobHistory(
                employee_id=emp.id,
                effective_date=effective,
                change_type=change_type,
                job_title=emp.job_title,
                department_id=emp.department_id,
                manager_id=manager_id,
                position_id=emp.position_id,
                note=note,
                termination_type=termination_type,
                source="user",
                recorded_by_user_id=actor.user_id,
                recorded_at=self._clock.now(),
            )
        )

    # --- employee file ----------------------------------------------------------------

    def employee_file(self, p: Principal, employee_id: int) -> EmployeeFile:
        emp = self._employee(employee_id)
        team = self._team(p)
        view = directory_policy.profile_view(p, employee_id, team)
        rel = directory_policy.relationship(p, employee_id, team)
        base = EmployeeFile(
            id=emp.id,
            first_name=emp.first_name,
            last_name=emp.last_name,
            job_title=emp.job_title,
            department_id=emp.department_id,
            department_name=self._repo.department_name(emp.department_id),
            work_email=emp.work_email,
            location=emp.location,
            manager_id=emp.manager_id,
            status=emp.status,
            view=view.value,
            relationship=rel,
        )
        if view is directory_policy.ProfileView.FULL:
            base = replace(
                base,
                employee_number=emp.employee_number,
                hire_date=emp.hire_date,
                employment_type=emp.employment_type,
                birth_date=emp.birth_date,
                phone=emp.phone,
                home_city=emp.home_city,
                position_id=emp.position_id,
                emergency_contact_name=emp.emergency_contact_name,
                emergency_contact_phone=emp.emergency_contact_phone,
            )
        if rules.is_hr(p) and emp.status == "terminated":
            base = replace(
                base,
                termination_date=emp.termination_date,
                termination_reason=emp.termination_reason,
                termination_type=rules.TERMINATION_REASONS.get(emp.termination_reason or ""),
            )
        return base

    # --- hire -------------------------------------------------------------------------

    def hire(self, p: Principal, data: HireInput) -> EmployeeFile:
        emp = self.hire_for(Actor.of(p), data)
        return self.employee_file(p, emp.id)

    def hire_for(self, actor: Actor, data: HireInput) -> HrEmployee:
        if data.employment_type not in rules.EMPLOYMENT_TYPES:
            raise rules.InvalidInput("Unknown employment type.", field="employment_type")
        hours = data.weekly_hours or rules.DEFAULT_WEEKLY_HOURS[data.employment_type]
        rules.validate_contract(
            data.contract_type, data.start_date, data.end_date, hours, data.probation_end
        )
        self._check_department(data.department_id)
        self._check_manager(None, data.manager_id)
        email = data.work_email.strip().lower()
        if self._repo.employee_by_email(email) is not None:
            raise Conflict("That work e-mail is already in use.", code="email_taken")
        emp = HrEmployee(
            employee_number=self._repo.next_employee_number(),
            first_name=data.first_name.strip(),
            last_name=data.last_name.strip(),
            work_email=email,
            job_title=data.job_title.strip(),
            department_id=data.department_id,
            manager_id=data.manager_id,
            location=data.location.strip(),
            hire_date=data.start_date,
            employment_type=data.employment_type,
            birth_date=data.birth_date,
            phone=data.phone,
            home_city=data.home_city,
            status="active",
            position_id=data.position_id,
        )
        try:
            self._repo.add_employee(emp)
        except IntegrityError:
            raise Conflict("The employee could not be created. Try again.") from None
        self._repo.add_contract(
            HrContract(
                employee_id=emp.id,
                contract_type=data.contract_type,
                start_date=data.start_date,
                end_date=data.end_date,
                weekly_hours=hours,
                probation_end=data.probation_end,
                status="active",
                created_by_user_id=actor.user_id,
                created_at=self._clock.now(),
            )
        )
        self._history_row(actor, emp, "hire", data.start_date, manager_id=emp.manager_id)
        self._event(actor, events.EMPLOYEE_HIRED, f"employee:{emp.id}")
        return emp

    # --- update -----------------------------------------------------------------------

    def update(
        self,
        p: Principal,
        employee_id: int,
        fields: dict[str, Any],
        *,
        promotion: bool = False,
        effective_date: date | None = None,
        note: str | None = None,
    ) -> EmployeeFile:
        emp = self._guard_write(p, employee_id, "update")
        rules.ensure_active(emp.status)
        unknown = set(fields) - rules.EDITABLE_FIELDS
        if unknown:
            raise rules.InvalidInput("This field cannot be edited here.", field=sorted(unknown)[0])
        if "employment_type" in fields and fields["employment_type"] not in rules.EMPLOYMENT_TYPES:
            raise rules.InvalidInput("Unknown employment type.", field="employment_type")
        if "department_id" in fields:
            self._check_department(fields["department_id"])
        if "manager_id" in fields:
            self._check_manager(employee_id, fields["manager_id"])
        before = {name: getattr(emp, name) for name in fields}
        changed = rules.changed_fields(before, fields)
        if promotion and "job_title" not in changed:
            raise rules.InvalidInput(
                "A promotion needs a new job title.", field="job_title", code="promotion_no_title"
            )
        if not changed:
            return self.employee_file(p, employee_id)
        job_types = rules.job_change_types(changed, promotion=promotion)
        effective = effective_date or self._today()
        if job_types:
            rules.validate_effective_date(effective, emp.hire_date, self._today())
        for name in changed:
            setattr(emp, name, fields[name])
        self._repo.flush()
        for change_type in job_types:
            self._history_row(
                Actor.of(p), emp, change_type, effective, manager_id=emp.manager_id, note=note
            )
        self._event(Actor.of(p), events.EMPLOYEE_UPDATED, f"employee:{emp.id}", {"fields": changed})
        return self.employee_file(p, employee_id)

    def move_for(
        self,
        actor: Actor,
        emp: HrEmployee,
        fields: dict[str, Any],
        *,
        position_id: int | None,
        promotion: bool,
        effective: date,
        note: str | None,
    ) -> list[str]:
        """An internal move from Module 2 (``JobMoves`` port). Same rules as ``update``.

        ``fields`` holds job_title, department_id and manager_id. A new position is set when
        one is given or the department changes. Returns the job-history types written.
        """
        rules.ensure_active(emp.status)
        self._check_department(fields["department_id"])
        self._check_manager(emp.id, fields["manager_id"])
        rules.validate_effective_date(effective, emp.hire_date, self._today())
        changed = rules.changed_fields({name: getattr(emp, name) for name in fields}, fields)
        job_types = rules.job_change_types(changed, promotion=promotion)
        for name in changed:
            setattr(emp, name, fields[name])
        if (position_id is not None or "department_id" in changed) and (
            emp.position_id != position_id
        ):
            emp.position_id = position_id
            changed.append("position_id")
        if not changed:
            return []
        self._repo.flush()
        for change_type in job_types:
            self._history_row(
                actor, emp, change_type, effective, manager_id=emp.manager_id, note=note
            )
        self._event(actor, events.EMPLOYEE_UPDATED, f"employee:{emp.id}", {"fields": changed})
        return job_types

    # --- terminate --------------------------------------------------------------------

    def terminate(
        self, p: Principal, employee_id: int, on: date, reason: str, note: str | None
    ) -> EmployeeFile:
        emp = self._guard_write(p, employee_id, "terminate")
        self.terminate_for(Actor.of(p), emp, on, reason, note)
        return self.employee_file(p, employee_id)

    def terminate_for(
        self, actor: Actor, emp: HrEmployee, on: date, reason: str, note: str | None = None
    ) -> None:
        if emp.status == "terminated":
            raise Conflict("This employee has already been terminated.", code="already_terminated")
        kind = rules.termination_type(reason)
        rules.validate_termination(emp.hire_date, on)
        if on > self._today():
            raise rules.InvalidInput(
                "The termination date is in the future.", field="termination_date"
            )
        # People who reported to the leaver move up one level, so no line points at a leaver.
        for report in self._repo.active_reports(emp.id):
            report.manager_id = emp.manager_id
            self._repo.flush()
            self._history_row(
                actor, report, "manager_change", on, manager_id=emp.manager_id, note=None
            )
        self._history_row(
            actor,
            emp,
            "termination",
            on,
            manager_id=emp.manager_id,
            note=note,
            termination_type=kind,
        )
        emp.status = "terminated"
        emp.termination_date = on
        emp.termination_reason = reason
        emp.manager_id = None
        contract = self._repo.active_contract(emp.id)
        if contract is not None:
            contract.status = "ended"
            if contract.end_date is None or contract.end_date > on:
                contract.end_date = max(on, contract.start_date)
        self._repo.flush()
        self._event(
            actor,
            events.EMPLOYEE_TERMINATED,
            f"employee:{emp.id}",
            {"fields": ["status", "termination_date", "termination_reason"]},
        )
        # The leaver's PeopleOS sign-in closes in the same transaction and every open session
        # is revoked. The account port refuses the last active admin (409 last_admin), which
        # rolls the termination back. Other systems (e-mail, VPN, ...) stay task records.
        account = self._accounts.account_of_employee(emp.id)
        if account is not None:
            self._accounts.set_active(
                account.user_id,
                False,
                actor=AccountActor(actor.user_id, actor.label),
                meta=self._meta,
            )

    # --- contracts --------------------------------------------------------------------

    def contracts(self, p: Principal, employee_id: int) -> list[ContractView]:
        self._guard_read(p, employee_id, "contracts", team_may_read=False)
        if p.employee_id != employee_id:
            self._audit.record(
                AuditEventType.SENSITIVE_READ,
                AuditOutcome.SUCCESS,
                actor_user_id=p.user_id,
                actor_label=p.email,
                target=f"employee:{employee_id}:contracts",
                meta=self._meta,
            )
        return [_contract_view(c) for c in self._repo.contracts(employee_id)]

    def add_contract(self, p: Principal, employee_id: int, data: ContractInput) -> ContractView:
        emp = self._guard_write(p, employee_id, "contracts")
        rules.ensure_active(emp.status)
        rules.validate_contract(
            data.contract_type,
            data.start_date,
            data.end_date,
            data.weekly_hours,
            data.probation_end,
        )
        if data.start_date < emp.hire_date:
            raise rules.InvalidInput(
                "The contract starts before the hire date.", field="start_date"
            )
        current = self._repo.active_contract(employee_id)
        if current is not None:
            if data.start_date <= current.start_date:
                raise rules.InvalidInput(
                    "The new contract must start after the current one.", field="start_date"
                )
            current.status = "ended"
            if current.end_date is None or current.end_date >= data.start_date:
                current.end_date = data.start_date - timedelta(days=1)
            self._repo.flush()  # the partial unique index must see the old row ended first
        created = self._repo.add_contract(
            HrContract(
                employee_id=employee_id,
                contract_type=data.contract_type,
                start_date=data.start_date,
                end_date=data.end_date,
                weekly_hours=data.weekly_hours,
                probation_end=data.probation_end,
                status="active",
                created_by_user_id=p.user_id,
                created_at=self._clock.now(),
            )
        )
        self._event(Actor.of(p), events.CONTRACT_CREATED, f"employee:{employee_id}")
        return _contract_view(created)

    # --- job history ------------------------------------------------------------------

    def job_history(self, p: Principal, employee_id: int) -> list[HistoryView]:
        self._guard_read(p, employee_id, "job-history", team_may_read=True)
        rows = self._repo.history(employee_id)
        depts = self._repo.department_names()
        names = self._repo.names({r.manager_id for r in rows if r.manager_id is not None})
        hr = rules.is_hr(p)
        return [
            HistoryView(
                id=r.id,
                effective_date=r.effective_date,
                change_type=r.change_type,
                job_title=r.job_title,
                department_id=r.department_id,
                department_name=depts.get(r.department_id, ""),
                manager_id=r.manager_id,
                manager_name=names.get(r.manager_id) if r.manager_id is not None else None,
                note=r.note if hr else None,
                termination_type=r.termination_type if hr else None,
            )
            for r in rows
        ]

    # --- qualifications ---------------------------------------------------------------

    def qualifications(self, p: Principal, employee_id: int) -> list[QualificationView]:
        self._guard_read(p, employee_id, "qualifications", team_may_read=True)
        return [
            QualificationView(q.id, q.kind, q.title, q.issuer, q.awarded_on, q.expires_on)
            for q in self._repo.qualifications(employee_id)
        ]

    def add_qualification(
        self, p: Principal, employee_id: int, data: QualificationInput
    ) -> QualificationView:
        emp = self._employee(employee_id)
        rules.ensure_active(emp.status)
        rules.validate_qualification(data.kind, data.awarded_on, data.expires_on, self._today())
        q = self._repo.add_qualification(
            HrQualification(
                employee_id=employee_id,
                kind=data.kind,
                title=data.title.strip(),
                issuer=data.issuer.strip(),
                awarded_on=data.awarded_on,
                expires_on=data.expires_on,
            )
        )
        self._event(Actor.of(p), events.QUALIFICATION_ADDED, f"employee:{employee_id}")
        return QualificationView(q.id, q.kind, q.title, q.issuer, q.awarded_on, q.expires_on)

    def remove_qualification(self, p: Principal, employee_id: int, qualification_id: int) -> None:
        emp = self._employee(employee_id)
        rules.ensure_active(emp.status)
        q = self._repo.qualification(employee_id, qualification_id)
        if q is None:
            raise NotFound("Qualification not found.")
        self._repo.delete_qualification(q)
        self._event(Actor.of(p), events.QUALIFICATION_REMOVED, f"employee:{employee_id}")

    # --- documents (metadata and bytes; the file store is the database, 2 MB cap) -----

    def documents(self, p: Principal, employee_id: int) -> list[DocumentView]:
        self._employee(employee_id)
        visible = rules.visible_visibilities(p, employee_id)
        if not visible:
            raise self._deny(p, f"employee:{employee_id}:documents", "not_self_or_hr")
        return [_document_view(d) for d in self._repo.documents(employee_id, visible)]

    def upload_document(
        self,
        p: Principal,
        employee_id: int,
        *,
        category: str,
        title: str,
        visibility: str,
        filename: str | None,
        data: bytes,
    ) -> DocumentView:
        self._employee(employee_id)
        if category not in rules.DOCUMENT_CATEGORIES:
            raise rules.InvalidInput("Unknown document category.", field="category")
        if visibility not in rules.DOCUMENT_VISIBILITY:
            raise rules.InvalidInput("Unknown visibility.", field="visibility")
        title = title.strip()
        if len(title) > rules.MAX_DOCUMENT_TITLE:
            raise rules.InvalidInput(
                f"The title can have at most {rules.MAX_DOCUMENT_TITLE} characters.",
                code="title_too_long",
                field="title",
            )
        if not data:
            raise rules.InvalidInput("The file is empty.", code="file_empty", field="file")
        if len(data) > rules.MAX_UPLOAD_BYTES:
            raise rules.PayloadTooLarge("The file is larger than 2 MB.")
        content_type = rules.sniff_file_type(data)
        if content_type is None:
            raise rules.InvalidInput(
                "Only PDF, PNG and JPEG files are accepted.", code="file_type", field="file"
            )
        files, used = self._repo.document_usage(employee_id)
        if (
            files >= rules.MAX_DOCUMENTS_PER_EMPLOYEE
            or used + len(data) > rules.MAX_DOCUMENT_BYTES_PER_EMPLOYEE
        ):
            raise rules.QuotaExceeded(
                "This employee has reached the limit of 25 files or 25 MB. Delete a file first."
            )
        doc = self._repo.add_document(
            HrDocument(
                employee_id=employee_id,
                category=category,
                title=title,
                filename=rules.safe_filename(filename, content_type),
                content_type=content_type,
                size_bytes=len(data),
                sha256=hashlib.sha256(data).hexdigest(),
                content=data,
                visibility=visibility,
                uploaded_by_user_id=p.user_id,
                uploaded_at=self._clock.now(),
            )
        )
        self._event(
            Actor.of(p),
            events.DOCUMENT_UPLOADED,
            f"employee:{employee_id}:document:{doc.id}",
            {"category": category},
        )
        return _document_view(doc)

    def download_document(
        self, p: Principal, employee_id: int, document_id: int
    ) -> DocumentContent:
        self._employee(employee_id)
        visible = rules.visible_visibilities(p, employee_id)
        if not visible:
            raise self._deny(p, f"employee:{employee_id}:documents", "not_self_or_hr")
        doc = self._repo.document(employee_id, document_id)
        # A document the caller may not see looks the same as a missing one.
        if doc is None or doc.visibility not in visible:
            raise NotFound("Document not found.")
        if p.employee_id != employee_id:
            self._event(
                Actor.of(p),
                events.DOCUMENT_DOWNLOADED,
                f"employee:{employee_id}:document:{document_id}",
            )
        return DocumentContent(doc.filename, doc.content_type, doc.content)

    def delete_document(self, p: Principal, employee_id: int, document_id: int) -> None:
        self._employee(employee_id)
        doc = self._repo.document_meta(employee_id, document_id)
        if doc is None:
            raise NotFound("Document not found.")
        doc.deleted_at = self._clock.now()
        self._repo.flush()
        self._event(
            Actor.of(p), events.DOCUMENT_DELETED, f"employee:{employee_id}:document:{document_id}"
        )
