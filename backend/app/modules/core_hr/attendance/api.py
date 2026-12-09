"""Module 1 time, attendance and leave: HTTP API (presentation). Routes sit under /api/v1/hr.

Each route checks the coarse permission with ``require(...)``. The service then applies
the resource rule (self, team, HR). Writes need the CSRF header.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import date, time
from decimal import Decimal
from typing import Literal, TypeVar

from fastapi import APIRouter, Depends, Path, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.core_hr.attendance.repository import LeaveBalanceStore, TimeRepository
from app.modules.core_hr.attendance.service import (
    AbsenceRecordPage,
    AbsenceRecordView,
    FlexArrangementView,
    LeaveBalanceView,
    LeaveEntitlementResult,
    LeaveLedgerView,
    TimeEntryView,
    TimeService,
    TimesheetWeekView,
    TimeTeamWeek,
)
from app.modules.core_hr.service import AccessDeniedAudited
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.deps import (
    DB,
    csrf_protect,
    get_audit,
    get_container,
    request_meta,
    require,
)
from app.platform.identity.permissions import Permission, Principal

router = APIRouter(prefix="/hr", tags=["hr-time"])
T = TypeVar("T")

WEEK = Query(None, pattern=r"^\d{4}-W\d{2}$", description="ISO week such as 2026-W48.")
CSRF = [Depends(csrf_protect)]


def get_time(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> TimeService:
    return TimeService(
        TimeRepository(db),
        c.ports.core_hr(db),
        LeaveBalanceStore(db, c.clock),
        audit,
        c.clock,
        meta,
    )


def _committing_denials[T](db: Session, fn: Callable[[], T]) -> T:
    try:
        return fn()
    except AccessDeniedAudited:
        db.commit()  # keep the access.denied audit row; the 403 follows
        raise


# --- Request bodies ---------------------------------------------------------------------


class EntryIn(BaseModel):
    work_date: date
    start: time
    end: time


class DecisionIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: str | None = Field(None, max_length=500)


class AbsenceIn(BaseModel):
    employee_id: int = Field(ge=1)
    kind: Literal["sick", "unpaid", "unexcused"]
    start_date: date
    end_date: date
    note: str | None = Field(None, max_length=255)


class AdjustmentIn(BaseModel):
    employee_id: int = Field(ge=1)
    leave_type: Literal["annual", "sick", "personal"]
    year: int = Field(ge=2000, le=2100)
    delta_days: Decimal = Field(max_digits=4, decimal_places=1, description="Signed days.")
    reason: str = Field(max_length=255)


class EntitlementRunIn(BaseModel):
    year: int = Field(ge=2000, le=2100)


class FlexIn(BaseModel):
    kind: Literal["remote_days", "compressed_week", "reduced_hours"]
    weekdays: list[Literal["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]] = Field(
        default_factory=list, max_length=7
    )
    weekly_hours: Decimal | None = Field(None, max_digits=4, decimal_places=1)
    start_date: date
    end_date: date | None = None


# --- Clock, entries, timesheets ---------------------------------------------------------


@router.post("/time/clock-in", response_model=TimeEntryView, dependencies=CSRF)
def clock_in(
    p: Principal = Depends(require(Permission.TIME_RECORD)), svc: TimeService = Depends(get_time)
) -> TimeEntryView:
    return svc.clock_in(p)


@router.post("/time/clock-out", response_model=TimeEntryView, dependencies=CSRF)
def clock_out(
    p: Principal = Depends(require(Permission.TIME_RECORD)), svc: TimeService = Depends(get_time)
) -> TimeEntryView:
    return svc.clock_out(p)


@router.post("/time/entries", response_model=TimeEntryView, status_code=201, dependencies=CSRF)
def add_entry(
    body: EntryIn,
    p: Principal = Depends(require(Permission.TIME_RECORD)),
    svc: TimeService = Depends(get_time),
) -> TimeEntryView:
    return svc.add_entry(p, body.work_date, body.start, body.end)


@router.delete("/time/entries/{entry_id}", status_code=204, dependencies=CSRF)
def delete_entry(
    entry_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.TIME_RECORD)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> Response:
    _committing_denials(db, lambda: svc.delete_entry(p, entry_id))
    return Response(status_code=204)


@router.get("/time/timesheets/{employee_id}", response_model=TimesheetWeekView)
def get_timesheet(
    employee_id: int = Path(ge=1),
    week: str | None = WEEK,
    p: Principal = Depends(require(Permission.TIME_RECORD)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> TimesheetWeekView:
    return _committing_denials(db, lambda: svc.week_view(p, employee_id, week))


@router.post(
    "/time/timesheets/{timesheet_id}/submit", response_model=TimesheetWeekView, dependencies=CSRF
)
def submit_timesheet(
    timesheet_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.TIME_RECORD)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> TimesheetWeekView:
    return _committing_denials(db, lambda: svc.submit(p, timesheet_id))


@router.post(
    "/time/timesheets/{timesheet_id}/decide", response_model=TimesheetWeekView, dependencies=CSRF
)
def decide_timesheet(
    body: DecisionIn,
    timesheet_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.TIME_APPROVE)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> TimesheetWeekView:
    return _committing_denials(db, lambda: svc.decide(p, timesheet_id, body.decision, body.note))


@router.get("/time/team", response_model=TimeTeamWeek)
def team_week(
    week: str | None = WEEK,
    department_id: int | None = Query(None, ge=1),
    p: Principal = Depends(require(Permission.TIME_APPROVE)),
    svc: TimeService = Depends(get_time),
) -> TimeTeamWeek:
    return svc.team_week(p, week, department_id)


# --- Absences ---------------------------------------------------------------------------


@router.post("/absences", response_model=AbsenceRecordView, status_code=201, dependencies=CSRF)
def record_absence(
    body: AbsenceIn,
    p: Principal = Depends(require(Permission.TIME_MANAGE)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> AbsenceRecordView:
    return _committing_denials(
        db,
        lambda: svc.record_absence(
            p, body.employee_id, body.kind, body.start_date, body.end_date, body.note
        ),
    )


@router.get("/absences", response_model=AbsenceRecordPage)
def list_absences(
    employee_id: int | None = Query(None, ge=1),
    year: int | None = Query(None, ge=2000, le=2100),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    p: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> AbsenceRecordPage:
    return _committing_denials(db, lambda: svc.list_absences(p, employee_id, year, limit, offset))


# --- Leave ledger, adjustments, yearly entitlement --------------------------------------


@router.get("/leave/{employee_id}/ledger", response_model=LeaveLedgerView)
def leave_ledger(
    employee_id: int = Path(ge=1),
    year: int | None = Query(None, ge=2000, le=2100),
    p: Principal = Depends(require(Permission.DIRECTORY_READ)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> LeaveLedgerView:
    return _committing_denials(db, lambda: svc.ledger(p, employee_id, year))


@router.post("/leave/adjustments", response_model=LeaveBalanceView, dependencies=CSRF)
def adjust_leave(
    body: AdjustmentIn,
    p: Principal = Depends(require(Permission.TIME_MANAGE)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> LeaveBalanceView:
    return _committing_denials(
        db,
        lambda: svc.adjust(
            p, body.employee_id, body.leave_type, body.year, body.delta_days, body.reason
        ),
    )


@router.post("/leave/entitlements/run", response_model=LeaveEntitlementResult, dependencies=CSRF)
def run_entitlements(
    body: EntitlementRunIn,
    p: Principal = Depends(require(Permission.TIME_MANAGE)),
    svc: TimeService = Depends(get_time),
) -> LeaveEntitlementResult:
    return svc.run_entitlements(p, body.year)


# --- Flexible work ----------------------------------------------------------------------


@router.post("/flex", response_model=FlexArrangementView, status_code=201, dependencies=CSRF)
def request_flex(
    body: FlexIn,
    p: Principal = Depends(require(Permission.TIME_RECORD)),
    svc: TimeService = Depends(get_time),
) -> FlexArrangementView:
    return svc.request_flex(
        p, body.kind, list(body.weekdays), body.weekly_hours, body.start_date, body.end_date
    )


@router.post("/flex/{flex_id}/decide", response_model=FlexArrangementView, dependencies=CSRF)
def decide_flex(
    body: DecisionIn,
    flex_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.TIME_APPROVE)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> FlexArrangementView:
    return _committing_denials(db, lambda: svc.decide_flex(p, flex_id, body.decision, body.note))


@router.post("/flex/{flex_id}/end", response_model=FlexArrangementView, dependencies=CSRF)
def end_flex(
    flex_id: int = Path(ge=1),
    p: Principal = Depends(require(Permission.TIME_RECORD)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> FlexArrangementView:
    return _committing_denials(db, lambda: svc.end_flex(p, flex_id))


@router.get("/flex", response_model=list[FlexArrangementView])
def list_flex(
    employee_id: int | None = Query(None, ge=1),
    scope: Literal["mine", "team"] = "mine",
    status: Literal["requested", "approved", "rejected"] | None = None,
    p: Principal = Depends(require(Permission.TIME_RECORD)),
    svc: TimeService = Depends(get_time),
    db: Session = DB,
) -> list[FlexArrangementView]:
    return _committing_denials(db, lambda: svc.list_flex(p, employee_id, scope, status))
