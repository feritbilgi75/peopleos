"""Module 3 attrition prediction: application service (no FastAPI imports).

MODULE3_PLAN.md section 3.3, PDF 3.2.3. The service trains a pure-Python logistic
regression on past voluntary leavers, keeps one active model, scores the people employed
today and records human reviews.

Rules kept here:

- A score is decision support only. Nothing acts on it automatically. An HR admin writes
  a review (decision plus note) before anyone acts.
- Individual scores need ``attrition:read`` (HR admin only). Managers and employees never
  see them. Every list and detail view is audited; score values never enter the audit
  payload or the logs.
- The department summary needs ``analytics:read:all`` and hides groups below ``k``.
- Activation is refused when test AUC is below 0.60. At most one model is active: the
  partial unique index on ``pa_model_run`` plus a check here.
- One training at a time per process: a second request gets 409.
"""

from __future__ import annotations

import math
import threading
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.analytics.attrition.fairness import (
    TENURE_BANDS,
    Case,
    FairnessReport,
    fairness_report,
    tenure_band,
)
from app.modules.analytics.attrition.features import (
    FEATURES,
    LABELS,
    Row,
    build_rows,
    guard_features,
    snapshot_dates,
)
from app.modules.analytics.attrition.ml import (
    ALGORITHM,
    AUC_FLOOR,
    ActivationRefused,
    NotEnoughLeavers,
    TrainedModel,
    check_activation,
    contributions,
    fit_model,
    odds_ratios,
    split_groups,
    top_factors,
)
from app.modules.analytics.attrition.repository import (
    ACTIVE,
    CANDIDATE,
    RETIRED,
    AttritionRepository,
)
from app.modules.analytics.domain import SYNTHETIC, add_months, suppress_cells
from app.modules.analytics.models import PaModelRun, PaRiskReview
from app.modules.analytics.support import deny, record
from app.modules.core_hr.ports import (
    AGE_BANDS,
    AbsenceRecords,
    CoreHRDirectory,
    EmploymentHistory,
    EmploymentSpellDTO,
    PayrollAggregates,
)
from app.modules.talent.ports import PerformanceFacts
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Permission, Principal

if TYPE_CHECKING:
    from app.container import Ports

# --- Audit events (no score values, no note text) -------------------------------------

MODEL_TRAINED = "attrition.model_trained"
MODEL_ACTIVATED = "attrition.model_activated"
FAIRNESS_AUDITED = "attrition.fairness_audited"
MODEL_DEACTIVATED = "attrition.model_deactivated"
SCORES_LISTED = "attrition.scores_listed"
SCORE_VIEWED = "attrition.score_viewed"
REVIEW_RECORDED = "attrition.review_recorded"
RISK_VIEWED = "analytics.risk_viewed"  # department summary

# --- Texts shown with every score -----------------------------------------------------

SYNTHETIC_NOTICE = "Trained on synthetic demo data. These numbers say nothing about real people."
HUMAN_DECISION_NOTICE = (
    "This score is decision support only. It never triggers an action. "
    "An HR admin reviews it and decides."
)
FAIRNESS_NOTE = (
    "The model never uses age, gender, nationality, health, family or other protected data. "
    "Tenure can still relate to age, and absence to health or caring duties. "
    "Do not treat anyone differently because of a score."
)
FAIRNESS_CHECK_NOTICE = (
    "The main check groups people by department and by time in the company. The model does "
    "not use age, gender or other protected data. Groups with fewer than {k} people are "
    "hidden. A large gap is a reason to look closer, not a verdict, and nothing acts on it "
    "automatically."
)
AGE_AUDIT_NOTICE = (
    "Audit by age band. The model never uses age: it is not a model feature and it does not "
    "enter any score. Age is read here only to audit the model, because a gap between age "
    "groups cannot be measured without knowing each person's age group. The block is "
    "read-only, shown to HR admins only, and every view is written to the audit log without "
    "any personal value. Only the band reaches this report, never a birth date. The band is "
    "the age on the audit date, or on the last day at work for someone who left. Groups with "
    "fewer than {k} people are hidden. A gap of more than {gap} points is a reason to look "
    "closer, not a verdict, and nothing acts on it automatically."
)
AGE_AUDIT_UNAVAILABLE = (
    "Gender is not held in the HR data, so it cannot be audited. People without a usable "
    "birth date are left out and counted.",
)
AGE_AUDIT_KEY = "age_band"
EXCLUDED_DATA = (
    "age and birth date",
    "gender",
    "nationality and ethnicity",
    "religion",
    "marital status and family",
    "health, pregnancy and disability",
    "home city and phone",
    "survey answers",
)
SUPPORTIVE_ACTIONS = {
    "tenure_months": "Check in on onboarding and early support.",
    "months_since_pay_change": "Review whether a pay review is due under the normal policy.",
    "compa_ratio": "Compare pay with the grade range under the normal pay policy.",
    "last_rating": "Offer a development conversation and support with goals.",
    "unplanned_absence_days_12m": (
        "Ask, in a supportive way, whether workload or wellbeing support would help."
    ),
    "manager_span": "Check whether the manager has enough time for each team member.",
    "team_leaver_rate_12m": "Look at the team as a whole, not only at this person.",
}
SUGGESTION_PREFIX = "A possible supportive step, for a human to decide on: "

DECISIONS = ("agree", "disagree", "not_actionable")
NOTE_MIN, NOTE_MAX = 10, 1000
BANDS = ("low", "medium", "high")

_TRAINING = threading.Lock()  # one training per process; a second request gets 409


class NotEnoughData(AppError):
    status_code = 422
    code = "not_enough_leavers"


class InvalidReview(AppError):
    status_code = 422
    code = "invalid_review"


class NoActiveModel(Conflict):
    code = "no_active_model"


# --- Sources --------------------------------------------------------------------------


@dataclass(frozen=True)
class Sources:
    """The ports attrition reads. Built per request from ``container.Ports``."""

    directory: CoreHRDirectory
    history: EmploymentHistory
    absence: AbsenceRecords
    payroll: PayrollAggregates
    reviews: PerformanceFacts

    @classmethod
    def from_ports(cls, ports: Ports, db: Session) -> Sources:
        return cls(
            directory=ports.core_hr(db),
            history=ports.employment_history(db),
            absence=ports.absence(db),
            payroll=ports.payroll_aggregates(db),
            reviews=ports.performance_facts(db),
        )


def _active_on(s: EmploymentSpellDTO, d: date) -> bool:
    return s.hire_date <= d and (s.termination_date is None or s.termination_date > d)


def collect_rows(
    src: Sources, snapshots: Sequence[date], today: date, *, labelled: bool
) -> list[Row]:
    """Feature rows for each snapshot. One bulk read per port, plus one pay read per
    snapshot. Spells run to ``today`` so labels can see exits after a snapshot."""
    first = add_months(min(snapshots), -12)
    last = max(snapshots)
    spells = src.history.spells(start=first, end=today)
    absences = src.absence.monthly_absence(start=first, end=last)
    ratings = [
        (r.employee_id, cycle_end, r.overall)
        for cycle_id, _name, _start, cycle_end in src.reviews.released_cycles()
        if cycle_end <= last
        for r in src.reviews.ratings(cycle_id)
    ]
    rows: list[Row] = []
    for snap in snapshots:
        ids = sorted({s.employee_id for s in spells if _active_on(s, snap)})
        pay = src.payroll.pay_features(as_of=snap, employee_ids=ids)
        rows.extend(build_rows(snap, spells, pay, absences, ratings, labelled=labelled))
    return rows


# --- Views ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Factor:
    feature: str
    label: str
    contribution: float  # push on the log-odds; positive raises the score
    text: str


@dataclass(frozen=True)
class ReviewView:
    id: int
    decision: str
    note: str
    reviewer_user_id: int
    model_run_id: int
    created_at: Any


@dataclass(frozen=True)
class ScoreRow:
    employee_id: int
    name: str
    department_id: int | None
    probability: float
    band: str
    top_factor: Factor | None


@dataclass(frozen=True)
class ScorePage:
    model_run_id: int
    total: int
    items: list[ScoreRow]


@dataclass(frozen=True)
class ScoreDetail:
    employee_id: int
    name: str
    department_id: int | None
    probability: float
    band: str
    factors: list[Factor]
    suggested_action: str | None
    model_run_id: int
    model_auc: float | None
    reviews: list[ReviewView]


@dataclass(frozen=True)
class SummaryCell:
    department_id: int | None
    label: str
    n: int | None
    mean_risk: float | None
    high_risk_share: float | None
    suppressed: bool


@dataclass(frozen=True)
class SummaryView:
    model_run_id: int
    min_group_size: int
    total: SummaryCell
    cells: list[SummaryCell]


def band_for(probability: float, threshold: float, base_rate: float) -> str:
    """``high`` at or above the F1 threshold, ``medium`` at or above the base rate."""
    if probability >= threshold:
        return "high"
    if probability >= min(base_rate, threshold):
        return "medium"
    return "low"


def factor_text(feature: str, contribution: float) -> str:
    label = LABELS[feature]
    if contribution >= 0:
        return f"{label}: raises the score compared with an average person."
    return f"{label}: lowers the score compared with an average person."


def factors_from(stored: Sequence[dict[str, Any]], n: int = 3) -> list[Factor]:
    top = top_factors([c["feature"] for c in stored], [float(c["contribution"]) for c in stored], n)
    return [Factor(f, LABELS[f], round(v, 4), factor_text(f, v)) for f, v in top]


def suggested_action(band: str, factors: Sequence[Factor]) -> str | None:
    """Only for ``high``. Supportive, and always for a human to decide on."""
    if band != "high":
        return None
    raising = [f for f in factors if f.contribution > 0]
    step = SUPPORTIVE_ACTIONS[raising[0].feature] if raising else "Hold a supportive check-in."
    return SUGGESTION_PREFIX + step


def model_card(run: PaModelRun) -> dict[str, Any]:
    return {
        "purpose": (
            "Estimate the chance of a voluntary exit within 12 months, "
            "to support a human HR review."
        ),
        "features": [{"key": f, "label": LABELS.get(f, f)} for f in run.features],
        "excluded_data": list(EXCLUDED_DATA),
        "label": "1 if the person left voluntarily within 12 months after a snapshot date.",
        "limits": [
            SYNTHETIC_NOTICE,
            "Tenure can correlate with age; absence can correlate with health or caring duties.",
            "Age is read only by the fairness audit, as a band, to check the model. "
            "It is never a model input.",
            "Scores are not shown to managers or employees and are never exported.",
            f"Activation needs a test AUC of at least {AUC_FLOOR:.2f}.",
        ],
        "data_label": run.data_label,
    }


# --- Service --------------------------------------------------------------------------


class AttritionService:
    def __init__(
        self,
        db: Session,
        src: Sources,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
        min_group_size: int,
    ) -> None:
        self._db = db
        self._src = src
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._k = min_group_size
        self._repo = AttritionRepository(db)

    # --- guards ---

    def _need(self, p: Principal, permission: Permission, target: str) -> None:
        """Resource-level check, behind the API's ``require``. Never trust the route."""
        if not p.has(permission):
            raise deny(self._audit, self._meta, p, target, "missing_permission")

    def _today(self) -> date:
        return self._clock.now().date()

    def _active(self) -> PaModelRun:
        run = self._repo.active_run()
        if run is None:
            raise NoActiveModel("No active attrition model. An HR admin must activate one.")
        return run

    # --- model management ---

    def train(self, p: Principal) -> PaModelRun:
        self._need(p, Permission.ATTRITION_MODEL_MANAGE, "attrition:models")
        if not _TRAINING.acquire(blocking=False):
            raise Conflict("A training run is already in progress.", code="training_in_progress")
        try:
            run = self._train(p.user_id)
        finally:
            _TRAINING.release()
        record(
            self._audit,
            self._meta,
            p,
            MODEL_TRAINED,
            f"attrition:model:{run.id}",
            {"model_run_id": run.id, "n_train": run.n_train, "n_test": run.n_test},
        )
        return run

    def _train(self, user_id: int) -> PaModelRun:
        guard_features(FEATURES)
        today = self._today()
        rows = collect_rows(self._src, snapshot_dates(today), today, labelled=True)
        try:
            model = fit_model(
                FEATURES,
                [r.values for r in rows],
                [r.label or 0 for r in rows],
                [r.employee_id for r in rows],
            )
        except NotEnoughLeavers as exc:
            raise NotEnoughData("Not enough leavers to train (at least 50 needed).") from exc
        return self._repo.add_run(self._run_row(model, user_id))

    def _run_row(self, model: TrainedModel, user_id: int) -> PaModelRun:
        return PaModelRun(
            status=CANDIDATE,
            algorithm=ALGORITHM,
            seed=model.seed,
            features=list(model.features),
            means=list(model.means),
            stds=list(model.stds),
            coefficients=list(model.coefficients),
            intercept=model.intercept,
            threshold=model.threshold,
            metrics=model.metrics,
            n_train=model.n_train,
            n_test=model.n_test,
            data_label=SYNTHETIC,
            trained_at=self._clock.now(),
            trained_by_user_id=user_id,
        )

    def list_models(self, p: Principal) -> list[PaModelRun]:
        self._need(p, Permission.ATTRITION_MODEL_MANAGE, "attrition:models")
        return self._repo.runs()

    def get_model(self, p: Principal, run_id: int) -> PaModelRun:
        self._need(p, Permission.ATTRITION_MODEL_MANAGE, "attrition:models")
        run = self._repo.run(run_id)
        if run is None:
            raise NotFound("Model run not found.")
        return run

    def fairness(self, p: Principal, run: PaModelRun) -> FairnessReport | None:
        """Read-only group check of ``run`` on its held-out test split.

        Rows are rebuilt from today's data with the run's own seed, so the split matches
        training as long as the workforce data has not changed since. The main groups are the
        department and a tenure band. The protected-group audit adds the age band: it is read
        through the ``EmploymentHistory`` port as a band only, used for this report and
        nothing else, and the view is audited without any value. ``None`` when there are no
        test rows.
        """
        self._need(p, Permission.ATTRITION_MODEL_MANAGE, f"attrition:model:{run.id}")
        model = self._model(run)
        today = self._today()
        snaps = snapshot_dates(today)
        rows = collect_rows(self._src, snaps, today, labelled=True)
        test = split_groups([r.employee_id for r in rows], seed=run.seed)
        rows = [r for r in rows if r.employee_id in test]
        if not rows:
            return None
        spells = self._src.history.spells(start=add_months(min(snaps), -12), end=today)
        dept_at = {
            (s.employee_id, snap): s.department_id
            for snap in snaps
            for s in spells
            if _active_on(s, snap)
        }
        names = {d.id: d.name for d in self._src.directory.departments()}
        tenure_at = FEATURES.index("tenure_months")
        age_of = self._src.history.age_bands(as_of=today)
        by_dept: list[Case] = []
        by_tenure: list[Case] = []
        by_age: list[Case] = []
        no_age: set[int] = set()
        for r in rows:
            score = model.probability(r.values)
            label = r.label or 0
            dept = dept_at.get((r.employee_id, r.snapshot))
            if dept is not None:
                by_dept.append(
                    Case(names.get(dept, f"Department {dept}"), score, label, r.employee_id)
                )
            band = tenure_band(r.values[tenure_at])
            if band is not None:
                by_tenure.append(Case(band, score, label, r.employee_id))
            age = age_of.get(r.employee_id)
            if age is None:
                no_age.add(r.employee_id)
            else:
                by_age.append(Case(age, score, label, r.employee_id))
        report = fairness_report(
            [
                ("department", "Department", by_dept, ()),
                ("tenure_band", "Time in the company", by_tenure, [b for b, _ in TENURE_BANDS]),
            ],
            run.threshold,
            min_group_size=self._k,
            audit=[(AGE_AUDIT_KEY, "Age band", by_age, AGE_BANDS, len(no_age))],
        )
        record(
            self._audit,
            self._meta,
            p,
            FAIRNESS_AUDITED,
            f"attrition:model:{run.id}",
            # The attribute's name and the model id only: no band, no count, no person.
            {"model_run_id": run.id, "attribute": AGE_AUDIT_KEY, "purpose": "fairness_audit"},
        )
        return report

    def activate(self, p: Principal, run_id: int) -> tuple[PaModelRun, int]:
        """Make ``run_id`` the one active model and score everyone employed today."""
        self._need(p, Permission.ATTRITION_MODEL_MANAGE, f"attrition:model:{run_id}")
        run = self._repo.run(run_id)
        if run is None:
            raise NotFound("Model run not found.")
        auc = run.metrics.get("auc")
        try:
            check_activation(float(auc) if isinstance(auc, int | float) else None)
        except ActivationRefused as exc:
            raise Conflict(
                f"Test AUC is below {AUC_FLOOR:.2f}. This model cannot be activated.",
                code="auc_below_floor",
            ) from exc
        if run.status != ACTIVE:
            current = self._repo.active_run()
            try:
                if current is not None:
                    current.status = RETIRED
                    self._repo.flush()
                run.status = ACTIVE
                run.activated_at = self._clock.now()
                self._repo.flush()
            except IntegrityError as exc:
                raise Conflict(
                    "Another model was activated at the same time.", code="activation_conflict"
                ) from exc
        scored = self._score(run)
        record(
            self._audit,
            self._meta,
            p,
            MODEL_ACTIVATED,
            f"attrition:model:{run.id}",
            {"model_run_id": run.id, "scored": scored},
        )
        return run, scored

    def deactivate(self, p: Principal, run_id: int) -> PaModelRun:
        self._need(p, Permission.ATTRITION_MODEL_MANAGE, f"attrition:model:{run_id}")
        run = self._repo.run(run_id)
        if run is None:
            raise NotFound("Model run not found.")
        if run.status == ACTIVE:
            run.status = RETIRED
            self._repo.flush()
            record(
                self._audit,
                self._meta,
                p,
                MODEL_DEACTIVATED,
                f"attrition:model:{run.id}",
                {"model_run_id": run.id},
            )
        return run

    def _model(self, run: PaModelRun) -> TrainedModel:
        return TrainedModel(
            features=tuple(run.features),
            means=tuple(run.means),
            stds=tuple(run.stds),
            coefficients=tuple(run.coefficients),
            intercept=run.intercept,
            threshold=run.threshold,
            metrics=run.metrics,
            n_train=run.n_train,
            n_test=run.n_test,
            seed=run.seed,
        )

    def _score(self, run: PaModelRun) -> int:
        """Score everyone employed today with ``run``. Replaces earlier scores of it."""
        model = self._model(run)
        today = self._today()
        rows = collect_rows(self._src, [today], today, labelled=False)
        base = float(run.metrics.get("train_base_rate") or run.metrics.get("base_rate") or 0.0)
        now = self._clock.now()
        out = []
        for r in rows:
            z = model.standardise(r.values)
            contrib = contributions(model.coefficients, z)
            prob = model.probability(r.values)
            out.append(
                {
                    "employee_id": r.employee_id,
                    "probability": prob,
                    "band": band_for(prob, run.threshold, base),
                    "contributions": [
                        {"feature": f, "contribution": round(c, 6)}
                        for f, c in zip(model.features, contrib, strict=True)
                    ],
                    "scored_at": now,
                }
            )
        return self._repo.replace_scores(run.id, out)

    # --- reading scores ---

    def _departments_today(self) -> dict[int, int]:
        today = self._today()
        return {
            s.employee_id: s.department_id
            for s in self._src.history.spells(start=today, end=today)
            if _active_on(s, today)
        }

    def summary(self, p: Principal) -> SummaryView:
        """Mean risk and high-risk share per department, k-suppressed."""
        self._need(p, Permission.ANALYTICS_READ_ALL, "attrition:summary")
        run = self._active()
        dept_of = self._departments_today()
        names = {d.id: d.name for d in self._src.directory.departments()}
        # (employee_id, probability, band) columns only; contributions are not needed here.
        groups: dict[int, list[tuple[int, float, str]]] = {d: [] for d in names}
        scores = [s for s in self._repo.score_rows(run.id) if s[0] in dept_of]
        for s in scores:
            groups.setdefault(dept_of[s[0]], []).append(s)
        hidden, total_ok = suppress_cells(
            {d: len(v) for d, v in groups.items()}, self._k, total_shown=True
        )

        def cell(
            dept: int | None, label: str, items: list[tuple[int, float, str]], shown: bool
        ) -> SummaryCell:
            if not shown or not items:
                return SummaryCell(dept, label, None, None, None, True)
            mean = math.fsum(prob for _e, prob, _b in items) / len(items)
            high = sum(1 for _e, _p, b in items if b == "high") / len(items)
            return SummaryCell(dept, label, len(items), round(mean, 4), round(high, 4), False)

        total = cell(None, "Company", scores, total_ok and len(scores) >= self._k)
        cells = [
            cell(
                d,
                names.get(d, f"Department {d}"),
                groups[d],
                d not in hidden and len(groups[d]) >= self._k,
            )
            for d in sorted(groups)
        ]
        record(
            self._audit,
            self._meta,
            p,
            RISK_VIEWED,
            "attrition:summary",
            {"by": "department", "model_run_id": run.id},
        )
        return SummaryView(run.id, self._k, total, cells)

    def _name(self, employee_id: int) -> str:
        e = self._src.directory.get(employee_id)
        return f"{e.first_name} {e.last_name}" if e else f"Employee {employee_id}"

    def list_scores(
        self,
        p: Principal,
        *,
        department_id: int | None,
        band: str | None,
        limit: int,
        offset: int,
    ) -> ScorePage:
        self._need(p, Permission.ATTRITION_READ, "attrition:scores")
        run = self._active()
        dept_of = self._departments_today()
        # Filter on plain columns; read the contributions of the shown page only.
        rows = [
            (employee_id, prob, b)
            for employee_id, prob, b in self._repo.score_rows(run.id)
            if (department_id is None or dept_of.get(employee_id) == department_id)
            and (band is None or b == band)
        ]
        page = rows[offset : offset + limit]
        stored = self._repo.contributions_of(run.id, (e for e, _p, _b in page))
        # One read for the page's names, not one per row (QA-PERF-004).
        names = {
            e.id: f"{e.first_name} {e.last_name}"
            for e in self._src.directory.get_many(e for e, _p, _b in page)
        }
        items = []
        for employee_id, prob, b in page:
            factors = factors_from(stored[employee_id], 1)
            items.append(
                ScoreRow(
                    employee_id,
                    names.get(employee_id, f"Employee {employee_id}"),
                    dept_of.get(employee_id),
                    round(prob, 4),
                    b,
                    factors[0] if factors else None,
                )
            )
        record(
            self._audit,
            self._meta,
            p,
            SCORES_LISTED,
            "attrition:scores",
            {
                "department_id": department_id,
                "band": band,
                "count": len(items),
                "model_run_id": run.id,
            },
        )
        return ScorePage(run.id, len(rows), items)

    def score_detail(self, p: Principal, employee_id: int) -> ScoreDetail:
        target = f"attrition:score:{employee_id}"
        self._need(p, Permission.ATTRITION_READ, target)
        run = self._active()
        s = self._repo.score(run.id, employee_id)
        if s is None:
            raise NotFound("No score for this employee.")
        factors = factors_from(s.contributions)
        record(
            self._audit,
            self._meta,
            p,
            SCORE_VIEWED,
            target,
            {"employee_id": employee_id, "model_run_id": run.id},
        )
        auc = run.metrics.get("auc")
        return ScoreDetail(
            employee_id=employee_id,
            name=self._name(employee_id),
            department_id=self._departments_today().get(employee_id),
            probability=round(s.probability, 4),
            band=s.band,
            factors=factors,
            suggested_action=suggested_action(s.band, factors),
            model_run_id=run.id,
            model_auc=float(auc) if isinstance(auc, int | float) else None,
            reviews=[_review(r) for r in self._repo.reviews(employee_id)],
        )

    def add_review(self, p: Principal, employee_id: int, decision: str, note: str) -> ReviewView:
        target = f"attrition:score:{employee_id}"
        self._need(p, Permission.ATTRITION_READ, target)
        if decision not in DECISIONS:
            raise InvalidReview("Decision must be agree, disagree or not_actionable.")
        text = note.strip()
        if not NOTE_MIN <= len(text) <= NOTE_MAX:
            raise InvalidReview(f"The note must be {NOTE_MIN} to {NOTE_MAX} characters.")
        run = self._active()
        if self._repo.score(run.id, employee_id) is None:
            raise NotFound("No score for this employee.")
        review = self._repo.add_review(
            run_id=run.id,
            employee_id=employee_id,
            reviewer_user_id=p.user_id,
            decision=decision,
            note=text,
            created_at=self._clock.now(),
        )
        record(
            self._audit,
            self._meta,
            p,
            REVIEW_RECORDED,
            target,
            {"employee_id": employee_id, "decision": decision, "review_id": review.id},
        )
        return _review(review)


def _review(r: PaRiskReview) -> ReviewView:
    return ReviewView(r.id, r.decision, r.note, r.reviewer_user_id, r.model_run_id, r.created_at)


def coefficient_table(run: PaModelRun) -> list[dict[str, Any]]:
    """Global explanation: standardised coefficient and odds ratio per 1 SD."""
    return [
        {
            "feature": f,
            "label": LABELS.get(f, f),
            "coefficient": round(c, 4),
            "odds_ratio_per_sd": round(o, 4),
        }
        for f, c, o in zip(
            run.features, run.coefficients, odds_ratios(run.coefficients), strict=True
        )
    ]
