"""Employee self-service: application service (no FastAPI imports).

ESS owns no tables. It reads and writes only through the HRIS, time and payroll services, so
their rules and audit events stay in one place. Every ``/hr/me`` call uses the employee id
of the signed-in user: there is no employee id in a path to tamper with. The team view
returns an allow-listed set of fields. Pay, birth date, phone, home city and absence kind
never reach a manager.

Module 4 holds leave requests and general requests. Core HR may not import it (architecture
test), so ESS offers shortcuts to those screens and the web app reads the open requests.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from app.core.clock import Clock, as_utc
from app.core.exceptions import Conflict, NotFound
from app.modules.core_hr import events
from app.modules.core_hr.attendance import domain as time_rules
from app.modules.core_hr.attendance.service import TimeService
from app.modules.core_hr.ess import domain as rules
from app.modules.core_hr.ess.models import HrProfileChange
from app.modules.core_hr.ess.repository import EssRepository
from app.modules.core_hr.hris import domain as hris_rules
from app.modules.core_hr.hris.repository import HrisRepository
from app.modules.core_hr.hris.service import DocumentContent, DocumentView, HrisService
from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.payroll import domain as payroll_rules
from app.modules.core_hr.payroll.models import HrBankChange
from app.modules.core_hr.payroll.service import PayrollService
from app.modules.core_hr.ports import CoreHRDirectory
from app.modules.core_hr.service import AccessDeniedAudited
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountActor, AccountAdmin
from app.platform.identity.permissions import Permission, Principal

PAY_NOTICE = "Fictional demo data. Pay figures are simplified and not legal payroll advice."


# --- Views returned to the API layer -------------------------------------------------


@dataclass(frozen=True)
class EssManagerView:
    id: int
    name: str
    job_title: str


@dataclass(frozen=True)
class EssProfileView:
    id: int
    employee_number: str
    first_name: str
    last_name: str
    job_title: str
    department_name: str
    location: str
    work_email: str
    hire_date: date
    employment_type: str
    phone: str
    home_city: str
    emergency_contact_name: str | None
    emergency_contact_phone: str | None
    status: str
    manager: EssManagerView | None


@dataclass(frozen=True)
class EssContractView:
    contract_type: str
    start_date: date
    end_date: date | None
    weekly_hours: Decimal
    probation_end: date | None


@dataclass(frozen=True)
class EssBalanceView:
    leave_type: str
    year: int
    entitled_days: Decimal
    used_days: Decimal
    remaining_days: Decimal


@dataclass(frozen=True)
class EssWeekView:
    week: str
    week_start: date
    week_end: date
    status: str  # none | draft | submitted | approved | rejected
    timesheet_id: int | None
    total_minutes: int
    overtime_minutes: int
    weekly_limit_minutes: int
    decision_note: str | None
    clocked_in: bool
    can_submit: bool


@dataclass(frozen=True)
class EssPayslipView:
    id: int
    period: str
    gross: Decimal
    net: Decimal


@dataclass(frozen=True)
class EssOpenItemView:
    kind: str  # bank_change | flex_request | timesheet
    label: str
    status: str
    since: datetime | None
    path: str


@dataclass(frozen=True)
class EssAlertView:
    kind: str
    severity: str
    subject: str
    due_date: date | None
    days_left: int | None
    path: str


@dataclass(frozen=True)
class EssShortcutView:
    key: str
    label: str
    path: str
    enabled: bool


@dataclass(frozen=True)
class EssMeView:
    profile: EssProfileView
    contract: EssContractView | None
    leave_balances: list[EssBalanceView]
    week: EssWeekView
    latest_payslip: EssPayslipView | None
    open_items: list[EssOpenItemView]
    alerts: list[EssAlertView]
    shortcuts: list[EssShortcutView]
    data_notice: str = PAY_NOTICE


@dataclass(frozen=True)
class EssBankChangeView:
    id: int
    iban_masked: str
    holder_name: str
    status: str
    requested_at: datetime
    decided_at: datetime | None
    note: str | None


@dataclass(frozen=True)
class EssBankAccountView:
    has_account: bool
    iban_masked: str | None
    holder_name: str | None
    updated_at: datetime | None
    pending_change: EssBankChangeView | None
    changes: list[EssBankChangeView]


@dataclass(frozen=True)
class EssProfileChangeView:
    id: int
    first_name: str | None  # proposed value; None when the field is not part of the request
    last_name: str | None
    work_email: str | None
    status: str
    requested_at: datetime
    decided_at: datetime | None
    note: str | None


@dataclass(frozen=True)
class EssProfileChangesView:
    pending_change: EssProfileChangeView | None
    changes: list[EssProfileChangeView]


@dataclass(frozen=True)
class EssProfileChangeQueueView:
    """HR's queue row: the proposal next to the current values."""

    change: EssProfileChangeView
    employee_id: int
    employee_number: str
    current_first_name: str
    current_last_name: str
    current_work_email: str


@dataclass(frozen=True)
class EssDocumentView:
    id: int
    category: str
    title: str
    filename: str
    content_type: str
    size_bytes: int
    uploaded_at: datetime
    uploaded_by_me: bool
    can_delete: bool


@dataclass(frozen=True)
class EssTeamMemberView:
    id: int
    first_name: str
    last_name: str
    job_title: str
    department_name: str
    location: str
    work_email: str
    direct: bool
    annual_entitled_days: Decimal | None
    annual_remaining_days: Decimal | None
    week_status: str
    week_total_minutes: int
    pending_flex: int


@dataclass(frozen=True)
class EssTeamEventView:
    employee_id: int
    employee_name: str
    kind: str  # absent | leave | remote_days | compressed_week | reduced_hours
    start_date: date
    end_date: date | None
    days: Decimal | None


@dataclass(frozen=True)
class EssPendingTimesheetView:
    timesheet_id: int
    employee_id: int
    employee_name: str
    week: str
    total_minutes: int
    overtime_minutes: int


@dataclass(frozen=True)
class EssPendingFlexView:
    id: int
    employee_id: int
    employee_name: str
    kind: str
    weekdays: list[str]
    start_date: date
    end_date: date | None


@dataclass(frozen=True)
class EssTeamView:
    week: str
    week_start: date
    week_end: date
    window_start: date
    window_end: date
    members: list[EssTeamMemberView]
    calendar: list[EssTeamEventView]
    pending_timesheets: list[EssPendingTimesheetView]
    pending_flex: list[EssPendingFlexView]


# --- Mapping helpers ------------------------------------------------------------------

_ALERT_PATHS = {
    "qualification_expired": "/me/documents",
    "qualification_expiring": "/me/documents",
    "contract_ending": "/me",
    "probation_ending": "/me",
    "timesheet_rejected": "/time",
    "bank_change_pending": "/me/profile",
    "bank_change_rejected": "/me/profile",
}


def _name(e: HrEmployee) -> str:
    return f"{e.first_name} {e.last_name}"


def _bank_change_view(c: HrBankChange) -> EssBankChangeView:
    return EssBankChangeView(
        id=c.id,
        iban_masked=payroll_rules.mask_iban(c.iban),
        holder_name=c.holder_name,
        status=c.status,
        requested_at=as_utc(c.requested_at),
        decided_at=as_utc(c.decided_at) if c.decided_at else None,
        note=c.note,
    )


def _profile_change_view(c: HrProfileChange) -> EssProfileChangeView:
    return EssProfileChangeView(
        id=c.id,
        first_name=c.first_name,
        last_name=c.last_name,
        work_email=c.work_email,
        status=c.status,
        requested_at=as_utc(c.requested_at),
        decided_at=as_utc(c.decided_at) if c.decided_at else None,
        note=c.note,
    )


class EssService:
    def __init__(
        self,
        *,
        hris: HrisService,
        hris_repo: HrisRepository,
        time: TimeService,
        payroll: PayrollService,
        repo: EssRepository,
        directory: CoreHRDirectory,
        accounts: AccountAdmin,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
    ) -> None:
        self._hris = hris
        self._hris_repo = hris_repo
        self._time = time
        self._payroll = payroll
        self._repo = repo
        self._directory = directory
        self._accounts = accounts
        self._audit = audit
        self._clock = clock
        self._meta = meta

    # --- shared helpers ---------------------------------------------------------------

    def _today(self) -> date:
        return self._clock.now().date()

    def _own(self, p: Principal) -> HrEmployee:
        emp = self._hris_repo.employee(p.employee_id) if p.employee_id is not None else None
        if emp is None:
            raise NotFound("You have no employee record.", code="no_employee_record")
        return emp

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
        self, p: Principal, event: str, target: str, details: dict[str, Any] | None = None
    ) -> None:
        self._audit.record(
            event,
            AuditOutcome.SUCCESS,
            actor_user_id=p.user_id,
            actor_label=p.email,
            target=target,
            meta=self._meta,
            details=details or {},
        )

    def _profile(self, emp: HrEmployee) -> EssProfileView:
        manager = self._hris_repo.employee(emp.manager_id) if emp.manager_id else None
        return EssProfileView(
            id=emp.id,
            employee_number=emp.employee_number,
            first_name=emp.first_name,
            last_name=emp.last_name,
            job_title=emp.job_title,
            department_name=self._hris_repo.department_name(emp.department_id),
            location=emp.location,
            work_email=emp.work_email,
            hire_date=emp.hire_date,
            employment_type=emp.employment_type,
            phone=emp.phone,
            home_city=emp.home_city,
            emergency_contact_name=emp.emergency_contact_name,
            emergency_contact_phone=emp.emergency_contact_phone,
            status=emp.status,
            manager=EssManagerView(manager.id, _name(manager), manager.job_title)
            if manager
            else None,
        )

    # --- "My HR" summary --------------------------------------------------------------

    def me(self, p: Principal) -> EssMeView:
        emp = self._own(p)
        today = self._today()
        contracts = self._hris.contracts(p, emp.id)
        contract = next((c for c in contracts if c.status == "active"), None)
        qualifications = self._hris.qualifications(p, emp.id)
        ledger = self._time.ledger(p, emp.id, today.year)
        week = self._time.week_view(p, emp.id, None)
        payslips = self._payroll.my_payslips(p)
        changes = self._repo.my_bank_changes(emp.id, limit=1)
        rejected = self._repo.latest_rejected_timesheet(emp.id)
        latest_change = changes[0].status if changes else None
        alerts = rules.build_alerts(
            today=today,
            qualifications=[rules.QualificationFact(q.title, q.expires_on) for q in qualifications],
            contract=rules.ContractFact(
                contract.contract_type, contract.end_date, contract.probation_end
            )
            if contract
            else None,
            rejected_week=time_rules.format_week(rejected.iso_year, rejected.iso_week)
            if rejected
            else None,
            bank_change_status=latest_change,
        )
        week_view = EssWeekView(
            week=week.week,
            week_start=week.week_start,
            week_end=week.week_end,
            status=week.status,
            timesheet_id=week.timesheet_id,
            total_minutes=week.total_minutes,
            overtime_minutes=week.overtime_minutes,
            weekly_limit_minutes=week.weekly_limit_minutes,
            decision_note=week.decision_note,
            clocked_in=week.open_entry is not None,
            can_submit=week.can_submit,
        )
        latest = None
        if payslips:
            slip, run = payslips[0]
            latest = EssPayslipView(slip.id, run.period, slip.gross, slip.net)
        return EssMeView(
            profile=self._profile(emp),
            contract=EssContractView(
                contract.contract_type,
                contract.start_date,
                contract.end_date,
                contract.weekly_hours,
                contract.probation_end,
            )
            if contract
            else None,
            leave_balances=[
                EssBalanceView(b.leave_type, b.year, b.entitled_days, b.used_days, b.remaining_days)
                for b in ledger.balances
            ],
            week=week_view,
            latest_payslip=latest,
            open_items=self._open_items(emp.id, week_view, changes[0] if changes else None),
            alerts=[
                EssAlertView(
                    a.kind, a.severity, a.subject, a.due_date, a.days_left, _ALERT_PATHS[a.kind]
                )
                for a in alerts
            ],
            shortcuts=self._shortcuts(p, week_view),
        )

    def _open_items(
        self, employee_id: int, week: EssWeekView, change: HrBankChange | None
    ) -> list[EssOpenItemView]:
        items: list[EssOpenItemView] = []
        if change is not None and change.status == "pending":
            items.append(
                EssOpenItemView(
                    "bank_change",
                    "Bank account change",
                    "pending",
                    as_utc(change.requested_at),
                    "/me/profile",
                )
            )
        for flex in self._repo.my_open_flex(employee_id):
            items.append(
                EssOpenItemView(
                    "flex_request",
                    "Flexible work request",
                    "requested",
                    as_utc(flex.requested_at),
                    "/time",
                )
            )
        if week.status == "submitted":
            items.append(
                EssOpenItemView("timesheet", f"Hours for {week.week}", "submitted", None, "/time")
            )
        return items

    @staticmethod
    def _shortcuts(p: Principal, week: EssWeekView) -> list[EssShortcutView]:
        workflows = p.has(Permission.EXPERIENCE_USE)
        return [
            EssShortcutView(
                "leave_request", "Request leave", "/requests/new/leave_request", workflows
            ),
            EssShortcutView(
                "general_request", "Ask HR for a change", "/requests/new/general_request", workflows
            ),
            EssShortcutView(
                "submit_timesheet", "Submit this week's hours", "/time", week.can_submit
            ),
        ]

    # --- personal details -------------------------------------------------------------

    def update_personal(self, p: Principal, changes: dict[str, str | None]) -> EssProfileView:
        emp = self._own(p)
        hris_rules.ensure_active(emp.status)
        if not changes:
            raise hris_rules.InvalidInput(
                "Send at least one field to change.", code="empty_patch", field="phone"
            )
        cleaned: dict[str, str | None] = {}
        for name, value in changes.items():
            if name not in rules.PERSONAL_FIELDS:
                raise hris_rules.InvalidInput("This field cannot be changed here.", field=name)
            text = value.strip() if value is not None else None
            if not text:
                if name not in rules.CLEARABLE_FIELDS:
                    raise hris_rules.InvalidInput("This field cannot be empty.", field=name)
                text = None
            cleaned[name] = text
        changed = sorted(name for name, value in cleaned.items() if getattr(emp, name) != value)
        if changed:
            for name in changed:
                setattr(emp, name, cleaned[name])
            self._hris_repo.flush()
            # Field names only: the new phone number or city never enters the audit trail.
            self._event(p, events.PERSONAL_UPDATED, f"employee:{emp.id}", {"fields": changed})
        return self._profile(emp)

    # --- name / work e-mail change (FR-ESS-009) ---------------------------------------
    #
    # On approval the HRIS record and the sign-in account (``identity_user``, through the
    # ``AccountAdmin`` port) change in one transaction: if either refuses, both roll back.
    # A new work e-mail becomes the sign-in e-mail and the person's open sessions end (the
    # old address stops working at once); a new name becomes the display name. Sessions stay
    # when only the name changes.

    def _sign_in_email_taken(self, email: str, employee_id: int) -> bool:
        own = self._accounts.account_of_employee(employee_id)
        return self._accounts.email_in_use(email, except_user_id=own.user_id if own else None)

    def profile_changes(self, p: Principal) -> EssProfileChangesView:
        emp = self._own(p)
        changes = [_profile_change_view(c) for c in self._repo.my_profile_changes(emp.id)]
        return EssProfileChangesView(
            pending_change=next((c for c in changes if c.status == "pending"), None),
            changes=changes,
        )

    def request_profile_change(
        self,
        p: Principal,
        *,
        first_name: str | None,
        last_name: str | None,
        work_email: str | None,
    ) -> EssProfileChangeView:
        emp = self._own(p)
        hris_rules.ensure_active(emp.status)
        asked = {"first_name": first_name, "last_name": last_name, "work_email": work_email}
        if all(v is None for v in asked.values()):
            raise hris_rules.InvalidInput(
                "Send a new name or work e-mail.", code="empty_request", field="first_name"
            )
        proposed: dict[str, str | None] = {name: None for name in rules.PROFILE_CHANGE_FIELDS}
        for name, raw in asked.items():
            if raw is None:
                continue
            value = rules.clean_email(raw) if name == "work_email" else rules.clean_name(raw)
            if value is None:
                raise hris_rules.InvalidInput("This value is not valid.", field=name)
            if value != getattr(emp, name):  # a value equal to today's is not a change
                proposed[name] = value
        if all(v is None for v in proposed.values()):
            raise hris_rules.InvalidInput(
                "Nothing would change.", code="no_change", field="first_name"
            )
        if proposed["work_email"] is not None:
            other = self._hris_repo.employee_by_email(proposed["work_email"])
            if (other is not None and other.id != emp.id) or self._sign_in_email_taken(
                proposed["work_email"], emp.id
            ):
                raise Conflict("That work e-mail is already in use.", code="email_taken")
        if self._repo.pending_profile_change(emp.id) is not None:
            raise Conflict("A name or e-mail change is already pending.", code="change_pending")
        row = self._repo.add_profile_change(
            HrProfileChange(
                employee_id=emp.id,
                first_name=proposed["first_name"],
                last_name=proposed["last_name"],
                work_email=proposed["work_email"],
                status="pending",
                requested_by_user_id=p.user_id,
                requested_at=self._clock.now(),
            )
        )
        # Field names only: neither the new name nor the new address enters the audit trail.
        self._event(
            p,
            events.PROFILE_CHANGE_REQUESTED,
            f"employee:{emp.id}:profile",
            {"change_id": row.id, "fields": sorted(k for k, v in proposed.items() if v)},
        )
        return _profile_change_view(row)

    def profile_change_queue(self, status: str | None) -> list[EssProfileChangeQueueView]:
        return [
            EssProfileChangeQueueView(
                change=_profile_change_view(c),
                employee_id=e.id,
                employee_number=e.employee_number,
                current_first_name=e.first_name,
                current_last_name=e.last_name,
                current_work_email=e.work_email,
            )
            for c, e in self._repo.profile_changes(status)
        ]

    def decide_profile_change(
        self, p: Principal, change_id: int, *, approve: bool, note: str | None
    ) -> EssProfileChangeQueueView:
        change = self._repo.profile_change(change_id, lock=True)
        if change is None:
            raise NotFound("Change request not found.")
        if change.employee_id == p.employee_id or change.requested_by_user_id == p.user_id:
            raise self._deny(p, f"profile_change:{change.id}", "self_decision")
        if change.status != "pending":
            raise Conflict("This change is already decided.", code="already_decided")
        emp = self._hris_repo.employee(change.employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        if approve and change.work_email is not None:
            # The address may have been taken since the request was made.
            other = self._hris_repo.employee_by_email(change.work_email)
            if (other is not None and other.id != emp.id) or self._sign_in_email_taken(
                change.work_email, emp.id
            ):
                raise Conflict("That work e-mail is already in use.", code="email_taken")
        change.status = "approved" if approve else "rejected"
        change.decided_by_user_id = p.user_id
        change.decided_at = self._clock.now()
        change.note = (note or "").strip() or None
        fields = [n for n in rules.PROFILE_CHANGE_FIELDS if getattr(change, n) is not None]
        if approve:
            for name in fields:
                setattr(emp, name, getattr(change, name))
        self._hris_repo.flush()
        if approve:
            self._sync_sign_in(p, emp, fields)
        event = events.PROFILE_CHANGE_APPROVED if approve else events.PROFILE_CHANGE_REJECTED
        self._event(
            p, event, f"employee:{emp.id}:profile", {"change_id": change.id, "fields": fields}
        )
        return EssProfileChangeQueueView(
            change=_profile_change_view(change),
            employee_id=emp.id,
            employee_number=emp.employee_number,
            current_first_name=emp.first_name,
            current_last_name=emp.last_name,
            current_work_email=emp.work_email,
        )

    def _sync_sign_in(self, p: Principal, emp: HrEmployee, fields: list[str]) -> None:
        """Move the sign-in e-mail and display name. Runs after the HRIS write (flushed), so
        the account port's savepoint sits inside a started transaction."""
        account = self._accounts.account_of_employee(emp.id)
        if account is None:
            return  # no PeopleOS sign-in for this person
        name_changed = "first_name" in fields or "last_name" in fields
        self._accounts.update_profile(
            account.user_id,
            email=emp.work_email if "work_email" in fields else None,
            display_name=f"{emp.first_name} {emp.last_name}" if name_changed else None,
            actor=AccountActor(p.user_id, p.email, p.session_id),
            meta=self._meta,
        )

    # --- bank account -----------------------------------------------------------------

    def bank_account(self, p: Principal) -> EssBankAccountView:
        emp = self._own(p)
        account = self._payroll.bank_account(emp.id)
        changes = [_bank_change_view(c) for c in self._repo.my_bank_changes(emp.id)]
        return EssBankAccountView(
            has_account=account is not None,
            iban_masked=payroll_rules.mask_iban(account.iban) if account else None,
            holder_name=account.holder_name if account else None,
            updated_at=as_utc(account.updated_at) if account else None,
            pending_change=next((c for c in changes if c.status == "pending"), None),
            changes=changes,
        )

    def request_bank_change(
        self, p: Principal, *, iban: str, holder_name: str
    ) -> EssBankChangeView:
        emp = self._own(p)
        hris_rules.ensure_active(emp.status)
        row = self._payroll.request_bank_change(
            p, employee_id=emp.id, iban=iban, holder_name=holder_name
        )
        return _bank_change_view(row)

    # --- documents --------------------------------------------------------------------

    @staticmethod
    def _document(p: Principal, d: DocumentView, uploaded_by: int | None) -> EssDocumentView:
        mine = uploaded_by is not None and uploaded_by == p.user_id
        return EssDocumentView(
            id=d.id,
            category=d.category,
            title=d.title,
            filename=d.filename,
            content_type=d.content_type,
            size_bytes=d.size_bytes,
            uploaded_at=as_utc(d.uploaded_at),
            uploaded_by_me=mine,
            can_delete=rules.can_delete_own_document(
                uploaded_by_user_id=uploaded_by,
                user_id=p.user_id,
                category=d.category,
                visibility=d.visibility,
            ),
        )

    def documents(self, p: Principal) -> list[EssDocumentView]:
        emp = self._own(p)
        views = self._hris.documents(p, emp.id)
        uploaders = {
            d.id: d.uploaded_by_user_id for d in self._hris_repo.documents(emp.id, ("employee",))
        }
        # HRIS lists HR-only files for HR callers. The self-service list never shows them.
        return [
            self._document(p, d, uploaders.get(d.id)) for d in views if d.visibility == "employee"
        ]

    def upload_document(
        self,
        p: Principal,
        *,
        category: str,
        title: str,
        filename: str | None,
        data: bytes,
    ) -> EssDocumentView:
        emp = self._own(p)
        hris_rules.ensure_active(emp.status)
        if category not in rules.UPLOAD_CATEGORIES:
            raise hris_rules.InvalidInput(
                "You can add a certificate or another file. HR adds contracts and ID copies.",
                code="category_not_allowed",
                field="category",
            )
        # The employee id comes from the session and the visibility is fixed here.
        view = self._hris.upload_document(
            p,
            emp.id,
            category=category,
            title=title,
            visibility="employee",
            filename=filename,
            data=data,
        )
        return self._document(p, view, p.user_id)

    def download_document(self, p: Principal, document_id: int) -> DocumentContent:
        emp = self._own(p)
        return self._hris.download_document(p, emp.id, document_id)

    def delete_document(self, p: Principal, document_id: int) -> None:
        emp = self._own(p)
        doc = self._hris_repo.document_meta(emp.id, document_id)
        if doc is None or doc.visibility != "employee":
            raise NotFound("Document not found.")
        if not rules.can_delete_own_document(
            uploaded_by_user_id=doc.uploaded_by_user_id,
            user_id=p.user_id,
            category=doc.category,
            visibility=doc.visibility,
        ):
            raise self._deny(p, f"employee:{emp.id}:document:{document_id}", "not_own_upload")
        self._hris.delete_document(p, emp.id, document_id)

    # --- manager view -----------------------------------------------------------------

    def team(self, p: Principal) -> EssTeamView:
        emp = self._own(p)
        if not p.has(Permission.EMPLOYEE_READ_TEAM):
            raise self._deny(p, "team", "missing_permission")
        today = self._today()
        ids = self._directory.reports_of(emp.id)  # the only source of "who is my team"
        people = self._repo.employees(ids)
        names = {e.id: _name(e) for e in people}
        member_ids = [e.id for e in people]
        iso_year, iso_week = time_rules.week_of(today)
        monday = time_rules.week_start(iso_year, iso_week)
        sheets = self._repo.timesheets_for_week(member_ids, iso_year, iso_week)
        annual = {
            b.employee_id: b
            for b in self._repo.balances(member_ids, today.year)
            if b.leave_type == "annual"
        }
        pending_flex = self._repo.pending_flex(member_ids)
        pending_counts: dict[int, int] = {}
        for f in pending_flex:
            pending_counts[f.employee_id] = pending_counts.get(f.employee_id, 0) + 1
        dept = self._hris_repo.department_names()
        members = [
            EssTeamMemberView(
                id=e.id,
                first_name=e.first_name,
                last_name=e.last_name,
                job_title=e.job_title,
                department_name=dept.get(e.department_id, ""),
                location=e.location,
                work_email=e.work_email,
                direct=e.manager_id == emp.id,
                annual_entitled_days=annual[e.id].entitled_days if e.id in annual else None,
                annual_remaining_days=(annual[e.id].entitled_days - annual[e.id].used_days)
                if e.id in annual
                else None,
                week_status=sheets[e.id].status if e.id in sheets else "none",
                week_total_minutes=sheets[e.id].total_minutes if e.id in sheets else 0,
                pending_flex=pending_counts.get(e.id, 0),
            )
            for e in people
        ]
        start, end = rules.calendar_window(today)
        calendar = [
            EssTeamEventView(
                a.employee_id,
                names[a.employee_id],
                time_rules.absence_kind_shown(p, a.employee_id, a.kind),
                a.start_date,
                a.end_date,
                a.days,
            )
            for a in self._repo.absences_between(member_ids, start, end)
        ] + [
            EssTeamEventView(
                f.employee_id, names[f.employee_id], f.kind, f.start_date, f.end_date, None
            )
            for f in self._repo.flex_between(member_ids, "approved", start, end)
        ]
        calendar.sort(key=lambda ev: (ev.start_date, ev.employee_name))
        return EssTeamView(
            week=time_rules.format_week(iso_year, iso_week),
            week_start=monday,
            week_end=monday + timedelta(days=6),
            window_start=start,
            window_end=end,
            members=members,
            calendar=calendar,
            pending_timesheets=[
                EssPendingTimesheetView(
                    t.id,
                    t.employee_id,
                    names[t.employee_id],
                    time_rules.format_week(t.iso_year, t.iso_week),
                    t.total_minutes,
                    t.overtime_minutes,
                )
                for t in self._repo.submitted_timesheets(member_ids)
            ],
            pending_flex=[
                EssPendingFlexView(
                    f.id,
                    f.employee_id,
                    names[f.employee_id],
                    f.kind,
                    [d for d in f.weekdays.split(",") if d],
                    f.start_date,
                    f.end_date,
                )
                for f in pending_flex
            ],
        )
