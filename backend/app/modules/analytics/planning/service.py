"""Module 3 planning: application service (no FastAPI imports; MODULE3_PLAN.md 3.2 and 3.5).

Reads Modules 1 and 2 through their ports only (ADR-012), one bulk call per source, then
works in memory. Formulas live in ``forecast.py``, ``staffing.py`` and ``scenario.py``;
indicator values come from the dashboard's ``metrics.py``, so a forecast starts from the same
numbers the dashboard shows. Privacy gates:

1. Small groups: a department series is used only when every history month passes the
   dashboard's rule (``evaluate_breakdown``: at least ``k`` people, plus complementary
   suppression). Otherwise the request is refused with 422.
2. Pay-based numbers need ``analytics:cost:read``. Without it they are left out or refused.
3. Scenario results hide per-department numbers of small (or complementary) groups.
"""

from __future__ import annotations

import hashlib
import json
import statistics
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.core.clock import Clock, as_utc
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.analytics.dashboard.metrics import (
    Facts,
    absenteeism_rate,
    fte,
    headcount,
    turnover_rate,
)
from app.modules.analytics.dashboard.service import evaluate, evaluate_breakdown
from app.modules.analytics.domain import (
    ANALYTICS_COST_VIEWED,
    SYNTHETIC,
    add_months,
    format_month,
    month_end,
    month_start,
    suppress_cells,
)
from app.modules.analytics.models import PaForecastRun, PaScenario
from app.modules.analytics.planning import forecast as fc
from app.modules.analytics.planning import policy
from app.modules.analytics.planning import scenario as sc
from app.modules.analytics.planning import staffing as st
from app.modules.analytics.planning.repository import (
    ForecastRepository,
    Frozen,
    FrozenRepository,
    ScenarioRepository,
)
from app.modules.analytics.support import deny, record
from app.modules.core_hr.ports import (
    AbsenceRecords,
    CoreHRDirectory,
    CostCellDTO,
    EmploymentHistory,
    MonthlyAbsenceDTO,
    PayrollAggregates,
)
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Permission, Principal

if TYPE_CHECKING:
    from app.container import Ports

FORECAST_SAVED = "forecast.saved"
SCENARIO_SAVED = "scenario.saved"
SCENARIO_UPDATED = "scenario.updated"
SCENARIO_DELETED = "scenario.deleted"

HISTORY_MONTHS = 36
ABSENCE_MONTHS = 3
COMPARE_MIN, COMPARE_MAX = 2, 4
TARGET_KEYS = {"headcount": "headcount", "fte": "fte", "labour_cost": "labour_cost_month"}
INTERVAL_NOTE = "Approximate 95% range. It is not a formal guarantee."


class InvalidPlan(AppError):
    status_code = 422
    code = "invalid_plan"


class NotEnoughHistory(AppError):
    status_code = 422
    code = "not_enough_history"


class GroupTooSmall(AppError):
    status_code = 422
    code = "group_too_small"


class IdempotencyKeyReused(AppError):
    """Same ``Idempotency-Key``, different request (same rule as the workflow module)."""

    status_code = 422
    code = "idempotency_key_reused"


@dataclass(frozen=True)
class PlanningSources:
    """The ports planning reads. Built per request from ``container.Ports``."""

    directory: CoreHRDirectory
    history: EmploymentHistory
    absence: AbsenceRecords
    payroll: PayrollAggregates

    @classmethod
    def from_ports(cls, ports: Ports, db: Session) -> PlanningSources:
        return cls(
            directory=ports.core_hr(db),
            history=ports.employment_history(db),
            absence=ports.absence(db),
            payroll=ports.payroll_aggregates(db),
        )


@dataclass(frozen=True)
class ForecastParams:
    target: str  # headcount | fte | labour_cost
    department_id: int | None
    horizon: int
    method: str  # auto | moving_average | holt
    growth_pct: float
    raise_pct: float
    raise_month: int

    def __post_init__(self) -> None:
        # An omitted field keeps its int default and an explicit 0 arrives as 0.0. Both are
        # the same request, so they must hash alike (FR-FORECAST-009).
        object.__setattr__(self, "growth_pct", float(self.growth_pct))
        object.__setattr__(self, "raise_pct", float(self.raise_pct))


@dataclass(frozen=True)
class ForecastOutcome:
    params: ForecastParams
    last_month: date  # last history month
    history: list[tuple[date, float]]
    filled: list[date]
    result: fc.ForecastResult
    planning: st.PlanningNumbers
    cost_shown: bool
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class SavedForecast:
    id: int
    name: str
    created_at: Any
    created_by_user_id: int
    body: dict[str, Any]
    already_saved: bool = False  # True when this is a run saved earlier (FR-FORECAST-009)


@dataclass(frozen=True)
class ForecastListItem:
    id: int
    name: str
    target: str
    department_id: int | None
    method: str
    horizon: int
    created_at: Any
    created_by_user_id: int
    mape: dict[str, Any]


@dataclass(frozen=True)
class ScenarioView:
    id: int
    name: str
    levers: dict[str, Any]
    result: dict[str, Any]
    as_of: date
    owner_user_id: int
    owner_name: str | None
    created_at: Any
    updated_at: Any
    can_edit: bool


@dataclass(frozen=True)
class Comparison:
    same_as_of: bool
    columns: list[sc.Comparison]


# --- Series from frozen snapshots or live ports ------------------------------------------------


class _Hidden(Exception):
    """A value exists but must not be shown (small group)."""


class SeriesSource:
    """Month-end values for one scope. Frozen ``pa_metric_snapshot`` rows win over live
    values, so a forecast over frozen months is reproducible."""

    def __init__(
        self, src: PlanningSources, frozen: FrozenRepository | None, k: int, today: date
    ) -> None:
        self._src = src
        self._frozen = frozen
        self._k = k
        self.last_month = add_months(month_start(today), -1)
        self.months = [add_months(self.last_month, -i) for i in range(HISTORY_MONTHS - 1, -1, -1)]

    def _load(
        self, needs: Mapping[str, Sequence[date]], frozen: Mapping[tuple[date, str], Frozen]
    ) -> Facts:
        missing = {key for key, months in needs.items() for m in months if (m, key) not in frozen}
        if not missing:
            return Facts()
        first, last_end = self.months[0], month_end(self.last_month)
        spells = tuple(self._src.history.spells(start=first, end=last_end))
        absences: tuple[MonthlyAbsenceDTO, ...] = ()
        if "absenteeism_rate" in missing:
            absences = tuple(
                self._src.absence.monthly_absence(
                    start=add_months(self.last_month, -(ABSENCE_MONTHS - 1)), end=last_end
                )
            )
        cost: tuple[CostCellDTO, ...] = ()
        if missing & {"labour_cost_month", "labour_cost_per_fte"}:
            cost = tuple(self._src.payroll.monthly_cost(start=first, end=last_end))
        return Facts(spells=spells, absences=absences, cost_cells=cost)

    def values(
        self,
        department_id: int | None,
        needs: Mapping[str, Sequence[date]],
        *,
        strict: Mapping[str, bool],
    ) -> tuple[dict[str, dict[date, float | None]], set[str]]:
        """Values per key and month. ``None`` means no data that month. A hidden value raises
        ``GroupTooSmall`` for strict keys; for other keys it becomes ``None`` and the key is
        returned in the second value."""
        frozen = (
            self._frozen.values(list(needs), department_id, self.months) if self._frozen else {}
        )
        facts = self._load(needs, frozen)
        groups: dict[int, Facts] = {}
        if department_id is not None and any(
            (m, key) not in frozen for key, months in needs.items() for m in months
        ):
            names = [d.id for d in self._src.directory.departments()]
            groups = {d: facts.for_department(d) for d in names}
        out: dict[str, dict[date, float | None]] = {}
        hidden_keys: set[str] = set()
        for key, months in needs.items():
            out[key] = {}
            for m in months:
                try:
                    out[key][m] = self._one(key, m, department_id, facts, groups, frozen)
                except _Hidden:
                    if strict.get(key, True):
                        raise GroupTooSmall(
                            "This group is too small to forecast without showing individuals."
                        ) from None
                    out[key][m] = None
                    hidden_keys.add(key)
        return out, hidden_keys

    def _one(
        self,
        key: str,
        month: date,
        department_id: int | None,
        facts: Facts,
        groups: Mapping[int, Facts],
        frozen: Mapping[tuple[date, str], Frozen],
    ) -> float | None:
        row = frozen.get((month, key))
        if row is not None:
            if row.n == 0 or (row.value is None and not row.suppressed):
                return None  # nobody in scope that month, or no data
            if row.suppressed:
                raise _Hidden
            return row.value
        end = month_end(month)
        if department_id is None:
            shown = evaluate(facts, key, end, self._k)
        else:
            _total, cells = evaluate_breakdown(facts, groups, key, end, self._k)
            shown = cells[department_id]
        if shown.raw.value is None or shown.raw.n == 0:
            return None
        if not shown.shown:
            raise _Hidden
        return shown.raw.value


# --- Forecast engine --------------------------------------------------------------------------


class PlanningEngine:
    """Computation without persistence, audit or principals. Also used by the seed."""

    def __init__(
        self,
        src: PlanningSources,
        frozen: FrozenRepository | None,
        k: int,
        today: date,
    ) -> None:
        self._src = src
        self._k = k
        self._today = today
        self._series = SeriesSource(src, frozen, k, today)

    def department_exists(self, department_id: int) -> bool:
        return any(d.id == department_id for d in self._src.directory.departments())

    def forecast(self, params: ForecastParams, *, cost_allowed: bool) -> ForecastOutcome:
        months = self._series.months
        last3 = months[-ABSENCE_MONTHS:]
        target_key = TARGET_KEYS[params.target]
        needs: dict[str, Sequence[date]] = {"headcount": months, "fte": months}
        if params.target == "labour_cost":
            needs[target_key] = months
        needs["absenteeism_rate"] = last3
        if cost_allowed:
            needs["labour_cost_per_fte"] = [months[-1]]
        strict = {"absenteeism_rate": False, "labour_cost_per_fte": False}
        values, hidden = self._series.values(params.department_id, needs, strict=strict)

        results: dict[str, fc.ForecastResult] = {}
        gaps: dict[str, fc.GapFill] = {}
        for key in dict.fromkeys(("headcount", "fte", target_key)):
            raw = [values[key][m] for m in months]
            try:
                gap = fc.fill_gaps(raw)
                if gap.first_index + len(gap.values) != len(raw):
                    raise fc.InsufficientHistory("The latest months have no data.")
                results[key] = fc.forecast(gap.values, params.horizon, params.method)
            except fc.InsufficientHistory as exc:
                raise NotEnoughHistory(f"Not enough history to forecast {key}: {exc}") from exc
            gaps[key] = gap

        notes: list[str] = []
        absence_values = [v for v in values["absenteeism_rate"].values() if v is not None]
        if absence_values:
            absenteeism = statistics.fmean(absence_values)
        else:
            absenteeism = 0.0
            reason = "hidden for this group" if "absenteeism_rate" in hidden else "not available"
            notes.append(f"Absenteeism is {reason}; capacity assumes 0%.")
        cost_per_fte = None
        if cost_allowed:
            cost_per_fte = values["labour_cost_per_fte"][months[-1]]
            if cost_per_fte is None:
                notes.append("Labour cost per FTE is not available; personnel cost is left out.")
        planning = st.plan(
            [p.value for p in results["headcount"].points],
            [p.value for p in results["fte"].points],
            growth_pct=params.growth_pct,
            absenteeism_pct=absenteeism,
            cost_per_fte=cost_per_fte,
            raise_pct=params.raise_pct,
            raise_month=params.raise_month,
        )
        target_gap = gaps[target_key]
        history = list(
            zip(
                months[target_gap.first_index :],
                target_gap.values,
                strict=True,
            )
        )
        filled = [months[i] for i in target_gap.filled]
        cost_shown = params.target == "labour_cost" or planning.personnel_cost is not None
        return ForecastOutcome(
            params,
            self._series.last_month,
            history,
            filled,
            results[target_key],
            planning,
            cost_shown,
            notes,
        )

    # --- scenario inputs ---

    def scenario_inputs(self) -> tuple[list[sc.DeptStart], set[str]]:
        """Today's state per department, and the pay grades that exist."""
        today = self._today
        cur = month_start(today)
        finished = [add_months(cur, -i) for i in range(ABSENCE_MONTHS, 0, -1)]
        facts = Facts(
            spells=tuple(self._src.history.spells(start=add_months(cur, -12), end=today)),
            absences=tuple(
                self._src.absence.monthly_absence(start=finished[0], end=month_end(finished[-1]))
            ),
            cost_cells=tuple(self._src.payroll.monthly_cost(start=add_months(cur, -2), end=today)),
        )
        if not facts.cost_cells:
            raise NotEnoughHistory("There is no pay cost data to start a scenario from.")
        cost_month = max(c.month for c in facts.cost_cells)
        starts: list[sc.DeptStart] = []
        grades: set[str] = {c.pay_grade for c in facts.cost_cells if c.month == cost_month}
        for dept in sorted(self._src.directory.departments(), key=lambda d: d.id):
            f = facts.for_department(dept.id)
            rates = [
                v
                for m in finished
                if (v := absenteeism_rate(f.spells, f.absences, month_end(m)).value) is not None
            ]
            grade_costs: dict[str, float] = {}
            for c in f.cost_cells:
                if c.month == cost_month:
                    grade_costs[c.pay_grade] = grade_costs.get(c.pay_grade, 0.0) + float(
                        c.monthly_cost
                    )
            starts.append(
                sc.DeptStart(
                    dept.id,
                    dept.name,
                    headcount(f.spells, today).n,
                    fte(f.spells, today).value or 0.0,
                    grade_costs,
                    turnover_rate(f.spells, today, voluntary_only=True).value or 0.0,
                    statistics.fmean(rates) if rates else 0.0,
                )
            )
        return starts, grades

    def scenario(self, levers: sc.Levers) -> dict[str, Any]:
        """Validate, simulate and return the JSON result (small groups hidden)."""
        start, grades = self.scenario_inputs()
        try:
            sc.validate_levers(levers, {d.department_id: d for d in start}, self._k, grades)
        except sc.ScenarioError as exc:
            raise InvalidPlan(str(exc), code="invalid_scenario") from exc
        result = sc.simulate(start, levers)
        hidden, _ = suppress_cells(
            {d.department_id: d.heads for d in start}, self._k, total_shown=True
        )
        return sc.to_dict(result, add_months(month_start(self._today), 1), hidden)


# --- Forecast (de)serialisation -----------------------------------------------------------------


def _r(x: float) -> float:
    return round(x, 2)


def _mape_json(m: fc.Mape) -> dict[str, Any]:
    return {
        "value": None if m.value is None else round(m.value, 2),
        "used": m.used,
        "skipped_zero": m.skipped_zero,
        "reason": m.reason,
    }


def outcome_parts(o: ForecastOutcome) -> tuple[dict[str, Any], dict[str, Any], list[Any]]:
    """Split an outcome into the JSON parts of ``pa_forecast_run``: params, mape, points."""
    p, r, plan = o.params, o.result, o.planning
    first = add_months(o.last_month, 1)
    params: dict[str, Any] = {
        "requested_method": p.method,
        "growth_pct": p.growth_pct,
        "raise_pct": p.raise_pct,
        "raise_month": p.raise_month,
        "as_of": format_month(o.last_month),
        "alpha": r.alpha,
        "beta": r.beta,
        "sigma": _r(r.sigma),
        "holdout_months": r.holdout,
        "n_history": r.n_history,
        "filled_months": [format_month(m) for m in o.filled],
        "interval_note": INTERVAL_NOTE,
        "notes": list(o.notes),
        "planning": {
            "growth_pct": plan.growth_pct,
            "forecast_headcount_end": _r(plan.forecast_headcount_end),
            "required_headcount": _r(plan.required_headcount),
            "staffing_gap": _r(plan.staffing_gap),
            "absenteeism_pct": _r(plan.absenteeism_pct),
            "capacity_hours": [
                {"month": format_month(add_months(first, i)), "hours": _r(v)}
                for i, v in enumerate(plan.capacity_hours)
            ],
            "personnel_cost": None
            if plan.personnel_cost is None
            else [
                {"month": format_month(add_months(first, i)), "value": _r(v)}
                for i, v in enumerate(plan.personnel_cost)
            ],
        },
    }
    mape = {m: _mape_json(rep.mape) for m, rep in r.reports.items()}
    points: list[Any] = [
        {
            "kind": "history",
            "month": format_month(m),
            "value": _r(v),
            "lower": None,
            "upper": None,
            "filled": m in o.filled,
        }
        for m, v in o.history
    ]
    points += [
        {
            "kind": "forecast",
            "month": format_month(add_months(first, pt.step - 1)),
            "value": _r(pt.value),
            "lower": _r(pt.lower),
            "upper": _r(pt.upper),
            "filled": False,
        }
        for pt in r.points
    ]
    return params, mape, points


def parts_body(
    target: str,
    department_id: int | None,
    method: str,
    horizon: int,
    params: Mapping[str, Any],
    mape: Mapping[str, Any],
    points: Sequence[Any],
    data_label: str,
    *,
    cost_allowed: bool,
) -> dict[str, Any]:
    """The response body, the same for a preview and for a saved run."""
    planning = dict(params["planning"])
    if not cost_allowed:
        planning["personnel_cost"] = None  # left out, not zeroed
    return {
        "target": target,
        "department_id": department_id,
        "horizon": horizon,
        "method": method,
        "requested_method": params["requested_method"],
        "as_of": params["as_of"],
        "history": [pt for pt in points if pt["kind"] == "history"],
        "forecast": [pt for pt in points if pt["kind"] == "forecast"],
        "mape": dict(mape),
        "fit": {
            "alpha": params["alpha"],
            "beta": params["beta"],
            "sigma": params["sigma"],
            "holdout_months": params["holdout_months"],
            "n_history": params["n_history"],
        },
        "interval_note": params["interval_note"],
        "filled_months": params["filled_months"],
        "planning": planning,
        "notes": params["notes"],
        "data_label": data_label,
    }


def _sha256(body: Mapping[str, Any]) -> str:
    text = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(text.encode()).hexdigest()


def forecast_digest(
    target: str,
    department_id: int | None,
    method: str,
    horizon: int,
    params: Mapping[str, Any],
    mape: Mapping[str, Any],
    points: Sequence[Any],
) -> str:
    """Identity of a forecast's content (FR-FORECAST-009), independent of its name and owner.

    It covers the scope (target, department), the method that was actually used, the
    parameters, and the numbers the result was computed from and to (``points`` holds the
    history, so a newer data version gives a new digest). Two saves with the same digest
    are the same run.
    """
    return _sha256(
        {
            "target": target,
            "department_id": department_id,
            "method": method,
            "horizon": horizon,
            "params": params,
            "mape": mape,
            "points": points,
        }
    )


def request_digest(name: str, params: ForecastParams) -> str:
    """Identity of a save request, for the ``Idempotency-Key`` reuse check."""
    return _sha256({"name": name, **asdict(params)})


def levers_json(levers: sc.Levers) -> dict[str, Any]:
    return {
        "hiring": [
            {
                "department_id": h.department_id,
                "month": h.month,
                "count": h.count,
                "annual_cost_per_hire": h.annual_cost_per_hire,
            }
            for h in levers.hiring
        ],
        "restructuring": [
            {
                "from_department_id": r.from_department_id,
                "to_department_id": r.to_department_id,
                "positions_removed": r.positions_removed,
                "month": r.month,
                "severance_months": r.severance_months,
            }
            for r in levers.restructuring
        ],
        "compensation": [
            {"percent": c.percent, "scope": c.scope, "scope_value": c.scope_value, "month": c.month}
            for c in levers.raises
        ],
    }


# --- Service ----------------------------------------------------------------------------------


class PlanningService:
    def __init__(
        self,
        db: Session,
        src: PlanningSources,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
        min_group_size: int,
    ) -> None:
        self._db = db
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._k = min_group_size
        self._forecasts = ForecastRepository(db)
        self._scenarios = ScenarioRepository(db)
        self._engine = PlanningEngine(src, FrozenRepository(db), min_group_size, self._today())

    def _today(self) -> date:
        return self._clock.now().date()

    # --- forecasts ---

    def _denied(self, p: Principal, target: str, reason: str) -> Exception:
        return deny(self._audit, self._meta, p, target, reason)

    def _forecast(self, p: Principal, params: ForecastParams) -> ForecastOutcome:
        target = f"analytics:forecast:{params.target}"
        if not policy.can_forecast(p.permissions):
            raise self._denied(p, target, "missing_permission")
        if not policy.can_forecast_target(p.permissions, params.target):
            raise self._denied(p, target, "missing_cost_permission")
        if params.department_id is not None and not self._engine.department_exists(
            params.department_id
        ):
            raise NotFound("Department not found.")
        try:
            st.validate_objective(
                params.growth_pct, params.raise_pct, params.raise_month, params.horizon
            )
            outcome = self._engine.forecast(
                params, cost_allowed=policy.can_read_cost(p.permissions)
            )
        except ValueError as exc:
            if isinstance(exc, fc.InsufficientHistory):
                raise NotEnoughHistory(str(exc)) from exc
            raise InvalidPlan(str(exc)) from exc
        if outcome.cost_shown:
            record(
                self._audit,
                self._meta,
                p,
                ANALYTICS_COST_VIEWED,
                target,
                {
                    "scope": "forecast",
                    "target": params.target,
                    "department_id": params.department_id,
                },
            )
        return outcome

    def preview(self, p: Principal, params: ForecastParams) -> dict[str, Any]:
        o = self._forecast(p, params)
        run_params, mape, points = outcome_parts(o)
        return parts_body(
            params.target,
            params.department_id,
            o.result.method,
            params.horizon,
            run_params,
            mape,
            points,
            SYNTHETIC,
            cost_allowed=policy.can_read_cost(p.permissions),
        )

    def save_forecast(
        self,
        p: Principal,
        name: str,
        params: ForecastParams,
        idempotency_key: str | None = None,
    ) -> SavedForecast:
        """Save a forecast run once (FR-FORECAST-009).

        A second save of the same content returns the run that already exists, with
        ``already_saved`` set; nothing is added and no ``forecast.saved`` event is written.
        With an ``Idempotency-Key`` the same key and request replay the same run; the same key
        with another request is 422 ``idempotency_key_reused``. Two saves racing each other are
        stopped by the unique constraints, and the loser returns the winner's row.
        """
        if not policy.can_save_forecast(p.permissions):
            raise self._denied(p, "analytics:forecast", "missing_permission")
        req = request_digest(name, params)
        if idempotency_key:
            known = self._forecasts.by_idempotency_key(p.user_id, idempotency_key)
            if known is not None:
                return self._replay(p, known, req)
        o = self._forecast(p, params)
        run_params, mape, points = outcome_parts(o)
        digest = forecast_digest(
            params.target, params.department_id, o.result.method, params.horizon,
            run_params, mape, points,
        )  # fmt: skip
        same = self._forecasts.by_content_hash(digest)
        if same is not None:
            return self._saved(same, cost_allowed=policy.can_read_cost(p.permissions), again=True)
        row = self._forecasts.try_add(
            name=name,
            target=params.target,
            department_id=params.department_id,
            method=o.result.method,
            params=run_params,
            horizon=params.horizon,
            mape=mape,
            points=points,
            data_label=SYNTHETIC,
            created_at=self._clock.now(),
            created_by_user_id=p.user_id,
            content_hash=digest,
            idempotency_key=idempotency_key,
            request_hash=req if idempotency_key else None,
        )
        if row is None:
            # A concurrent save won the race. Return its row, whichever constraint it hit.
            winner = None
            if idempotency_key:
                winner = self._forecasts.by_idempotency_key(p.user_id, idempotency_key)
            if winner is not None:
                return self._replay(p, winner, req)
            winner = self._forecasts.by_content_hash(digest)
            if winner is None:  # pragma: no cover - only if the winner rolled back
                raise Conflict("The forecast could not be saved. Try again.")
            return self._saved(winner, cost_allowed=policy.can_read_cost(p.permissions), again=True)
        record(
            self._audit,
            self._meta,
            p,
            FORECAST_SAVED,
            f"analytics:forecast:{row.id}",
            {"id": row.id, "target": params.target, "method": row.method},
        )
        return self._saved(row, cost_allowed=policy.can_read_cost(p.permissions))

    def _replay(self, p: Principal, row: PaForecastRun, req: str) -> SavedForecast:
        # Rows saved before hashes were stored (request_hash NULL) keep the plain replay.
        if row.request_hash is not None and row.request_hash != req:
            raise IdempotencyKeyReused(
                "This Idempotency-Key was already used for a different request."
            )
        if not policy.can_forecast_target(p.permissions, row.target):
            raise self._denied(p, f"analytics:forecast:{row.id}", "missing_cost_permission")
        return self._saved(row, cost_allowed=policy.can_read_cost(p.permissions), again=True)

    def _saved(
        self, row: PaForecastRun, *, cost_allowed: bool, again: bool = False
    ) -> SavedForecast:
        body = parts_body(
            row.target,
            row.department_id,
            row.method,
            row.horizon,
            row.params,
            row.mape,
            row.points,
            row.data_label,
            cost_allowed=cost_allowed,
        )
        return SavedForecast(
            row.id, row.name, as_utc(row.created_at), row.created_by_user_id, body, again
        )

    def list_forecasts(self, p: Principal, limit: int) -> list[ForecastListItem]:
        if not policy.can_forecast(p.permissions):
            raise self._denied(p, "analytics:forecast", "missing_permission")
        cost_ok = policy.can_read_cost(p.permissions)
        return [
            ForecastListItem(
                r.id,
                r.name,
                r.target,
                r.department_id,
                r.method,
                r.horizon,
                as_utc(r.created_at),
                r.created_by_user_id,
                r.mape,
            )
            for r in self._forecasts.list(limit)
            if cost_ok or r.target not in policy.COST_TARGETS
        ]

    def get_forecast(self, p: Principal, run_id: int) -> SavedForecast:
        target = f"analytics:forecast:{run_id}"
        if not policy.can_forecast(p.permissions):
            raise self._denied(p, target, "missing_permission")
        row = self._forecasts.get(run_id)
        if row is None:
            raise NotFound("Forecast not found.")
        if not policy.can_forecast_target(p.permissions, row.target):
            raise self._denied(p, target, "missing_cost_permission")
        return self._saved(row, cost_allowed=policy.can_read_cost(p.permissions))

    # --- scenarios ---

    def _need_view(self, p: Principal, target: str) -> None:
        if not policy.can_view_scenarios(p.permissions):
            raise self._denied(p, target, "missing_permission")

    def _need_save(self, p: Principal, target: str) -> None:
        if not policy.can_save_scenario(p.permissions):
            raise self._denied(p, target, "missing_permission")

    def simulate(self, p: Principal, levers: sc.Levers) -> dict[str, Any]:
        self._need_view(p, "analytics:scenario")
        return self._engine.scenario(levers)

    def _owner_names(self, rows: Sequence[PaScenario]) -> dict[int, str]:
        accounts = AccountDirectory(self._db).by_ids({r.owner_user_id for r in rows})
        return {uid: a.display_name for uid, a in accounts.items()}

    def _view(self, p: Principal, row: PaScenario, names: Mapping[int, str]) -> ScenarioView:
        return ScenarioView(
            row.id,
            row.name,
            row.levers,
            row.result,
            row.as_of,
            row.owner_user_id,
            names.get(row.owner_user_id),
            as_utc(row.created_at),
            as_utc(row.updated_at),
            policy.can_change_scenario(p.permissions, p.role, p.user_id, row.owner_user_id),
        )

    def save_scenario(self, p: Principal, name: str, levers: sc.Levers) -> ScenarioView:
        self._need_save(p, "analytics:scenario")
        result = self._engine.scenario(levers)
        row = self._scenarios.add(
            name=name,
            levers=levers_json(levers),
            result=result,
            as_of=self._today(),
            owner_user_id=p.user_id,
            now=self._clock.now(),
        )
        record(
            self._audit,
            self._meta,
            p,
            SCENARIO_SAVED,
            f"analytics:scenario:{row.id}",
            {"id": row.id, "levers": levers.kinds()},
        )
        return self._view(p, row, self._owner_names([row]))

    def list_scenarios(self, p: Principal, limit: int) -> list[ScenarioView]:
        self._need_view(p, "analytics:scenario")
        rows = self._scenarios.list(limit)
        names = self._owner_names(rows)
        return [self._view(p, r, names) for r in rows]

    def get_scenario(self, p: Principal, scenario_id: int) -> ScenarioView:
        target = f"analytics:scenario:{scenario_id}"
        self._need_view(p, target)
        row = self._scenarios.get(scenario_id)
        if row is None:
            raise NotFound("Scenario not found.")
        return self._view(p, row, self._owner_names([row]))

    def _own(self, p: Principal, scenario_id: int) -> PaScenario:
        """The scenario, if the caller may change it. A refusal is audited."""
        target = f"analytics:scenario:{scenario_id}"
        if Permission.ANALYTICS_PLAN not in p.permissions:
            raise self._denied(p, target, "missing_permission")
        row = self._scenarios.get(scenario_id)
        if row is None:
            raise NotFound("Scenario not found.")
        if not policy.can_change_scenario(p.permissions, p.role, p.user_id, row.owner_user_id):
            raise self._denied(p, target, "not_owner")
        return row

    def update_scenario(
        self, p: Principal, scenario_id: int, name: str, levers: sc.Levers
    ) -> ScenarioView:
        self._need_save(p, f"analytics:scenario:{scenario_id}")
        row = self._own(p, scenario_id)
        result = self._engine.scenario(levers)  # re-run on current data
        self._scenarios.update(
            row,
            name=name,
            levers=levers_json(levers),
            result=result,
            as_of=self._today(),
            now=self._clock.now(),
        )
        record(
            self._audit,
            self._meta,
            p,
            SCENARIO_UPDATED,
            f"analytics:scenario:{row.id}",
            {"id": row.id, "levers": levers.kinds()},
        )
        return self._view(p, row, self._owner_names([row]))

    def delete_scenario(self, p: Principal, scenario_id: int) -> None:
        row = self._own(p, scenario_id)
        self._scenarios.delete(row)
        record(
            self._audit,
            self._meta,
            p,
            SCENARIO_DELETED,
            f"analytics:scenario:{scenario_id}",
            {"id": scenario_id},
        )

    def compare(self, p: Principal, ids: Sequence[int]) -> Comparison:
        self._need_view(p, "analytics:scenario:compare")
        unique = list(dict.fromkeys(ids))
        if len(unique) != len(ids) or not COMPARE_MIN <= len(unique) <= COMPARE_MAX:
            raise InvalidPlan(
                f"Pick {COMPARE_MIN} to {COMPARE_MAX} different scenarios to compare.",
                code="invalid_comparison",
            )
        rows = self._scenarios.get_many(unique)
        if len(rows) != len(unique):
            raise NotFound("Scenario not found.")
        columns = [
            sc.comparison_column(i, rows[i].name, rows[i].as_of, rows[i].result) for i in unique
        ]
        return Comparison(len({c.as_of for c in columns}) == 1, columns)
