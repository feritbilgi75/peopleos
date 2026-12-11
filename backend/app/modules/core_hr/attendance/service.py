"""Module 1 time, attendance and leave: application service (no FastAPI imports).

Rules are in ``domain.py``, SQL is in ``repository.py``. This layer checks who may act,
runs the steps in one transaction and writes the audit events. A denial writes
``access.denied`` first, then raises ``AccessDeniedAudited`` (the API commits it).
Clock-in and clock-out are not audited (high volume, not sensitive).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import Any

from app.core.clock import Clock, as_utc
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.core_hr import events
from app.modules.core_hr.attendance import domain as rules
from app.modules.core_hr.attendance.models import (
    HrAbsence,
    HrFlexArrangement,
    HrTimeEntry,
    HrTimesheet,
)
from app.modules.core_hr.attendance.repository import (
    DuplicateRecord,
    LeaveBalanceStore,
    TimeRepository,
)
from app.modules.core_hr.models import HrEmployee, HrLeaveBalance
from app.modules.core_hr.policy import can_read_leave
from app.modules.core_hr.ports import (
    CoreHRDirectory,
    InsufficientLeave,
    LeaveRequestDTO,
    LeaveRequests,
)
from app.modules.core_hr.service import AccessDeniedAudited
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Permission, Principal

ENTITLEMENT_CHUNK = 2000


class InvalidTime(AppError):
    status_code = 422
    code = "invalid_time"

    def __init__(self, message: str, *, code: str | None = None, field: str | None = None) -> None:
        super().__init__(message, code=code)
        self.field = field


@contextmanager
def _rules() -> Iterator[None]:
    """Turn a broken domain rule into a 422 with its stable code."""
    try:
        yield
    except rules.TimeRuleError as exc:
        raise InvalidTime(exc.message, code=exc.code) from exc


# --- Views returned to the API layer -------------------------------------------------


@dataclass(frozen=True)
class TimeEntryView:
    id: int
    work_date: date
    clock_in: datetime | None
    clock_out: datetime | None
    minutes: int
    source: str
    is_open: bool


@dataclass(frozen=True)
class TimeDayView:
    day: date
    minutes: int
    entries: list[TimeEntryView]


@dataclass(frozen=True)
class TimesheetWeekView:
    employee_id: int
    employee_name: str
    week: str
    week_start: date
    week_end: date
    status: str  # none | draft | submitted | approved | rejected
    timesheet_id: int | None
    total_minutes: int
    overtime_minutes: int
    weekly_limit_minutes: int
    decision_note: str | None
    decided_at: datetime | None
    days: list[TimeDayView]
    open_entry: TimeEntryView | None
    can_edit: bool
    can_submit: bool
    can_decide: bool


@dataclass(frozen=True)
class TimeTeamRow:
    employee_id: int
    employee_name: str
    job_title: str
    status: str
    timesheet_id: int | None
    total_minutes: int
    overtime_minutes: int
    pending_flex: int
    can_decide: bool


@dataclass(frozen=True)
class TimeTeamWeek:
    week: str
    week_start: date
    week_end: date
    rows: list[TimeTeamRow]


@dataclass(frozen=True)
class AbsenceRecordView:
    id: int
    employee_id: int
    employee_name: str
    kind: str
    start_date: date
    end_date: date
    days: Decimal
    note: str | None
    recorded_at: datetime


@dataclass(frozen=True)
class AbsenceRecordPage:
    items: list[AbsenceRecordView]
    total: int
    limit: int
    offset: int


@dataclass(frozen=True)
class LeaveBalanceView:
    leave_type: str
    year: int
    entitled_days: Decimal
    used_days: Decimal
    remaining_days: Decimal


@dataclass(frozen=True)
class LeaveLedgerLineView:
    id: int
    leave_type: str
    delta_days: Decimal
    source: str
    reference: str | None
    reason: str | None
    created_at: datetime


@dataclass(frozen=True)
class LeaveLedgerView:
    employee_id: int
    employee_name: str
    year: int
    balances: list[LeaveBalanceView]
    entries: list[LeaveLedgerLineView]


@dataclass(frozen=True)
class LeaveEntitlementResult:
    year: int
    created: int
    existing: int


@dataclass(frozen=True)
class FlexArrangementView:
    id: int
    employee_id: int
    employee_name: str
    kind: str
    weekdays: list[str]
    weekly_hours: Decimal | None
    start_date: date
    end_date: date | None
    status: str
    requested_at: datetime
    decided_at: datetime | None
    decision_note: str | None
    can_decide: bool
    can_end: bool


def _name(e: HrEmployee) -> str:
    return f"{e.first_name} {e.last_name}"


def _entry_view(e: HrTimeEntry) -> TimeEntryView:
    return TimeEntryView(
        id=e.id,
        work_date=e.work_date,
        clock_in=as_utc(e.clock_in) if e.clock_in else None,
        clock_out=as_utc(e.clock_out) if e.clock_out else None,
        minutes=e.minutes,
        source=e.source,
        is_open=e.clock_out is None,
    )


def _balance_view(b: HrLeaveBalance) -> LeaveBalanceView:
    return LeaveBalanceView(
        b.leave_type, b.year, b.entitled_days, b.used_days, b.entitled_days - b.used_days
    )


class TimeService:
    def __init__(
        self,
        repo: TimeRepository,
        directory: CoreHRDirectory,
        store: LeaveBalanceStore,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
    ) -> None:
        self._repo = repo
        self._dir = directory
        self._store = store
        self._audit = audit
        self._clock = clock
        self._meta = meta

    # --- shared helpers ---------------------------------------------------------------

    def _today(self) -> date:
        return self._clock.now().date()

    def _team(self, p: Principal) -> frozenset[int]:
        wants_team = p.has(Permission.TIME_APPROVE) or p.has(Permission.EMPLOYEE_READ_TEAM)
        if p.employee_id is None or not wants_team:
            return frozenset()
        return self._dir.reports_of(p.employee_id)

    def _own(self, p: Principal) -> HrEmployee:
        emp = self._repo.employee(p.employee_id) if p.employee_id is not None else None
        if emp is None:
            raise NotFound("You have no employee record.", code="no_employee_record")
        return emp

    def _employee(self, employee_id: int) -> HrEmployee:
        emp = self._repo.employee(employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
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

    def _record(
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

    def _week(self, week: str | None) -> tuple[int, int]:
        if week is None:
            return rules.week_of(self._today())
        with _rules():
            return rules.parse_week(week)

    def _refresh(self, sheet: HrTimesheet) -> None:
        sheet.total_minutes = self._repo.closed_minutes(sheet.id)
        sheet.overtime_minutes = rules.weekly_overtime(sheet.total_minutes)

    @staticmethod
    def _require_open(sheet: HrTimesheet) -> None:
        if sheet.status not in rules.TIMESHEET_OPEN:
            raise Conflict("This week is submitted or approved.", code="week_locked")

    def _check_day(self, employee_id: int, day: date, new_minutes: int) -> None:
        existing = sum(e.minutes for e in self._repo.entries_between(employee_id, day, day))
        with _rules():
            rules.check_day_total(existing, new_minutes)

    # --- clock and entries ------------------------------------------------------------

    def clock_in(self, p: Principal) -> TimeEntryView:
        emp = self._own(p)
        if self._repo.open_entry(emp.id) is not None:
            raise Conflict("You are already clocked in.", code="already_clocked_in")
        now = self._clock.now()
        sheet = self._repo.ensure_timesheet(emp.id, *rules.week_of(now.date()))
        self._require_open(sheet)
        entry = HrTimeEntry(
            employee_id=emp.id,
            work_date=now.date(),
            clock_in=now,
            clock_out=None,
            minutes=0,
            source="clock",
            timesheet_id=sheet.id,
            created_at=now,
        )
        try:
            self._repo.add_entry(entry)
        except DuplicateRecord as exc:
            raise Conflict("You are already clocked in.", code="already_clocked_in") from exc
        return _entry_view(entry)

    def clock_out(self, p: Principal) -> TimeEntryView:
        emp = self._own(p)
        entry = self._repo.open_entry(emp.id)
        if entry is None or entry.clock_in is None or entry.timesheet_id is None:
            raise Conflict("You are not clocked in.", code="not_clocked_in")
        sheet = self._repo.timesheet_by_id(entry.timesheet_id, for_update=True)
        assert sheet is not None
        self._require_open(sheet)
        now = self._clock.now()
        with _rules():
            minutes = rules.daily_minutes(as_utc(entry.clock_in), now)
        self._check_day(emp.id, entry.work_date, minutes)
        entry.clock_out = now
        entry.minutes = minutes
        self._repo.add_entry(entry)
        self._refresh(sheet)
        return _entry_view(entry)

    def add_entry(self, p: Principal, work_date: date, start: time, end: time) -> TimeEntryView:
        emp = self._own(p)
        now = self._clock.now()
        if work_date > now.date():
            raise InvalidTime("Hours cannot be entered for a future day.", code="future_entry")
        clock_in = datetime.combine(work_date, start, tzinfo=UTC)
        clock_out = datetime.combine(work_date, end, tzinfo=UTC)
        with _rules():
            minutes = rules.daily_minutes(clock_in, clock_out)
        sheet = self._repo.ensure_timesheet(emp.id, *rules.week_of(work_date))
        self._require_open(sheet)
        for other in self._repo.entries_between(emp.id, work_date, work_date):
            if other.clock_in is None:
                continue
            other_out = as_utc(other.clock_out) if other.clock_out else now
            if rules.spans_overlap(clock_in, clock_out, as_utc(other.clock_in), other_out):
                raise InvalidTime("This overlaps another entry.", code="entries_overlap")
        self._check_day(emp.id, work_date, minutes)
        entry = self._repo.add_entry(
            HrTimeEntry(
                employee_id=emp.id,
                work_date=work_date,
                clock_in=clock_in,
                clock_out=clock_out,
                minutes=minutes,
                source="manual",
                timesheet_id=sheet.id,
                created_at=now,
            )
        )
        self._refresh(sheet)
        return _entry_view(entry)

    def delete_entry(self, p: Principal, entry_id: int) -> None:
        entry = self._repo.entry(entry_id)
        if entry is None:
            raise NotFound("Entry not found.")
        if p.employee_id != entry.employee_id:
            raise self._deny(p, f"time_entry:{entry_id}", "not_owner")
        sheet = (
            self._repo.timesheet_by_id(entry.timesheet_id, for_update=True)
            if entry.timesheet_id is not None
            else None
        )
        if sheet is not None:
            self._require_open(sheet)
        self._repo.delete_entry(entry)
        if sheet is not None:
            self._refresh(sheet)

    # --- week view, submit, decide ----------------------------------------------------

    def week_view(self, p: Principal, employee_id: int, week: str | None) -> TimesheetWeekView:
        emp = self._employee(employee_id)
        team = self._team(p)
        if not rules.can_read_time(p, employee_id, team):
            raise self._deny(p, f"employee:{employee_id}:time", "not_self_team_or_hr")
        iso_year, iso_week = self._week(week)
        monday = rules.week_start(iso_year, iso_week)
        sunday = monday + timedelta(days=6)
        sheet = self._repo.timesheet(employee_id, iso_year, iso_week)
        entries = self._repo.entries_between(employee_id, monday, sunday)
        by_day: dict[date, list[TimeEntryView]] = {
            d: [] for d in rules.week_days(iso_year, iso_week)
        }
        for e in entries:
            by_day[e.work_date].append(_entry_view(e))
        days = [TimeDayView(d, sum(v.minutes for v in vs), vs) for d, vs in by_day.items()]
        status = sheet.status if sheet else "none"
        mine = rules.is_self(p, employee_id)
        open_entry = self._repo.open_entry(employee_id) if mine else None
        denial = rules.decision_denial(p, employee_id, team)
        return TimesheetWeekView(
            employee_id=employee_id,
            employee_name=_name(emp),
            week=rules.format_week(iso_year, iso_week),
            week_start=monday,
            week_end=sunday,
            status=status,
            timesheet_id=sheet.id if sheet else None,
            total_minutes=sheet.total_minutes if sheet else 0,
            overtime_minutes=sheet.overtime_minutes if sheet else 0,
            weekly_limit_minutes=rules.WEEKLY_LIMIT_MINUTES,
            decision_note=sheet.decision_note if sheet else None,
            decided_at=as_utc(sheet.decided_at) if sheet and sheet.decided_at else None,
            days=days,
            open_entry=_entry_view(open_entry) if open_entry else None,
            can_edit=mine and status in ("none", *rules.TIMESHEET_OPEN),
            can_submit=mine and status in rules.TIMESHEET_OPEN and any(d.entries for d in days),
            can_decide=status == "submitted" and denial is None,
        )

    def submit(self, p: Principal, timesheet_id: int) -> TimesheetWeekView:
        sheet = self._repo.timesheet_by_id(timesheet_id, for_update=True)
        if sheet is None:
            raise NotFound("Timesheet not found.")
        if p.employee_id != sheet.employee_id:
            raise self._deny(p, f"timesheet:{timesheet_id}", "not_owner")
        self._require_open(sheet)
        open_entry = self._repo.open_entry(sheet.employee_id)
        if open_entry is not None and open_entry.timesheet_id == sheet.id:
            raise Conflict("Clock out before you submit.", code="open_entry")
        self._refresh(sheet)
        if sheet.total_minutes == 0:
            raise InvalidTime("There are no hours to submit this week.", code="empty_week")
        other = self._repo.overtime_minutes_in_year(
            sheet.employee_id, sheet.iso_year, exclude_id=sheet.id
        )
        with _rules():
            rules.check_annual_overtime(other, sheet.overtime_minutes)
        sheet.status = "submitted"
        sheet.submitted_at = self._clock.now()
        sheet.decided_by_user_id = None
        sheet.decided_at = None
        sheet.decision_note = None
        self._record(
            p,
            events.TIMESHEET_SUBMITTED,
            f"timesheet:{sheet.id}",
            {"iso_year": sheet.iso_year, "iso_week": sheet.iso_week},
        )
        return self.week_view(
            p, sheet.employee_id, rules.format_week(sheet.iso_year, sheet.iso_week)
        )

    def decide(
        self, p: Principal, timesheet_id: int, decision: str, note: str | None
    ) -> TimesheetWeekView:
        sheet = self._repo.timesheet_by_id(timesheet_id, for_update=True)
        if sheet is None:
            raise NotFound("Timesheet not found.")
        denial = rules.decision_denial(p, sheet.employee_id, self._team(p))
        if denial is not None:
            raise self._deny(p, f"timesheet:{timesheet_id}", denial)
        if sheet.status != "submitted":
            raise Conflict("Only a submitted timesheet can be decided.", code="not_submitted")
        note = (note or "").strip() or None
        if decision == "reject" and (note is None or len(note) < 3):
            raise InvalidTime("Say why you reject the timesheet.", code="note_required")
        approved = decision == "approve"
        sheet.status = "approved" if approved else "rejected"
        sheet.decided_by_user_id = p.user_id
        sheet.decided_at = self._clock.now()
        sheet.decision_note = note
        self._record(
            p,
            events.TIMESHEET_APPROVED if approved else events.TIMESHEET_REJECTED,
            f"timesheet:{sheet.id}",
            {"iso_year": sheet.iso_year, "iso_week": sheet.iso_week},
        )
        return self.week_view(
            p, sheet.employee_id, rules.format_week(sheet.iso_year, sheet.iso_week)
        )

    def team_week(self, p: Principal, week: str | None, department_id: int | None) -> TimeTeamWeek:
        iso_year, iso_week = self._week(week)
        team = self._team(p)
        if rules.is_hr(p):
            if department_id is None:
                raise InvalidTime("Choose a department.", code="department_required")
            people = self._repo.active_employees(department_id)
        else:
            found = self._repo.employees(team)
            people = sorted(
                (
                    e
                    for e in found.values()
                    if e.status != "terminated"
                    and (department_id is None or e.department_id == department_id)
                ),
                key=lambda e: (e.last_name, e.id),
            )
        ids = [e.id for e in people]
        sheets = self._repo.timesheets_for_week(ids, iso_year, iso_week)
        pending = self._repo.pending_flex_counts(ids)
        rows = []
        for e in people:
            sheet = sheets.get(e.id)
            status = sheet.status if sheet else "none"
            rows.append(
                TimeTeamRow(
                    employee_id=e.id,
                    employee_name=_name(e),
                    job_title=e.job_title,
                    status=status,
                    timesheet_id=sheet.id if sheet else None,
                    total_minutes=sheet.total_minutes if sheet else 0,
                    overtime_minutes=sheet.overtime_minutes if sheet else 0,
                    pending_flex=pending.get(e.id, 0),
                    can_decide=status == "submitted"
                    and rules.decision_denial(p, e.id, team) is None,
                )
            )
        monday = rules.week_start(iso_year, iso_week)
        return TimeTeamWeek(
            rules.format_week(iso_year, iso_week), monday, monday + timedelta(days=6), rows
        )

    # --- absences ---------------------------------------------------------------------

    def record_absence(
        self,
        p: Principal,
        employee_id: int,
        kind: str,
        start: date,
        end: date,
        note: str | None,
    ) -> AbsenceRecordView:
        if rules.is_self(p, employee_id):
            raise self._deny(p, f"employee:{employee_id}:absence", "self_change")
        emp = self._employee(employee_id)
        if emp.status == "terminated":
            raise Conflict("This employee has left.", code="terminated")
        if kind not in rules.ABSENCE_KINDS:
            raise InvalidTime("Unknown absence kind.", code="invalid_kind", field="kind")
        if end < start:
            raise InvalidTime("The end date is before the start date.", field="end_date")
        if (end - start).days > 365:
            raise InvalidTime("An absence cannot be longer than a year.", field="end_date")
        per_year = rules.working_days_by_year(start, end)
        if not per_year:
            raise InvalidTime(
                "The dates contain no working days.", code="no_working_days", field="end_date"
            )
        if self._repo.overlapping_absence(employee_id, start, end):
            raise Conflict("This overlaps another absence.", code="absence_overlap")
        now = self._clock.now()
        days = Decimal(sum(per_year.values()))
        absence = self._repo.add_absence(
            HrAbsence(
                employee_id=employee_id,
                kind=kind,
                start_date=start,
                end_date=end,
                days=days,
                note=(note or "").strip() or None,
                recorded_by_user_id=p.user_id,
                recorded_at=now,
            )
        )
        if kind == "sick":
            for year, count in sorted(per_year.items()):
                try:
                    self._store.consume(
                        employee_id,
                        "sick",
                        year,
                        Decimal(count),
                        source="absence",
                        reference=f"absence:{absence.id}",
                        user_id=p.user_id,
                    )
                except InsufficientLeave as exc:
                    raise Conflict(
                        "The employee does not have enough sick-leave balance.",
                        code="insufficient_balance",
                    ) from exc
        self._record(
            p,
            events.ABSENCE_RECORDED,
            f"employee:{employee_id}:absence",
            {"kind": kind, "days": str(days)},
        )
        return AbsenceRecordView(
            absence.id,
            employee_id,
            _name(emp),
            kind,
            start,
            end,
            days,
            absence.note,
            now,
        )

    def list_absences(
        self,
        p: Principal,
        employee_id: int | None,
        year: int | None,
        limit: int,
        offset: int,
    ) -> AbsenceRecordPage:
        team = self._team(p)
        if employee_id is None and not rules.is_hr(p):
            employee_id = p.employee_id
            if employee_id is None:
                return AbsenceRecordPage([], 0, limit, offset)
        if employee_id is not None:
            self._employee(employee_id)
            if not rules.can_read_time(p, employee_id, team):
                raise self._deny(p, f"employee:{employee_id}:absence", "not_self_team_or_hr")
        rows, total = self._repo.absences(
            employee_id=employee_id, year=year, limit=limit, offset=offset
        )
        items = []
        for a, e in rows:
            full = rules.is_self(p, a.employee_id) or rules.is_hr(p)
            items.append(
                AbsenceRecordView(
                    a.id,
                    a.employee_id,
                    _name(e),
                    rules.absence_kind_shown(p, a.employee_id, a.kind),
                    a.start_date,
                    a.end_date,
                    a.days,
                    a.note if full else None,
                    as_utc(a.recorded_at),
                )
            )
        return AbsenceRecordPage(items, total, limit, offset)

    # --- leave ledger, adjustments, yearly entitlement --------------------------------

    def ledger(self, p: Principal, employee_id: int, year: int | None) -> LeaveLedgerView:
        emp = self._employee(employee_id)
        if not can_read_leave(p, employee_id, self._team(p)):
            raise self._deny(p, f"employee:{employee_id}:leave", "not_self_team_or_hr")
        year = year or self._today().year
        return LeaveLedgerView(
            employee_id,
            _name(emp),
            year,
            [_balance_view(b) for b in self._repo.balances(employee_id, year)],
            [
                LeaveLedgerLineView(
                    ln.id,
                    ln.leave_type,
                    ln.delta_days,
                    ln.source,
                    ln.reference,
                    ln.reason,
                    as_utc(ln.created_at),
                )
                for ln in self._repo.ledger_entries(employee_id, year)
            ],
        )

    def adjust(
        self,
        p: Principal,
        employee_id: int,
        leave_type: str,
        year: int,
        delta: Decimal,
        reason: str,
    ) -> LeaveBalanceView:
        if rules.is_self(p, employee_id):
            raise self._deny(p, f"employee:{employee_id}:leave", "self_change")
        self._employee(employee_id)
        if leave_type not in rules.LEAVE_TYPES:
            raise InvalidTime("Unknown leave type.", code="invalid_leave_type", field="leave_type")
        reason = reason.strip()
        if len(reason) < 5:
            raise InvalidTime(
                "Give a reason of at least 5 characters.", code="reason_required", field="reason"
            )
        row = self._store.lock(employee_id, leave_type, year)
        if row is None:
            raise NotFound(
                "There is no balance for this type and year. Run the yearly entitlement first.",
                code="balance_not_found",
            )
        with _rules():
            entitled, used = rules.check_adjustment(delta, row.entitled_days, row.used_days)
        self._store.set_balance(
            row,
            entitled=entitled,
            used=used,
            delta=delta,
            source="adjustment",
            reason=reason,
            user_id=p.user_id,
        )
        self._record(
            p,
            events.LEAVE_ADJUSTED,
            f"employee:{employee_id}:leave",
            {"leave_type": leave_type, "year": year, "delta_days": str(delta)},
        )
        return _balance_view(row)

    def run_entitlements(self, p: Principal, year: int) -> LeaveEntitlementResult:
        this_year = self._today().year
        if not this_year <= year <= this_year + 1:
            raise InvalidTime("Run the entitlement for this year or next year.", field="year")
        have = self._repo.balance_keys(year)
        now = self._clock.now()
        balances: list[dict[str, object]] = []
        lines: list[dict[str, object]] = []
        for e in self._repo.active_employees():
            for leave_type in rules.LEAVE_TYPES:
                if (e.id, leave_type) in have:
                    continue
                days = rules.entitlement_for(leave_type, e.hire_date, year)
                balances.append(
                    {
                        "employee_id": e.id,
                        "leave_type": leave_type,
                        "year": year,
                        "entitled_days": days,
                        "used_days": Decimal(0),
                    }
                )
                lines.append(
                    {
                        "employee_id": e.id,
                        "leave_type": leave_type,
                        "year": year,
                        "delta_days": days,
                        "source": "entitlement",
                        "reference": str(year),
                        "reason": "Yearly entitlement",
                        "created_by_user_id": p.user_id,
                        "created_at": now,
                    }
                )
        try:
            for i in range(0, len(balances), ENTITLEMENT_CHUNK):
                self._repo.insert_balances(balances[i : i + ENTITLEMENT_CHUNK])
        except DuplicateRecord as exc:
            raise Conflict(
                "Another entitlement run for this year is in progress.", code="run_in_progress"
            ) from exc
        for i in range(0, len(lines), ENTITLEMENT_CHUNK):
            self._repo.insert_ledger_lines(lines[i : i + ENTITLEMENT_CHUNK])
        self._record(
            p,
            events.LEAVE_ENTITLEMENT_RUN,
            f"leave:entitlement:{year}",
            {"year": year, "created": len(balances)},
        )
        return LeaveEntitlementResult(year=year, created=len(balances), existing=len(have))

    # --- flexible work ----------------------------------------------------------------

    def _flex_view(
        self, f: HrFlexArrangement, e: HrEmployee, p: Principal, team: frozenset[int]
    ) -> FlexArrangementView:
        status = f.status
        if status == "approved" and f.end_date is not None and f.end_date < self._today():
            status = "ended"
        return FlexArrangementView(
            id=f.id,
            employee_id=f.employee_id,
            employee_name=_name(e),
            kind=f.kind,
            weekdays=[d for d in f.weekdays.split(",") if d],
            weekly_hours=f.weekly_hours,
            start_date=f.start_date,
            end_date=f.end_date,
            status=status,
            requested_at=as_utc(f.requested_at),
            decided_at=as_utc(f.decided_at) if f.decided_at else None,
            decision_note=f.decision_note,
            can_decide=f.status == "requested"
            and rules.decision_denial(p, f.employee_id, team) is None,
            can_end=status == "approved" and rules.end_flex_denial(p, f.employee_id, team) is None,
        )

    def request_flex(
        self,
        p: Principal,
        kind: str,
        weekdays: list[str],
        weekly_hours: Decimal | None,
        start: date,
        end: date | None,
    ) -> FlexArrangementView:
        emp = self._own(p)
        with _rules():
            rules.validate_flex(kind, weekdays, weekly_hours, start, end, self._today())
        if self._repo.overlapping_flex(emp.id, kind, start, end):
            raise Conflict(
                "You already have this arrangement for these dates.", code="flex_overlap"
            )
        ordered = ",".join(d for d in rules.WEEKDAYS if d in weekdays)
        flex = self._repo.add_flex(
            HrFlexArrangement(
                employee_id=emp.id,
                kind=kind,
                weekdays=ordered,
                weekly_hours=weekly_hours,
                start_date=start,
                end_date=end,
                status="requested",
                requested_at=self._clock.now(),
            )
        )
        self._record(p, events.FLEX_REQUESTED, f"flex:{flex.id}", {"kind": kind})
        return self._flex_view(flex, emp, p, self._team(p))

    def decide_flex(
        self, p: Principal, flex_id: int, decision: str, note: str | None
    ) -> FlexArrangementView:
        flex = self._repo.flex(flex_id, for_update=True)
        if flex is None:
            raise NotFound("Request not found.")
        team = self._team(p)
        denial = rules.decision_denial(p, flex.employee_id, team)
        if denial is not None:
            raise self._deny(p, f"flex:{flex_id}", denial)
        if flex.status != "requested":
            raise Conflict("This request was already decided.", code="not_requested")
        flex.status = "approved" if decision == "approve" else "rejected"
        flex.decided_by_user_id = p.user_id
        flex.decided_at = self._clock.now()
        flex.decision_note = (note or "").strip() or None
        self._record(
            p, events.FLEX_DECIDED, f"flex:{flex_id}", {"decision": decision, "kind": flex.kind}
        )
        return self._flex_view(flex, self._employee(flex.employee_id), p, team)

    def end_flex(self, p: Principal, flex_id: int) -> FlexArrangementView:
        """Stop an approved arrangement today. Nothing is changed for past days."""
        flex = self._repo.flex(flex_id, for_update=True)
        if flex is None:
            raise NotFound("Arrangement not found.")
        team = self._team(p)
        denial = rules.end_flex_denial(p, flex.employee_id, team)
        if denial is not None:
            raise self._deny(p, f"flex:{flex_id}", denial)
        today = self._today()
        if flex.status == "ended" or (
            flex.status == "approved" and flex.end_date is not None and flex.end_date < today
        ):
            raise Conflict("This arrangement has already ended.", code="already_ended")
        if flex.status != "approved":
            raise Conflict("Only an approved arrangement can be ended.", code="not_approved")
        # The last day is today, or the start day when it has not begun yet. Never an earlier day.
        flex.end_date = max(today, flex.start_date)
        flex.status = "ended"
        self._record(
            p, events.FLEX_DECIDED, f"flex:{flex_id}", {"decision": "end", "kind": flex.kind}
        )
        return self._flex_view(flex, self._employee(flex.employee_id), p, team)

    def list_flex(
        self,
        p: Principal,
        employee_id: int | None,
        scope: str,
        status: str | None,
    ) -> list[FlexArrangementView]:
        team = self._team(p)
        if scope == "team":
            if not p.has(Permission.TIME_APPROVE):
                raise self._deny(p, "flex:team", "missing_permission")
            ids = None if rules.is_hr(p) else sorted(team)
            rows = self._repo.flex_list(employee_ids=ids, status=status)
        else:
            target = employee_id if employee_id is not None else p.employee_id
            if target is None:
                return []
            self._employee(target)
            if not rules.can_read_time(p, target, team):
                raise self._deny(p, f"employee:{target}:flex", "not_self_team_or_hr")
            rows = self._repo.flex_list(employee_ids=[target], status=status)
        return [self._flex_view(f, e, p, team) for f, e in rows]


# --- Leave requests (FR-TIME-009) ---------------------------------------------------------
# Module 1's own endpoints for leave requests. The request record, the approval routing, the
# balance check and the ledger booking run in Module 4's workflow engine through the
# ``LeaveRequests`` port, so there is one engine and one booking path. This layer adds the
# Module 1 rule (own request, team scope, HR, no self-approval) and the overlap check.

OPEN_LEAVE_STATES = frozenset({"submitted", "pending_approval"})
BLOCKING_LEAVE_STATES = frozenset(
    {"submitted", "pending_approval", "approved", "in_progress", "completed"}
)
STATUS_LABELS = {
    "submitted": "Waiting for approval",
    "pending_approval": "Waiting for approval",
    "approved": "Approved",
    "in_progress": "Approved",
    "completed": "Approved",
    "rejected": "Not approved",
    "cancelled": "Cancelled",
}


@dataclass(frozen=True)
class LeaveRequestView:
    id: int
    employee_id: int | None
    employee_name: str
    leave_type: str
    start_date: date
    end_date: date
    days: Decimal
    note: str | None
    status: str
    status_label: str
    created_at: datetime
    updated_at: datetime
    waiting_on: str | None
    decision_note: str | None
    can_cancel: bool
    can_decide: bool


class LeaveRequestService:
    def __init__(
        self,
        requests: LeaveRequests,
        repo: TimeRepository,
        directory: CoreHRDirectory,
        audit: AuditService,
        meta: RequestMeta,
    ) -> None:
        self._requests = requests
        self._repo = repo
        self._dir = directory
        self._audit = audit
        self._meta = meta

    def _deny(
        self, p: Principal, target: str, reason: str, *, code: str | None = None
    ) -> AccessDeniedAudited:
        self._audit.record(
            AuditEventType.ACCESS_DENIED,
            AuditOutcome.DENIED,
            actor_user_id=p.user_id,
            actor_label=p.email,
            target=target,
            meta=self._meta,
            details={"reason": reason},
        )
        message = (
            "You cannot decide your own leave request."
            if reason == "self_approval"
            else "You do not have access to this resource."
        )
        return AccessDeniedAudited(message, code=code)

    def _view(self, p: Principal, r: LeaveRequestDTO) -> LeaveRequestView:
        return LeaveRequestView(
            id=r.id,
            employee_id=r.requester_employee_id,
            employee_name=r.requester_name,
            leave_type=r.leave_type,
            start_date=r.start_date,
            end_date=r.end_date,
            days=r.days,
            note=r.note,
            status=r.state,
            status_label=STATUS_LABELS.get(r.state, r.state.replace("_", " ").capitalize()),
            created_at=as_utc(r.created_at),
            updated_at=as_utc(r.updated_at),
            waiting_on=r.waiting_on,
            decision_note=r.decision_note,
            can_cancel=r.requester_user_id == p.user_id and r.state in OPEN_LEAVE_STATES,
            can_decide=r.can_decide and r.requester_user_id != p.user_id,
        )

    def _team(self, p: Principal) -> frozenset[int]:
        if p.employee_id is None or not p.has(Permission.TIME_APPROVE):
            return frozenset()
        return self._dir.reports_of(p.employee_id)

    def create(
        self,
        p: Principal,
        leave_type: str,
        start: date,
        end: date,
        note: str | None,
        idempotency_key: str,
    ) -> tuple[LeaveRequestView, bool]:
        if p.employee_id is None or self._repo.employee(p.employee_id) is None:
            raise NotFound("You have no employee record.", code="no_employee_record")
        # A replay of an earlier Idempotency-Key goes straight to the engine (same body:
        # the first request; different body: 422), so it is never refused as overlapping
        # itself. A new request is checked before anything is written.
        if self._requests.by_idempotency_key(p, idempotency_key) is None:
            self._check_overlap(p, start, end)
        made, created = self._requests.create_request(
            p,
            leave_type=leave_type,
            start_date=start,
            end_date=end,
            note=note,
            idempotency_key=idempotency_key,
        )
        return self._view(p, made), created

    def _check_overlap(self, p: Principal, start: date, end: date) -> None:
        assert p.employee_id is not None
        if end < start:
            return  # the engine reports the date error
        if self._repo.overlapping_absence(p.employee_id, start, end):
            raise Conflict(
                "These days overlap an absence or leave already on record.",
                code="leave_overlap",
            )
        for other in self._requests.list_own(p):
            if (
                other.state in BLOCKING_LEAVE_STATES
                and other.start_date <= end
                and other.end_date >= start
            ):
                raise Conflict(
                    "These days overlap another leave request of yours.", code="leave_overlap"
                )

    def list_own(self, p: Principal) -> list[LeaveRequestView]:
        return [self._view(p, r) for r in self._requests.list_own(p)]

    def cancel(self, p: Principal, request_id: int, reason: str | None) -> LeaveRequestView:
        r = self._requests.get(p, request_id)
        if r is None:
            raise NotFound("Leave request not found.")
        if r.requester_user_id != p.user_id:
            raise self._deny(p, f"leave_request:{request_id}", "not_owner")
        return self._view(p, self._requests.cancel(p, request_id, reason))

    def approvals(self, p: Principal) -> list[LeaveRequestView]:
        scope = None if rules.is_hr(p) else self._team(p)
        return [self._view(p, r) for r in self._requests.list_for_approver(p, scope)]

    def decide(
        self, p: Principal, request_id: int, decision: str, note: str | None
    ) -> LeaveRequestView:
        r = self._requests.get(p, request_id)
        if r is None:
            raise NotFound("Leave request not found.")
        target = f"leave_request:{request_id}"
        if r.requester_user_id == p.user_id or (
            r.requester_employee_id is not None and rules.is_self(p, r.requester_employee_id)
        ):
            raise self._deny(p, target, "self_approval", code="self_approval")
        if not rules.is_hr(p) and (
            r.requester_employee_id is None or r.requester_employee_id not in self._team(p)
        ):
            raise self._deny(p, target, "not_in_scope")
        return self._view(
            p, self._requests.decide(p, request_id, approve=decision == "approve", note=note)
        )
