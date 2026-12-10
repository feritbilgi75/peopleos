"""Module 3 attrition prediction: HTTP API (presentation; FR-ANALYTICS-303, PDF 3.2.3).

Every route has a coarse permission check (``require``) and the service checks again.
Denials are audited and committed before the 403. Scores are decision support only.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Path, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.analytics.attrition.fairness import DimensionReport, FairnessReport
from app.modules.analytics.attrition.service import (
    AGE_AUDIT_NOTICE,
    AGE_AUDIT_UNAVAILABLE,
    FAIRNESS_CHECK_NOTICE,
    FAIRNESS_NOTE,
    HUMAN_DECISION_NOTICE,
    NOTE_MAX,
    NOTE_MIN,
    SYNTHETIC_NOTICE,
    AttritionService,
    Factor,
    ReviewView,
    Sources,
    SummaryCell,
    coefficient_table,
    model_card,
)
from app.modules.analytics.models import PaModelRun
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

router = APIRouter(prefix="/attrition", tags=["analytics-attrition"])

Band = Literal["low", "medium", "high"]
Decision = Literal["agree", "disagree", "not_actionable"]


def get_attrition(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> AttritionService:
    return AttritionService(
        db, Sources.from_ports(c.ports, db), audit, c.clock, meta, c.settings.survey_min_group_size
    )


# --- Schemas ------------------------------------------------------------------------------


class AttritionCoefficientOut(BaseModel):
    feature: str
    label: str
    coefficient: float
    odds_ratio_per_sd: float


class AttritionModelCardFeature(BaseModel):
    key: str
    label: str


class AttritionModelCardOut(BaseModel):
    purpose: str
    features: list[AttritionModelCardFeature]
    excluded_data: list[str]
    label: str
    limits: list[str]
    data_label: str


class AttritionModelRunOut(BaseModel):
    id: int
    status: str  # candidate | active | retired
    algorithm: str
    data_label: str
    n_train: int
    n_test: int
    threshold: float
    metrics: dict[str, Any]
    coefficients: list[AttritionCoefficientOut]
    model_card: AttritionModelCardOut
    trained_at: datetime
    trained_by_user_id: int
    activated_at: datetime | None
    notice: str


class FairnessGroupOut(BaseModel):
    label: str
    n: int | None
    rows: int | None
    leavers: int | None
    selection_rate: float | None
    recall: float | None
    suppressed: bool


class FairnessDimensionOut(BaseModel):
    key: str
    label: str
    groups: list[FairnessGroupOut]
    selection_gap: float | None
    recall_gap: float | None
    review_needed: bool
    left_out_people: int = 0  # different people with no usable value, in no group


class AgeAuditOut(BaseModel):
    """The protected-group audit: age band only (gender is not held in the HR data).

    Read-only and for HR admins. The attribute is never a model feature; it is read here to
    measure whether the model treats age groups alike.
    """

    dimensions: list[FairnessDimensionOut]
    review_needed: bool
    unavailable: list[str]
    notice: str


class AttritionFairnessOut(BaseModel):
    """Selection rate and recall per non-protected group, on the model's test split."""

    rows: int
    threshold: float
    min_group_size: int
    max_gap: float
    dimensions: list[FairnessDimensionOut]
    review_needed: bool
    notice: str
    age_audit: AgeAuditOut


class AttritionModelDetailOut(AttritionModelRunOut):
    fairness: AttritionFairnessOut | None


class AttritionActivationOut(BaseModel):
    model: AttritionModelRunOut
    scored: int


class RiskFactorOut(BaseModel):
    feature: str
    label: str
    contribution: float
    text: str


class RiskScoreRowOut(BaseModel):
    employee_id: int
    name: str
    department_id: int | None
    probability: float
    band: str
    top_factor: RiskFactorOut | None


class RiskScorePageOut(BaseModel):
    model_run_id: int
    total: int
    limit: int
    offset: int
    items: list[RiskScoreRowOut]
    notice: str
    human_decision: str


class RiskReviewOut(BaseModel):
    id: int
    decision: str
    note: str
    reviewer_user_id: int
    model_run_id: int
    created_at: datetime


class RiskScoreDetailOut(BaseModel):
    employee_id: int
    name: str
    department_id: int | None
    probability: float
    band: str
    factors: list[RiskFactorOut]
    suggested_action: str | None
    model_run_id: int
    model_auc: float | None
    reviews: list[RiskReviewOut]
    notice: str
    human_decision: str
    fairness_note: str


class RiskReviewIn(BaseModel):
    decision: Decision
    note: str = Field(min_length=NOTE_MIN, max_length=NOTE_MAX)


class RiskSummaryCellOut(BaseModel):
    department_id: int | None
    label: str
    n: int | None
    mean_risk: float | None
    high_risk_share: float | None
    suppressed: bool


class RiskSummaryOut(BaseModel):
    by: str
    model_run_id: int
    min_group_size: int
    total: RiskSummaryCellOut
    cells: list[RiskSummaryCellOut]
    notice: str


def _run(r: PaModelRun) -> AttritionModelRunOut:
    return AttritionModelRunOut(
        id=r.id,
        status=r.status,
        algorithm=r.algorithm,
        data_label=r.data_label,
        n_train=r.n_train,
        n_test=r.n_test,
        threshold=round(r.threshold, 4),
        metrics=r.metrics,
        coefficients=[AttritionCoefficientOut(**c) for c in coefficient_table(r)],
        model_card=AttritionModelCardOut(**model_card(r)),
        trained_at=r.trained_at,
        trained_by_user_id=r.trained_by_user_id,
        activated_at=r.activated_at,
        notice=SYNTHETIC_NOTICE,
    )


def _dimension(d: DimensionReport) -> FairnessDimensionOut:
    return FairnessDimensionOut(
        key=d.key,
        label=d.label,
        groups=[FairnessGroupOut(**g.__dict__) for g in d.groups],
        selection_gap=d.selection_gap,
        recall_gap=d.recall_gap,
        review_needed=d.review_needed,
        left_out_people=d.left_out_people,
    )


def _fairness(f: FairnessReport | None) -> AttritionFairnessOut | None:
    if f is None:
        return None
    return AttritionFairnessOut(
        rows=f.rows,
        threshold=round(f.threshold, 4),
        min_group_size=f.min_group_size,
        max_gap=f.max_gap,
        dimensions=[_dimension(d) for d in f.dimensions],
        review_needed=f.review_needed,
        notice=FAIRNESS_CHECK_NOTICE.format(k=f.min_group_size),
        age_audit=AgeAuditOut(
            dimensions=[_dimension(d) for d in f.audit],
            review_needed=any(d.review_needed for d in f.audit),
            unavailable=list(AGE_AUDIT_UNAVAILABLE),
            notice=AGE_AUDIT_NOTICE.format(k=f.min_group_size, gap=round(f.max_gap * 100)),
        ),
    )


def _factor(f: Factor) -> RiskFactorOut:
    return RiskFactorOut(feature=f.feature, label=f.label, contribution=f.contribution, text=f.text)


def _review(r: ReviewView) -> RiskReviewOut:
    return RiskReviewOut(**r.__dict__)


def _cell(c: SummaryCell) -> RiskSummaryCellOut:
    return RiskSummaryCellOut(**c.__dict__)


_manage = require(Permission.ATTRITION_MODEL_MANAGE)
_read_scores = require(Permission.ATTRITION_READ)


# --- Model management ---------------------------------------------------------------------


@router.post(
    "/models",
    response_model=AttritionModelRunOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def train_model(
    p: Principal = Depends(_manage),
    svc: AttritionService = Depends(get_attrition),
    db: Session = DB,
) -> AttritionModelRunOut:
    return _run(committing_denials(db, lambda: svc.train(p)))


@router.get("/models", response_model=list[AttritionModelRunOut])
def list_models(
    p: Principal = Depends(_manage),
    svc: AttritionService = Depends(get_attrition),
    db: Session = DB,
) -> list[AttritionModelRunOut]:
    return [_run(r) for r in committing_denials(db, lambda: svc.list_models(p))]


@router.get("/models/{run_id}", response_model=AttritionModelDetailOut)
def get_model(
    run_id: int = Path(ge=1),
    p: Principal = Depends(_manage),
    svc: AttritionService = Depends(get_attrition),
    db: Session = DB,
) -> AttritionModelDetailOut:
    def read() -> tuple[PaModelRun, FairnessReport | None]:
        run = svc.get_model(p, run_id)
        return run, svc.fairness(p, run)

    run, fairness = committing_denials(db, read)
    return AttritionModelDetailOut(**_run(run).model_dump(), fairness=_fairness(fairness))


@router.post(
    "/models/{run_id}/activate",
    response_model=AttritionActivationOut,
    dependencies=[Depends(csrf_protect)],
)
def activate_model(
    run_id: int = Path(ge=1),
    p: Principal = Depends(_manage),
    svc: AttritionService = Depends(get_attrition),
    db: Session = DB,
) -> AttritionActivationOut:
    run, scored = committing_denials(db, lambda: svc.activate(p, run_id))
    return AttritionActivationOut(model=_run(run), scored=scored)


@router.post(
    "/models/{run_id}/deactivate",
    response_model=AttritionModelRunOut,
    dependencies=[Depends(csrf_protect)],
)
def deactivate_model(
    run_id: int = Path(ge=1),
    p: Principal = Depends(_manage),
    svc: AttritionService = Depends(get_attrition),
    db: Session = DB,
) -> AttritionModelRunOut:
    return _run(committing_denials(db, lambda: svc.deactivate(p, run_id)))


# --- Department summary (aggregate) -------------------------------------------------------


@router.get("/summary", response_model=RiskSummaryOut)
def summary(
    by: str = Query("department", pattern=r"^department$"),
    p: Principal = Depends(require(Permission.ANALYTICS_READ_ALL)),
    svc: AttritionService = Depends(get_attrition),
    db: Session = DB,
) -> RiskSummaryOut:
    v = committing_denials(db, lambda: svc.summary(p))
    return RiskSummaryOut(
        by=by,
        model_run_id=v.model_run_id,
        min_group_size=v.min_group_size,
        total=_cell(v.total),
        cells=[_cell(c) for c in v.cells],
        notice=SYNTHETIC_NOTICE,
    )


# --- Individual scores (HR admin only) ----------------------------------------------------


@router.get("/scores", response_model=RiskScorePageOut)
def list_scores(
    department_id: int | None = Query(None, ge=1),
    band: Band | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    p: Principal = Depends(_read_scores),
    svc: AttritionService = Depends(get_attrition),
    db: Session = DB,
) -> RiskScorePageOut:
    v = committing_denials(
        db,
        lambda: svc.list_scores(
            p, department_id=department_id, band=band, limit=limit, offset=offset
        ),
    )
    return RiskScorePageOut(
        model_run_id=v.model_run_id,
        total=v.total,
        limit=limit,
        offset=offset,
        items=[
            RiskScoreRowOut(
                employee_id=i.employee_id,
                name=i.name,
                department_id=i.department_id,
                probability=i.probability,
                band=i.band,
                top_factor=_factor(i.top_factor) if i.top_factor else None,
            )
            for i in v.items
        ],
        notice=SYNTHETIC_NOTICE,
        human_decision=HUMAN_DECISION_NOTICE,
    )


@router.get("/scores/{employee_id}", response_model=RiskScoreDetailOut)
def score_detail(
    employee_id: int = Path(ge=1),
    p: Principal = Depends(_read_scores),
    svc: AttritionService = Depends(get_attrition),
    db: Session = DB,
) -> RiskScoreDetailOut:
    v = committing_denials(db, lambda: svc.score_detail(p, employee_id))
    return RiskScoreDetailOut(
        employee_id=v.employee_id,
        name=v.name,
        department_id=v.department_id,
        probability=v.probability,
        band=v.band,
        factors=[_factor(f) for f in v.factors],
        suggested_action=v.suggested_action,
        model_run_id=v.model_run_id,
        model_auc=v.model_auc,
        reviews=[_review(r) for r in v.reviews],
        notice=SYNTHETIC_NOTICE,
        human_decision=HUMAN_DECISION_NOTICE,
        fairness_note=FAIRNESS_NOTE,
    )


@router.post(
    "/scores/{employee_id}/reviews",
    response_model=RiskReviewOut,
    status_code=201,
    dependencies=[Depends(csrf_protect)],
)
def add_review(
    body: RiskReviewIn,
    employee_id: int = Path(ge=1),
    p: Principal = Depends(_read_scores),
    svc: AttritionService = Depends(get_attrition),
    db: Session = DB,
) -> RiskReviewOut:
    return _review(
        committing_denials(db, lambda: svc.add_review(p, employee_id, body.decision, body.note))
    )
