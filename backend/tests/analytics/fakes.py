"""In-memory fakes of every port Module 3 reads (MODULE3_PLAN.md sections 7 and 8).

WP-3a to 3d build and test against these until Modules 1 and 2 deliver real adapters.

``SyntheticWorkforce`` simulates a fictional company month by month with its own
``random.Random(seed)``: hires, voluntary and involuntary leavers, replacement and growth
requisitions, monthly absence, pay raises, quarterly goals and half-year reviews.
Everything is labelled ``"synthetic"``; no number here says anything about real people.

Defaults: 36 months of history up to 24 Nov 2026 (the test clock), 8 departments and
about 245 people employed today. Legal is deliberately tiny (a head and 3 reports) so
small-group suppression has something to hide.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.container import Ports
from app.modules.analytics.domain import (
    SYNTHETIC,
    add_months,
    month_end,
    month_start,
    months_between,
    working_days,
)
from app.modules.core_hr.ports import (
    AGE_BANDS,
    CompensationDTO,
    CostCellDTO,
    DepartmentDTO,
    EmployeeDTO,
    EmploymentSpellDTO,
    LeaveBalanceDTO,
    MonthlyAbsenceDTO,
    PayFeatureDTO,
)
from app.modules.experience.ports import RoleDTO
from app.modules.talent.ports import (
    CourseDTO,
    GoalOutcomeDTO,
    RatingDTO,
    RequisitionDTO,
    SkillDTO,
)

DATA_LABEL = SYNTHETIC
TODAY = date(2026, 11, 24)  # FrozenClock default in tests/conftest.py

# (id, name, code, people at the start of the history)
DEPARTMENTS: tuple[tuple[int, str, str, int], ...] = (
    (1, "Engineering", "ENG", 66),
    (2, "Sales", "SAL", 42),
    (3, "Customer Support", "SUP", 38),
    (4, "Finance", "FIN", 20),
    (5, "People & Culture", "PPL", 12),
    (6, "Marketing", "MKT", 24),
    (7, "Operations", "OPS", 24),
    (8, "Legal", "LEG", 4),
)
TINY_DEPARTMENT = 8
GRADE_MIDPOINT = {
    "G1": Decimal(420000),
    "G2": Decimal(600000),
    "G3": Decimal(840000),
    "G4": Decimal(1200000),
    "G5": Decimal(1800000),
}
GRADE_BONUS = {"G1": 0, "G2": 5, "G3": 10, "G4": 15, "G5": 20}
SKILLS = (
    ("python", "Python", "technical"),
    ("sql", "SQL", "technical"),
    ("cloud", "Cloud platforms", "technical"),
    ("data_analysis", "Data analysis", "technical"),
    ("negotiation", "Negotiation", "business"),
    ("customer_service", "Customer service", "business"),
    ("accounting", "Accounting", "business"),
    ("project_management", "Project management", "business"),
    ("leadership", "Leadership", "people"),
    ("communication", "Communication", "people"),
)
DEPARTMENT_SKILLS = {
    1: ("python", "sql", "cloud", "data_analysis"),
    2: ("negotiation", "communication", "customer_service"),
    3: ("customer_service", "communication"),
    4: ("accounting", "data_analysis", "sql"),
    5: ("communication", "leadership"),
    6: ("communication", "data_analysis", "project_management"),
    7: ("project_management", "sql", "communication"),
    8: ("negotiation", "communication"),
}
ROLES = (
    RoleDTO(
        "backend_engineer", "Backend engineer", (("python", 4, 3), ("sql", 3, 2), ("cloud", 3, 1))
    ),
    RoleDTO(
        "data_analyst", "Data analyst", (("data_analysis", 4, 3), ("sql", 4, 2), ("python", 2, 1))
    ),
    RoleDTO("account_manager", "Account manager", (("negotiation", 4, 3), ("communication", 3, 2))),
    RoleDTO(
        "team_lead",
        "Team lead",
        (("leadership", 4, 3), ("communication", 4, 2), ("project_management", 3, 1)),
    ),
)


@dataclass
class Person:
    id: int
    department_id: int
    manager_id: int | None
    hire_date: date
    fte: Decimal
    pay_grade: str
    bonus_pct: int
    rating_base: int  # hidden "true" performance, 1-5
    absence_p: float  # chance of an unplanned absence on one working day
    pay: list[tuple[date, Decimal]]  # (effective_from, annual base), oldest first
    exempt: bool = False  # heads and leads never leave, so the tree stays intact
    termination_date: date | None = None
    termination_type: str | None = None

    def employed_on(self, d: date) -> bool:
        return self.hire_date <= d and (self.termination_date is None or self.termination_date > d)

    def base_on(self, d: date) -> Decimal:
        valid = [amount for start, amount in self.pay if start <= d]
        return valid[-1] if valid else self.pay[0][1]

    def last_change_on(self, d: date) -> date:
        valid = [start for start, _ in self.pay if start <= d]
        return valid[-1] if valid else self.pay[0][0]


@dataclass
class Requisition:
    id: int
    department_id: int
    opened_on: date
    filled_on: date | None = None
    cancelled_on: date | None = None
    applicants: int = 0
    offers_made: int = 0
    offers_accepted: int = 0

    def dto(self) -> RequisitionDTO:
        return RequisitionDTO(
            self.id,
            self.department_id,
            self.opened_on,
            self.filled_on,
            self.cancelled_on,
            self.applicants,
            self.offers_made,
            self.offers_accepted,
        )


def _sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


class SyntheticWorkforce:
    """One deterministic fictional company. Same seed, same company."""

    data_label = DATA_LABEL

    def __init__(self, *, seed: int = 3411, today: date = TODAY, months: int = 36) -> None:
        self.today = today
        self.start = add_months(month_start(today), -months)
        self._rng = random.Random(seed)
        self.people: dict[int, Person] = {}
        self.requisitions: list[Requisition] = []
        self.absences: list[MonthlyAbsenceDTO] = []
        self.cost_cells: list[CostCellDTO] = []
        self.goals: list[GoalOutcomeDTO] = []
        self.cycles: list[tuple[int, str, date, date]] = []
        self.ratings: dict[int, list[RatingDTO]] = {}
        self.heads: dict[int, int] = {}
        self.leads: dict[int, list[int]] = {}
        self.skill_levels: dict[int, dict[str, int]] = {}
        self._build_initial()
        self._simulate()
        self._build_skills()

    # --- construction ----------------------------------------------------------------------

    def _new_person(
        self,
        department_id: int,
        manager_id: int | None,
        hire_date: date,
        *,
        grade: str | None = None,
        exempt: bool = False,
    ) -> Person:
        rng = self._rng
        pid = len(self.people) + 1
        if grade is None:
            grade = rng.choices(("G1", "G2", "G3", "G4"), weights=(30, 40, 22, 8))[0]
        fte = Decimal("1.0")
        if not exempt:
            fte = rng.choices((Decimal("1.0"), Decimal("0.5"), Decimal(0)), weights=(85, 10, 5))[0]
        compa = Decimal(str(round(rng.uniform(0.8, 1.2), 3)))
        base = (GRADE_MIDPOINT[grade] * compa).quantize(Decimal("1"))
        first_pay = hire_date
        if hire_date < self.start:  # people already employed: last raise some time before
            first_pay = max(hire_date, self.start - timedelta(days=rng.randint(0, 700)))
        p = Person(
            id=pid,
            department_id=department_id,
            manager_id=manager_id,
            hire_date=hire_date,
            fte=fte,
            pay_grade=grade,
            bonus_pct=GRADE_BONUS[grade],
            rating_base=rng.choices((1, 2, 3, 4, 5), weights=(5, 15, 45, 25, 10))[0],
            absence_p=rng.uniform(0.004, 0.06),
            pay=[(first_pay, base)],
            exempt=exempt,
        )
        self.people[pid] = p
        return p

    def _manager_for(self, department_id: int) -> int:
        options = [self.heads[department_id], *self.leads.get(department_id, [])]
        return self._rng.choice(options)

    def _build_initial(self) -> None:
        rng = self._rng
        ceo_id: int | None = None
        for dept_id, _name, _code, size in DEPARTMENTS:
            hired = self.start - timedelta(days=rng.randint(900, 3650))
            head = self._new_person(dept_id, ceo_id, hired, grade="G5", exempt=True)
            if ceo_id is None:
                ceo_id = head.id
            self.heads[dept_id] = head.id
            for _ in range(max(0, size - 1) // 15):
                lead_hired = self.start - timedelta(days=rng.randint(400, 3000))
                lead = self._new_person(dept_id, head.id, lead_hired, grade="G4", exempt=True)
                self.leads.setdefault(dept_id, []).append(lead.id)
            for _ in range(size - 1 - len(self.leads.get(dept_id, []))):
                hired = self.start - timedelta(days=rng.randint(1, 3650))
                self._new_person(dept_id, self._manager_for(dept_id), hired)

    def _open_requisition(self, department_id: int, opened_on: date) -> None:
        rng = self._rng
        req = Requisition(
            id=len(self.requisitions) + 1,
            department_id=department_id,
            opened_on=opened_on,
            applicants=rng.randint(4, 60),
        )
        self.requisitions.append(req)
        if rng.random() < 0.08:
            closed = opened_on + timedelta(days=rng.randint(30, 60))
            if closed <= self.today:
                req.cancelled_on = closed
                req.offers_made = rng.randint(0, 1)
            return
        filled = opened_on + timedelta(days=rng.randint(18, 75))
        if filled > self.today:
            return  # still open today
        req.filled_on = filled
        req.offers_made = rng.choices((1, 2, 3), weights=(70, 22, 8))[0]
        req.offers_accepted = 1
        self._new_person(department_id, self._manager_for(department_id), filled)

    def _monthly_exit_chance(self, p: Person, d: date) -> float:
        """Hidden rule for voluntary leavers (WP-3c checks the model recovers the signs)."""
        tenure = months_between(p.hire_date, d)
        since_raise = months_between(p.last_change_on(d), d)
        compa = float(p.base_on(d) / GRADE_MIDPOINT[p.pay_grade])
        x = (
            -5.4
            + 0.9 * (tenure < 12)
            + 0.035 * min(since_raise, 36)
            - 2.5 * (compa - 1.0)
            - 0.35 * (p.rating_base - 3)
            + 14.0 * (p.absence_p - 0.03)
        )
        return _sigmoid(x)

    def _simulate(self) -> None:
        rng = self._rng
        month = self.start
        current = month_start(self.today)
        while month <= current:
            last = min(month_end(month), self.today)
            if month.month == 4:  # yearly raise round
                for p in self.people.values():
                    if p.employed_on(month) and rng.random() < 0.7:
                        raised = (
                            p.base_on(month) * Decimal(str(1 + rng.uniform(0.03, 0.08)))
                        ).quantize(Decimal("1"))
                        p.pay.append((month, raised))
            for p in list(self.people.values()):
                # Heads, leads and the tiny department never leave: the tree stays intact
                # and the tiny department stays below the suppression threshold.
                if p.exempt or p.department_id == TINY_DEPARTMENT or not p.employed_on(month):
                    continue
                kind: str | None = None
                if rng.random() < self._monthly_exit_chance(p, month):
                    kind = "voluntary"
                elif rng.random() < 0.02 / 12:
                    kind = "involuntary"
                if kind is None:
                    continue
                day = month + timedelta(days=rng.randint(0, (last - month).days))
                if day <= p.hire_date:
                    continue
                p.termination_date = day
                p.termination_type = kind
                self._open_requisition(p.department_id, day)
            if rng.random() < 0.62:  # growth of about 3% a year
                dept = rng.choices(
                    [d[0] for d in DEPARTMENTS[:-1]], weights=[d[3] for d in DEPARTMENTS[:-1]]
                )[0]
                self._open_requisition(
                    dept, month + timedelta(days=rng.randint(0, (last - month).days))
                )
            self._record_month(month, last)
            month = add_months(month, 1)
        self._record_reviews()

    def _record_month(self, month: date, last: date) -> None:
        rng = self._rng
        cells: dict[tuple[int, str], list[Decimal]] = {}
        for p in self.people.values():
            first = max(month, p.hire_date)
            stop = (
                last
                if p.termination_date is None
                else min(last, p.termination_date - timedelta(days=1))
            )
            days = working_days(first, stop)
            if days > 0:
                unplanned = sum(1 for _ in range(days) if rng.random() < p.absence_p)
                planned = rng.choices((0, 1, 2, 3, 5), weights=(55, 15, 12, 10, 8))[0]
                planned = min(planned, days - unplanned)
                self.absences.append(
                    MonthlyAbsenceDTO(p.id, month, Decimal(planned), Decimal(unplanned))
                )
            if p.employed_on(last):
                monthly = p.base_on(last) / 12 * (1 + Decimal(p.bonus_pct) / 100)
                cells.setdefault((p.department_id, p.pay_grade), []).append(monthly)
            if (
                month.month in (3, 6, 9, 12)
                and p.employed_on(month_end(month))
                and month_end(month) <= self.today
                and p.fte > 0
            ):
                for _ in range(2):
                    done = rng.random() < 0.35 + 0.1 * p.rating_base
                    self.goals.append(GoalOutcomeDTO(p.id, month_end(month), done))
        for (dept, grade), amounts in sorted(cells.items()):
            self.cost_cells.append(
                CostCellDTO(
                    month,
                    dept,
                    grade,
                    len(amounts),
                    sum(amounts, Decimal(0)).quantize(Decimal("0.01")),
                )
            )

    def _record_reviews(self) -> None:
        rng = self._rng
        cycle_end = date(self.start.year, 6, 30)
        while cycle_end < self.today:
            if cycle_end >= self.start:
                cid = len(self.cycles) + 1
                start = (
                    date(cycle_end.year, 1, 1)
                    if cycle_end.month == 6
                    else date(cycle_end.year, 7, 1)
                )
                half = "mid-year" if cycle_end.month == 6 else "annual"
                self.cycles.append((cid, f"{cycle_end.year} {half} review", start, cycle_end))
                rows = []
                for p in self.people.values():
                    if p.employed_on(cycle_end) and months_between(p.hire_date, cycle_end) >= 3:
                        r = min(5, max(1, p.rating_base + rng.choice((-1, 0, 0, 0, 1))))
                        rows.append(RatingDTO(p.id, cid, r, round(rng.uniform(40, 100), 1)))
                self.ratings[cid] = rows
            cycle_end = (
                date(cycle_end.year, 12, 31)
                if cycle_end.month == 6
                else date(cycle_end.year + 1, 6, 30)
            )

    def _build_skills(self) -> None:
        rng = self._rng
        for p in self.people.values():
            levels: dict[str, int] = {}
            for key in DEPARTMENT_SKILLS[p.department_id]:
                levels[key] = rng.choices((1, 2, 3, 4, 5), weights=(10, 25, 35, 20, 10))[0]
            if p.exempt:
                levels["leadership"] = rng.randint(3, 5)
            if rng.random() < 0.3:
                levels.setdefault("communication", rng.randint(1, 5))
            self.skill_levels[p.id] = levels

    # --- helpers for tests (hand counts) ------------------------------------------------------

    def employed_on(self, d: date) -> list[Person]:
        return [p for p in self.people.values() if p.employed_on(d)]

    def leavers_between(
        self, start: date, end: date, *, voluntary_only: bool = False
    ) -> list[Person]:
        kinds = ("voluntary",) if voluntary_only else ("voluntary", "involuntary")
        return [
            p
            for p in self.people.values()
            if p.termination_date is not None
            and start <= p.termination_date <= end
            and p.termination_type in kinds
        ]

    def tree_of(self, manager_id: int) -> frozenset[int]:
        found: set[int] = set()
        frontier = [manager_id]
        while frontier:
            m = frontier.pop()
            for p in self.people.values():
                if p.manager_id == m and p.id not in found:
                    found.add(p.id)
                    frontier.append(p.id)
        return frozenset(found)

    def spells(self) -> list[EmploymentSpellDTO]:
        return [
            EmploymentSpellDTO(
                p.id,
                p.department_id,
                p.manager_id,
                p.hire_date,
                p.termination_date,
                p.termination_type,
                p.fte,
                p.pay_grade,
            )
            for p in self.people.values()
        ]


# --- Port fakes ----------------------------------------------------------------------------


class _Counting:
    """Counts calls per method, so tests can check that services read in bulk."""

    def __init__(self) -> None:
        self.calls: Counter[str] = Counter()


class FakeCoreHRDirectory(_Counting):
    """Directory over the synthetic company. Names are fictional placeholders."""

    def __init__(self, wf: SyntheticWorkforce) -> None:
        super().__init__()
        self._wf = wf

    def _dto(self, p: Person) -> EmployeeDTO:
        name = next(d[1] for d in DEPARTMENTS if d[0] == p.department_id)
        return EmployeeDTO(
            id=p.id,
            employee_number=f"SYN-{p.id:05d}",
            first_name="Synthetic",
            last_name=f"Person {p.id}",
            work_email=f"synthetic{p.id}@example.test",
            job_title="Synthetic role",
            department_id=p.department_id,
            department_name=name,
            manager_id=p.manager_id,
            location="Fictional office",
            hire_date=p.hire_date,
            employment_type="full_time"
            if p.fte == 1
            else "part_time"
            if p.fte > 0
            else "contractor",
            birth_date=date(1990, 1, 1),
            phone="+90 000 000 0000",
            home_city="Fictional city",
        )

    def search(
        self, *, query: str | None, department_id: int | None, limit: int, offset: int
    ) -> tuple[list[EmployeeDTO], int]:
        self.calls["search"] += 1
        rows = [
            self._dto(p)
            for p in self._wf.employed_on(self._wf.today)
            if department_id is None or p.department_id == department_id
        ]
        return rows[offset : offset + limit], len(rows)

    def get(self, employee_id: int) -> EmployeeDTO | None:
        self.calls["get"] += 1
        p = self._wf.people.get(employee_id)
        return self._dto(p) if p else None

    def get_many(self, employee_ids: Iterable[int]) -> list[EmployeeDTO]:
        self.calls["get_many"] += 1
        found = [self._wf.people.get(i) for i in dict.fromkeys(employee_ids)]
        return [self._dto(p) for p in found if p]

    def reports_of(self, manager_employee_id: int) -> frozenset[int]:
        """Current direct and indirect reports (people who left are not included)."""
        self.calls["reports_of"] += 1
        today = self._wf.today
        return frozenset(
            e
            for e in self._wf.tree_of(manager_employee_id)
            if self._wf.people[e].employed_on(today)
        )

    def compensation(self, employee_id: int) -> CompensationDTO | None:
        self.calls["compensation"] += 1
        p = self._wf.people.get(employee_id)
        if p is None:
            return None
        d = self._wf.today
        return CompensationDTO(
            p.id, "TRY", p.base_on(d), Decimal(p.bonus_pct), p.pay_grade, p.last_change_on(d)
        )

    def leave_balances(self, employee_id: int, year: int) -> list[LeaveBalanceDTO]:
        self.calls["leave_balances"] += 1
        return []

    def departments(self) -> list[DepartmentDTO]:
        self.calls["departments"] += 1
        return [DepartmentDTO(i, name, code, self._wf.heads[i]) for i, name, code, _ in DEPARTMENTS]


class FakeEmploymentHistory(_Counting):
    def __init__(self, wf: SyntheticWorkforce) -> None:
        super().__init__()
        self._wf = wf

    def spells(self, *, start: date, end: date) -> list[EmploymentSpellDTO]:
        self.calls["spells"] += 1
        return [
            s
            for s in self._wf.spells()
            if s.hire_date <= end and (s.termination_date is None or s.termination_date >= start)
        ]

    def age_bands(self, *, as_of: date) -> dict[int, str]:
        """A band per person from the id alone, so the company's random draws stay as they
        were. Every 23rd person has no usable birth date and is left out, as in the real
        adapter."""
        self.calls["age_bands"] += 1
        return {
            pid: AGE_BANDS[(pid * 7) % 10 * 3 // 10] for pid in self._wf.people if pid % 23 != 0
        }


class FakeAbsenceRecords(_Counting):
    def __init__(self, wf: SyntheticWorkforce) -> None:
        super().__init__()
        self._wf = wf

    def monthly_absence(self, *, start: date, end: date) -> list[MonthlyAbsenceDTO]:
        self.calls["monthly_absence"] += 1
        first = month_start(start)
        return [a for a in self._wf.absences if first <= a.month <= end]


class FakePayrollAggregates(_Counting):
    def __init__(self, wf: SyntheticWorkforce) -> None:
        super().__init__()
        self._wf = wf

    def monthly_cost(self, *, start: date, end: date) -> list[CostCellDTO]:
        self.calls["monthly_cost"] += 1
        first = month_start(start)
        return [c for c in self._wf.cost_cells if first <= c.month <= end]

    def pay_features(self, *, as_of: date, employee_ids: Iterable[int]) -> dict[int, PayFeatureDTO]:
        self.calls["pay_features"] += 1
        out: dict[int, PayFeatureDTO] = {}
        for e in employee_ids:
            p = self._wf.people.get(e)
            if p is None or p.hire_date > as_of:
                continue
            compa = float(p.base_on(as_of) / GRADE_MIDPOINT[p.pay_grade])
            out[e] = PayFeatureDTO(
                e, round(compa, 3), months_between(p.last_change_on(as_of), as_of)
            )
        return out


class FakeRecruitingPipeline(_Counting):
    def __init__(self, wf: SyntheticWorkforce) -> None:
        super().__init__()
        self._wf = wf

    def requisitions(self, *, start: date, end: date) -> list[RequisitionDTO]:
        self.calls["requisitions"] += 1
        out = []
        for r in self._wf.requisitions:
            closed = r.filled_on or r.cancelled_on
            if r.opened_on <= end and (closed is None or closed >= start):
                out.append(r.dto())
        return out


class FakePerformanceRecords(_Counting):
    def __init__(self, wf: SyntheticWorkforce) -> None:
        super().__init__()
        self._wf = wf

    def goal_outcomes(self, *, start: date, end: date) -> list[GoalOutcomeDTO]:
        self.calls["goal_outcomes"] += 1
        return [g for g in self._wf.goals if start <= g.due_on <= end]


class FakePerformanceFacts(_Counting):
    def __init__(self, wf: SyntheticWorkforce) -> None:
        super().__init__()
        self._wf = wf

    def released_cycles(self) -> list[tuple[int, str, date, date]]:
        self.calls["released_cycles"] += 1
        return list(self._wf.cycles)

    def ratings(self, cycle_id: int) -> list[RatingDTO]:
        self.calls["ratings"] += 1
        return list(self._wf.ratings.get(cycle_id, []))

    def latest_rating(self, employee_id: int) -> RatingDTO | None:
        self.calls["latest_rating"] += 1
        for cid, _name, _start, _end in reversed(self._wf.cycles):
            for r in self._wf.ratings[cid]:
                if r.employee_id == employee_id:
                    return r
        return None


class FakeSkillsDirectory(_Counting):
    def __init__(self, wf: SyntheticWorkforce) -> None:
        super().__init__()
        self._wf = wf

    def skills(self) -> list[SkillDTO]:
        self.calls["skills"] += 1
        return [SkillDTO(k, n, c) for k, n, c in SKILLS]

    def profile(self, employee_id: int) -> dict[str, int]:
        self.calls["profile"] += 1
        return dict(self._wf.skill_levels.get(employee_id, {}))

    def profiles(self, employee_ids: Iterable[int]) -> dict[int, dict[str, int]]:
        self.calls["profiles"] += 1
        return {
            e: dict(self._wf.skill_levels[e]) for e in employee_ids if e in self._wf.skill_levels
        }

    def courses(self) -> list[CourseDTO]:
        self.calls["courses"] += 1
        out = []
        for key, name, _category in SKILLS:
            for level in (2, 3, 4):
                out.append(
                    CourseDTO(f"{key}_l{level}", f"{name} level {level}", key, level, 4 * level)
                )
        return out


class FakeRoleMatcher(_Counting):
    """Stand-in for the Module 4 adapter: weighted share of required levels met, 0-100."""

    def __init__(self, wf: SyntheticWorkforce) -> None:
        super().__init__()
        self._wf = wf

    def roles(self) -> list[RoleDTO]:
        self.calls["roles"] += 1
        return list(ROLES)

    def scores(self, role_key: str, employee_ids: Iterable[int]) -> dict[int, float]:
        self.calls["scores"] += 1
        role = next(r for r in ROLES if r.key == role_key)
        total = sum(w for _k, _lvl, w in role.skills)
        out = {}
        for e in employee_ids:
            levels = self._wf.skill_levels.get(e, {})
            got = sum(w * min(1.0, levels.get(k, 0) / lvl) for k, lvl, w in role.skills)
            out[e] = round(got / total * 100, 1)
        return out


@dataclass
class FakePorts:
    """All fakes over one workforce, plus a ``Ports`` object that hands them out."""

    wf: SyntheticWorkforce
    core_hr: FakeCoreHRDirectory = field(init=False)
    employment_history: FakeEmploymentHistory = field(init=False)
    absence: FakeAbsenceRecords = field(init=False)
    payroll_aggregates: FakePayrollAggregates = field(init=False)
    recruiting_pipeline: FakeRecruitingPipeline = field(init=False)
    performance_records: FakePerformanceRecords = field(init=False)
    performance_facts: FakePerformanceFacts = field(init=False)
    skills: FakeSkillsDirectory = field(init=False)
    role_matcher: FakeRoleMatcher = field(init=False)

    def __post_init__(self) -> None:
        self.core_hr = FakeCoreHRDirectory(self.wf)
        self.employment_history = FakeEmploymentHistory(self.wf)
        self.absence = FakeAbsenceRecords(self.wf)
        self.payroll_aggregates = FakePayrollAggregates(self.wf)
        self.recruiting_pipeline = FakeRecruitingPipeline(self.wf)
        self.performance_records = FakePerformanceRecords(self.wf)
        self.performance_facts = FakePerformanceFacts(self.wf)
        self.skills = FakeSkillsDirectory(self.wf)
        self.role_matcher = FakeRoleMatcher(self.wf)

    def ports(self, base: Ports | None = None) -> Ports:
        """A ``Ports`` whose Module 3 sources are these fakes. Other fields keep ``base``."""
        p = base or Ports()

        def const(obj: Any) -> Callable[[Session], Any]:
            return lambda _db: obj

        p.core_hr = const(self.core_hr)
        p.employment_history = const(self.employment_history)
        p.absence = const(self.absence)
        p.payroll_aggregates = const(self.payroll_aggregates)
        p.recruiting_pipeline = const(self.recruiting_pipeline)
        p.performance_records = const(self.performance_records)
        p.performance_facts = const(self.performance_facts)
        p.skills = const(self.skills)
        return p

    def total_calls(self) -> Counter[str]:
        total: Counter[str] = Counter()
        for fake in (
            self.core_hr,
            self.employment_history,
            self.absence,
            self.payroll_aggregates,
            self.recruiting_pipeline,
            self.performance_records,
            self.performance_facts,
            self.skills,
            self.role_matcher,
        ):
            total.update(fake.calls)
        return total
