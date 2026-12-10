"""Module 3 workforce planning and scenarios: HTTP API (presentation).

FR-ANALYTICS-302 (forecasts, PDF 3.2.2) and FR-ANALYTICS-305 (scenarios, PDF 3.2.5).
Each route needs its role permission (``require``) and then passes the resource policy in
the service. A refused call writes ``access.denied`` and commits it before the 403.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, Header, Path, Query, Response
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.analytics.planning.schemas import (
    ComparisonOut,
    ForecastIn,
    ForecastListItemOut,
    ForecastOut,
    ForecastSaveIn,
    SavedForecastOut,
    ScenarioIn,
    ScenarioListItemOut,
    ScenarioOut,
    ScenarioResultOut,
    SimulateIn,
)
from app.modules.analytics.planning.service import (
    PlanningService,
    PlanningSources,
    SavedForecast,
    ScenarioView,
)
from app.modules.analytics.support import committing_denials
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

router = APIRouter(tags=["analytics-planning"])

_read_all = require(Permission.ANALYTICS_READ_ALL)
_cost = require(Permission.ANALYTICS_COST_READ)
_plan = require(Permission.ANALYTICS_PLAN)
IDS_PATTERN = re.compile(r"^\d+(,\d+){0,9}$")


def get_planning(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> PlanningService:
    return PlanningService(
        db,
        PlanningSources.from_ports(c.ports, db),
        audit,
        c.clock,
        meta,
        c.settings.survey_min_group_size,
    )


def _saved(s: SavedForecast) -> SavedForecastOut:
    return SavedForecastOut(
        **s.body,
        id=s.id,
        name=s.name,
        created_at=s.created_at,
        created_by_user_id=s.created_by_user_id,
        already_saved=s.already_saved,
    )


def _scenario(v: ScenarioView) -> ScenarioOut:
    return ScenarioOut.model_validate(v, from_attributes=True)


# --- Forecasts (PDF 3.2.2) --------------------------------------------------------------------


@router.post("/forecasts/preview", response_model=ForecastOut, dependencies=[Depends(csrf_protect)])
def preview_forecast(
    body: ForecastIn,
    p: Principal = Depends(_read_all),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> ForecastOut:
    return ForecastOut.model_validate(committing_denials(db, lambda: svc.preview(p, body.params())))


@router.post(
    "/forecasts",
    response_model=SavedForecastOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def save_forecast(
    body: ForecastSaveIn,
    response: Response,
    idempotency_key: str | None = Header(
        None, alias="Idempotency-Key", min_length=8, max_length=64
    ),
    p: Principal = Depends(_plan),
    _r: Principal = Depends(_read_all),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> SavedForecastOut:
    """201 for a new run. 200 with ``already_saved`` when the same forecast was saved before."""
    saved = committing_denials(
        db, lambda: svc.save_forecast(p, body.name, body.params(), idempotency_key)
    )
    if saved.already_saved:
        response.status_code = 200
    return _saved(saved)


@router.get("/forecasts", response_model=list[ForecastListItemOut])
def list_forecasts(
    limit: int = Query(50, ge=1, le=200),
    p: Principal = Depends(_read_all),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> list[ForecastListItemOut]:
    items = committing_denials(db, lambda: svc.list_forecasts(p, limit))
    return [ForecastListItemOut.model_validate(i, from_attributes=True) for i in items]


@router.get("/forecasts/{forecast_id}", response_model=SavedForecastOut)
def get_forecast(
    forecast_id: int = Path(ge=1),
    p: Principal = Depends(_read_all),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> SavedForecastOut:
    return _saved(committing_denials(db, lambda: svc.get_forecast(p, forecast_id)))


# --- Scenarios (PDF 3.2.5) --------------------------------------------------------------------


@router.post(
    "/scenarios/simulate", response_model=ScenarioResultOut, dependencies=[Depends(csrf_protect)]
)
def simulate_scenario(
    body: SimulateIn,
    p: Principal = Depends(_read_all),
    _c: Principal = Depends(_cost),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> ScenarioResultOut:
    result = committing_denials(db, lambda: svc.simulate(p, body.levers.levers()))
    return ScenarioResultOut.model_validate(result)


@router.post(
    "/scenarios", response_model=ScenarioOut, status_code=201, dependencies=[Depends(csrf_protect)]
)
def save_scenario(
    body: ScenarioIn,
    p: Principal = Depends(_plan),
    _c: Principal = Depends(_cost),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> ScenarioOut:
    v = committing_denials(db, lambda: svc.save_scenario(p, body.name, body.levers.levers()))
    return _scenario(v)


@router.get("/scenarios", response_model=list[ScenarioListItemOut])
def list_scenarios(
    limit: int = Query(100, ge=1, le=200),
    p: Principal = Depends(_read_all),
    _c: Principal = Depends(_cost),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> list[ScenarioListItemOut]:
    rows = committing_denials(db, lambda: svc.list_scenarios(p, limit))
    return [
        ScenarioListItemOut(
            id=v.id,
            name=v.name,
            as_of=v.as_of,
            owner_user_id=v.owner_user_id,
            owner_name=v.owner_name,
            updated_at=v.updated_at,
            can_edit=v.can_edit,
            lever_kinds=[k for k, rows_ in v.levers.items() if rows_],
            headcount_delta=v.result["deltas"]["headcount_end"],
            cost_delta=v.result["deltas"]["cost_12_months"],
        )
        for v in rows
    ]


@router.get("/scenarios/compare", response_model=ComparisonOut)
def compare_scenarios(
    ids: str = Query(pattern=IDS_PATTERN.pattern, description="2 to 4 ids, comma separated"),
    p: Principal = Depends(_read_all),
    _c: Principal = Depends(_cost),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> ComparisonOut:
    wanted = [int(x) for x in ids.split(",")]
    result = committing_denials(db, lambda: svc.compare(p, wanted))
    return ComparisonOut.model_validate(result, from_attributes=True)


@router.get("/scenarios/{scenario_id}", response_model=ScenarioOut)
def get_scenario(
    scenario_id: int = Path(ge=1),
    p: Principal = Depends(_read_all),
    _c: Principal = Depends(_cost),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> ScenarioOut:
    return _scenario(committing_denials(db, lambda: svc.get_scenario(p, scenario_id)))


@router.put(
    "/scenarios/{scenario_id}", response_model=ScenarioOut, dependencies=[Depends(csrf_protect)]
)
def update_scenario(
    body: ScenarioIn,
    scenario_id: int = Path(ge=1),
    p: Principal = Depends(_plan),
    _c: Principal = Depends(_cost),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> ScenarioOut:
    v = committing_denials(
        db, lambda: svc.update_scenario(p, scenario_id, body.name, body.levers.levers())
    )
    return _scenario(v)


@router.delete("/scenarios/{scenario_id}", status_code=204, dependencies=[Depends(csrf_protect)])
def delete_scenario(
    scenario_id: int = Path(ge=1),
    p: Principal = Depends(_plan),
    svc: PlanningService = Depends(get_planning),
    db: Session = DB,
) -> Response:
    committing_denials(db, lambda: svc.delete_scenario(p, scenario_id))
    return Response(status_code=204)
