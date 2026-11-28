"""Module 3 HR analytics dashboard: HTTP API (presentation; FR-ANALYTICS-301, PDF 3.2.1)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.modules.analytics.dashboard.service import (
    TREND_MONTHS_MAX,
    TREND_MONTHS_MIN,
    BreakdownView,
    Cell,
    DashboardService,
    IndicatorView,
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


class ScopeOut(BaseModel):
    kind: str  # company | department | team
    department_id: int | None


class IndicatorsOut(BaseModel):
    month: str
    scope: ScopeOut
    min_group_size: int
    indicators: list[IndicatorOut]


class CellOut(BaseModel):
    department_id: int | None
    label: str
    value: float | None
    n: int | None
    suppressed: bool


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


class SnapshotIn(BaseModel):
    month: str = Field(pattern=MONTH_PATTERN, description="Finished month, YYYY-MM")


class SnapshotOut(BaseModel):
    month: str
    rows: int
    created: bool


def _point(p: Point) -> PointOut:
    return PointOut(month=format_month(p.month), value=p.value, suppressed=p.suppressed)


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


@router.post("/snapshots", response_model=SnapshotOut, dependencies=[Depends(csrf_protect)])
def create_snapshot(
    body: SnapshotIn,
    p: Principal = Depends(require(Permission.ANALYTICS_PLAN)),
    svc: DashboardService = Depends(get_dashboard),
) -> SnapshotOut:
    v = svc.create_snapshot(p, body.month)
    return SnapshotOut(month=format_month(v.month), rows=v.rows, created=v.created)
