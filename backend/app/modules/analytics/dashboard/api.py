"""Module 3 HR analytics dashboard: HTTP API (presentation; FR-ANALYTICS-301, PDF 3.2.1)."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal

from fastapi import APIRouter, Depends, Path, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.modules.analytics.dashboard.service import (
    TREND_MONTHS_MAX,
    TREND_MONTHS_MIN,
    BreakdownView,
    Cell,
    DashboardService,
    IndicatorView,
    OutputEntryView,
    OutputMeasureView,
    OutputPoint,
    OutputSectionView,
    Point,
)
from app.modules.analytics.deps import get_dashboard, require_any
from app.modules.analytics.domain import format_month
from app.modules.analytics.support import committing_denials
from app.platform.identity.deps import DB, csrf_protect, require
from app.platform.identity.permissions import Permission, Principal

router = APIRouter(tags=["analytics-dashboard"])

MONTH_PATTERN = r"^\d{4}-\d{2}$"
_read = require_any(Permission.ANALYTICS_READ_TEAM, Permission.ANALYTICS_READ_ALL)
_manage_output = require(Permission.ANALYTICS_PLAN)  # the service also needs read:all


class PointOut(BaseModel):
    month: str  # YYYY-MM
    value: float | None
    suppressed: bool


class IndicatorOut(BaseModel):
    key: str
    label: str
    unit: str
    formula: str
    proxy: bool
    value: float | None
    n: int | None
    suppressed: bool
    previous_year: PointOut
    change: float | None
    trend: list[PointOut]


class OutputPointOut(BaseModel):
    month: str  # YYYY-MM
    value: float | None
    suppressed: bool  # hidden because fewer than k people are behind it
    no_data: bool  # no output entered for the month: no value, nothing made up


class OutputMeasureOut(BaseModel):
    measure: str
    unit: str  # the unit HR entered; the value is this unit per FTE
    value: float | None
    n: int | None
    suppressed: bool
    no_data: bool
    previous_year: OutputPointOut
    change: float | None
    trend: list[OutputPointOut]


class OutputSectionOut(BaseModel):
    label: str
    formula: str
    has_data: bool
    message: str | None  # "No output data entered" when there is nothing to show
    measures: list[OutputMeasureOut]


class ScopeOut(BaseModel):
    kind: str  # company | department | team
    department_id: int | None


class IndicatorsOut(BaseModel):
    month: str
    scope: ScopeOut
    min_group_size: int
    indicators: list[IndicatorOut]
    output: OutputSectionOut | None  # null for a manager: output is entered per department


class CellOut(BaseModel):
    department_id: int | None
    label: str
    value: float | None
    n: int | None
    suppressed: bool


class OutputCellOut(CellOut):
    no_data: bool  # nothing entered, which is not the same as hidden for a small group


class BreakdownOut(BaseModel):
    key: str
    label: str
    unit: str
    formula: str
    by: str
    month: str
    min_group_size: int
    total: CellOut
    cells: list[CellOut]


class OutputEntryIn(BaseModel):
    month: str = Field(pattern=MONTH_PATTERN, description="YYYY-MM")
    department_id: int | None = Field(None, ge=1, description="Empty: the whole company")
    measure: str = Field(min_length=1, max_length=80, description="Free name, e.g. Revenue")
    unit: str = Field(min_length=1, max_length=40, description="Free unit, e.g. TRY or tickets")
    value: Decimal = Field(ge=0, le=Decimal(10**12), max_digits=15, decimal_places=2)


class OutputValueIn(BaseModel):
    value: Decimal = Field(ge=0, le=Decimal(10**12), max_digits=15, decimal_places=2)


class OutputEntryOut(BaseModel):
    id: int
    month: str
    department_id: int | None
    department_name: str | None
    measure: str
    unit: str
    value: float
    updated_at: datetime


class OutputBreakdownOut(BaseModel):
    key: str
    label: str
    unit: str  # the unit HR entered; values are this unit per FTE
    formula: str
    by: str
    month: str
    min_group_size: int
    total: OutputCellOut
    cells: list[OutputCellOut]


class SnapshotIn(BaseModel):
    month: str = Field(pattern=MONTH_PATTERN, description="Finished month, YYYY-MM")


class SnapshotOut(BaseModel):
    month: str
    rows: int
    created: bool


def _point(p: Point) -> PointOut:
    return PointOut(month=format_month(p.month), value=p.value, suppressed=p.suppressed)


def _output_point(p: OutputPoint) -> OutputPointOut:
    return OutputPointOut(
        month=format_month(p.month), value=p.value, suppressed=p.suppressed, no_data=p.no_data
    )


def _output_measure(m: OutputMeasureView) -> OutputMeasureOut:
    return OutputMeasureOut(
        measure=m.measure,
        unit=m.unit,
        value=m.value,
        n=m.n,
        suppressed=m.suppressed,
        no_data=m.no_data,
        previous_year=_output_point(m.previous_year),
        change=m.change,
        trend=[_output_point(t) for t in m.trend],
    )


def _output_section(s: OutputSectionView | None) -> OutputSectionOut | None:
    if s is None:
        return None
    return OutputSectionOut(
        label=s.label,
        formula=s.formula,
        has_data=s.has_data,
        message=s.message,
        measures=[_output_measure(m) for m in s.measures],
    )


def _entry(e: OutputEntryView) -> OutputEntryOut:
    return OutputEntryOut(
        id=e.id,
        month=format_month(e.month),
        department_id=e.department_id,
        department_name=e.department_name,
        measure=e.measure,
        unit=e.unit,
        value=e.value,
        updated_at=e.updated_at,
    )


def _indicator(v: IndicatorView) -> IndicatorOut:
    return IndicatorOut(
        key=v.metric.key,
        label=v.metric.label,
        unit=v.metric.unit,
        formula=v.metric.formula,
        proxy=v.metric.proxy,
        value=v.value,
        n=v.n,
        suppressed=v.suppressed,
        previous_year=_point(v.previous_year),
        change=v.change,
        trend=[_point(t) for t in v.trend],
    )


def _cell(c: Cell) -> CellOut:
    return CellOut(**c.__dict__)


def _output_cell(c: Cell) -> OutputCellOut:
    return OutputCellOut(**c.__dict__)


@router.get("/indicators", response_model=IndicatorsOut)
def indicators(
    department_id: int | None = Query(None, ge=1),
    month: str | None = Query(None, pattern=MONTH_PATTERN, description="YYYY-MM; default now"),
    trend_months: int = Query(TREND_MONTHS_MIN, ge=TREND_MONTHS_MIN, le=TREND_MONTHS_MAX),
    p: Principal = Depends(_read),
    svc: DashboardService = Depends(get_dashboard),
    db: Session = DB,
) -> IndicatorsOut:
    v = committing_denials(db, lambda: svc.indicators(p, month, department_id, trend_months))
    return IndicatorsOut(
        month=format_month(v.month),
        scope=ScopeOut(kind=v.scope.kind, department_id=v.scope.department_id),
        min_group_size=v.min_group_size,
        indicators=[_indicator(i) for i in v.indicators],
        output=_output_section(v.output),
    )


@router.get("/indicators/{key}/breakdown", response_model=BreakdownOut)
def breakdown(
    key: str = Path(min_length=1, max_length=40),
    by: str = Query("department", pattern=r"^department$"),
    month: str | None = Query(None, pattern=MONTH_PATTERN),
    p: Principal = Depends(_read),
    svc: DashboardService = Depends(get_dashboard),
    db: Session = DB,
) -> BreakdownOut:
    v: BreakdownView = committing_denials(db, lambda: svc.breakdown(p, key, month))
    return BreakdownOut(
        key=v.metric.key,
        label=v.metric.label,
        unit=v.metric.unit,
        formula=v.metric.formula,
        by=by,
        month=format_month(v.month),
        min_group_size=v.min_group_size,
        total=_cell(v.total),
        cells=[_cell(c) for c in v.cells],
    )


@router.get("/output-per-fte/breakdown", response_model=OutputBreakdownOut)
def output_breakdown(
    measure: str = Query(min_length=1, max_length=80),
    month: str | None = Query(None, pattern=MONTH_PATTERN),
    p: Principal = Depends(_read),
    svc: DashboardService = Depends(get_dashboard),
    db: Session = DB,
) -> OutputBreakdownOut:
    v: BreakdownView = committing_denials(db, lambda: svc.output_breakdown(p, measure, month))
    return OutputBreakdownOut(
        key=v.metric.key,
        label=v.metric.label,
        unit=v.metric.unit,
        formula=v.metric.formula,
        by="department",
        month=format_month(v.month),
        min_group_size=v.min_group_size,
        total=_output_cell(v.total),
        cells=[_output_cell(c) for c in v.cells],
    )


@router.get("/output-entries", response_model=list[OutputEntryOut])
def list_output_entries(
    p: Principal = Depends(_manage_output),
    svc: DashboardService = Depends(get_dashboard),
    db: Session = DB,
) -> list[OutputEntryOut]:
    return [_entry(e) for e in committing_denials(db, lambda: svc.list_outputs(p))]


@router.post(
    "/output-entries",
    response_model=OutputEntryOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def create_output_entry(
    body: OutputEntryIn,
    p: Principal = Depends(_manage_output),
    svc: DashboardService = Depends(get_dashboard),
    db: Session = DB,
) -> OutputEntryOut:
    return _entry(
        committing_denials(
            db,
            lambda: svc.create_output(
                p, body.month, body.department_id, body.measure, body.unit, body.value
            ),
        )
    )


@router.put(
    "/output-entries/{entry_id}",
    response_model=OutputEntryOut,
    dependencies=[Depends(csrf_protect)],
)
def correct_output_entry(
    body: OutputValueIn,
    entry_id: int = Path(ge=1),
    p: Principal = Depends(_manage_output),
    svc: DashboardService = Depends(get_dashboard),
    db: Session = DB,
) -> OutputEntryOut:
    return _entry(committing_denials(db, lambda: svc.update_output(p, entry_id, body.value)))


@router.delete("/output-entries/{entry_id}", status_code=204, dependencies=[Depends(csrf_protect)])
def delete_output_entry(
    entry_id: int = Path(ge=1),
    p: Principal = Depends(_manage_output),
    svc: DashboardService = Depends(get_dashboard),
    db: Session = DB,
) -> Response:
    committing_denials(db, lambda: svc.delete_output(p, entry_id))
    return Response(status_code=204)


@router.post("/snapshots", response_model=SnapshotOut, dependencies=[Depends(csrf_protect)])
def create_snapshot(
    body: SnapshotIn,
    p: Principal = Depends(require(Permission.ANALYTICS_PLAN)),
    svc: DashboardService = Depends(get_dashboard),
) -> SnapshotOut:
    v = svc.create_snapshot(p, body.month)
    return SnapshotOut(month=format_month(v.month), rows=v.rows, created=v.created)
