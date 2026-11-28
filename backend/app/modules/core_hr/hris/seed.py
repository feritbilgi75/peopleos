"""Module 1 HRIS demo data: contracts, job history, qualifications and a 24-month workforce history.

Everything here is FICTIONAL and labelled ``source = "synthetic_seed"`` on job-history rows.
A separate ``random.Random(412)`` drives it, so the values of the base seed
(``Random(411)``) never move.

Two parts:

* ``seed_hris`` always runs. It gives every existing employee a hire row, an active
  contract and sometimes qualifications. It adds no people and changes no existing column.
* ``seed_workforce_history`` is opt-in (``PEOPLEOS_SEED_HISTORY=1``). It simulates the last
  24 months month by month: people leave, replacements are hired. It terminates existing
  employees and adds new ones, so Module 4 counts move. The plan (R9) keeps it out of the
  default seed. Module 3 trains its attrition model on this history.

The leaving chance follows a hidden logistic model (``HIDDEN_COEFFICIENTS``). Module 3 can
check that its model recovers the signs. Absence, rating and pay-change features belong to
other work packages, so only tenure, pay position and the manager's team are used here.
"""

from __future__ import annotations

import math
import os
import random
import unicodedata
from collections import defaultdict
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from statistics import median
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.modules.core_hr.hris import domain as rules
from app.modules.core_hr.hris.models import (
    HrContract,
    HrJobHistory,
    HrQualification,
)
from app.modules.core_hr.models import (
    HrCompensation,
    HrDepartment,
    HrEmployee,
    HrLeaveBalance,
)
from app.platform.identity.accounts import AccountDirectory

if TYPE_CHECKING:
    from app.container import Ports

SEED = 412
SOURCE = "synthetic_seed"
HISTORY_ENV = "PEOPLEOS_SEED_HISTORY"
# The history ends here. It equals the frozen test clock, so no row lies in the future.
HISTORY_AS_OF = date(2026, 11, 24)
HISTORY_MONTHS = 24

# Hidden model behind who leaves (voluntary). Positive = raises the monthly chance.
HIDDEN_COEFFICIENTS: dict[str, float] = {
    "intercept": -5.35,
    "short_tenure": 1.2,  # 1 at hire, 0 after 36 months
    "low_pay_position": 3.0,  # 1 - pay / grade median, clipped to +-0.3
    "large_team": 0.5,  # (direct reports - 8) / 8, clipped to +-1
    "team_leavers": 2.0,  # leavers in the manager's team over 12 months / team size
}
INVOLUNTARY_PER_YEAR = 0.02  # random, not a positive label for Module 3
# Every leaver is replaced, about half of them within the same month. The base seed already
# hires about 9% more people per year than it loses, so no extra growth is added: today's
# headcount stays close to the requested size and the history still shows an upward trend.

DEGREES = [
    ("BSc Computer Science", "Example Technical University"),
    ("BA Business Administration", "Example State University"),
    ("MSc Data Science", "Example Institute of Technology"),
    ("BSc Industrial Engineering", "Example Technical University"),
    ("BA Psychology", "Example State University"),
]
CERTIFICATES = [
    ("Project Management Professional", "Example Project Institute"),
    ("Certified Scrum Master", "Example Agile Alliance"),
    ("First Aid Certificate", "Example Red Crescent Training"),
    ("Cloud Practitioner", "Example Cloud Academy"),
    ("Information Security Foundations", "Example Security Council"),
]
LANGUAGES = [
    ("English C1", "Example Language Institute"),
    ("German B2", "Example Language Institute"),
    ("Spanish B1", "Example Language Institute"),
]
LICENCES = [("Forklift licence", "Example Transport Authority")]


def seed_hris(db: Session, rng: random.Random, ports: Ports) -> None:
    """Called once by the module seed entry point. The ``rng`` argument is not used: this
    slice has its own ``Random(412)``, and the history is opt-in."""
    gen = random.Random(SEED)  # noqa: S311 - demo data, not security
    seed_baseline(db, gen, HISTORY_AS_OF)
    if os.environ.get(HISTORY_ENV, "").lower() in {"1", "true", "yes"}:
        seed_workforce_history(db, gen, HISTORY_AS_OF)


def _stamp(on: date) -> datetime:
    return datetime.combine(on, time(9, 0), tzinfo=UTC)


def _add_months(d: date, months: int) -> date:
    index = d.year * 12 + (d.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def _last_anniversary(hired: date, as_of: date) -> date:
    years = max(0, as_of.year - hired.year)
    while years > 0:
        try:
            candidate = hired.replace(year=hired.year + years)
        except ValueError:  # 29 February
            candidate = date(hired.year + years, 2, 28)
        if candidate <= as_of:
            return candidate
        years -= 1
    return hired


def _contract_for(e: HrEmployee, as_of: date) -> HrContract:
    """Active contract at ``as_of``. Contractors hold one-year fixed terms, renewed yearly."""
    hours = rules.DEFAULT_WEEKLY_HOURS[e.employment_type]
    if e.employment_type == "contractor":
        start = _last_anniversary(e.hire_date, as_of)
        end = start + timedelta(days=364)
        return HrContract(
            employee_id=e.id,
            contract_type="fixed_term",
            start_date=start,
            end_date=end,
            weekly_hours=hours,
            probation_end=None,
            status="active",
            created_by_user_id=None,
            created_at=_stamp(start),
        )
    return HrContract(
        employee_id=e.id,
        contract_type="permanent",
        start_date=e.hire_date,
        end_date=None,
        weekly_hours=hours,
        probation_end=e.hire_date + timedelta(days=180),
        status="active",
        created_by_user_id=None,
        created_at=_stamp(e.hire_date),
    )


def _hire_row(e: HrEmployee, title: str) -> HrJobHistory:
    return HrJobHistory(
        employee_id=e.id,
        effective_date=e.hire_date,
        change_type="hire",
        job_title=title,
        department_id=e.department_id,
        manager_id=e.manager_id,
        position_id=None,
        note=None,
        termination_type=None,
        source=SOURCE,
        recorded_by_user_id=None,
        recorded_at=_stamp(e.hire_date),
    )


def _qualifications(e: HrEmployee, gen: random.Random, as_of: date) -> list[HrQualification]:
    if gen.random() > 0.4:
        return []
    picks: list[tuple[str, str, str]] = []
    for kind, pool in (
        ("degree", DEGREES),
        ("certificate", CERTIFICATES),
        ("language", LANGUAGES),
        ("licence", LICENCES),
    ):
        weight = {"degree": 0.45, "certificate": 0.4, "language": 0.35, "licence": 0.05}[kind]
        if gen.random() < weight:
            title, issuer = gen.choice(pool)
            picks.append((kind, title, issuer))
    rows = []
    if not picks:
        picks.append(("language", *gen.choice(LANGUAGES)))
    for kind, title, issuer in picks[:2]:
        awarded = min(e.hire_date - timedelta(days=gen.randint(200, 3000)), as_of)
        expires = awarded + timedelta(days=365 * 3) if kind in {"certificate", "licence"} else None
        rows.append(
            HrQualification(
                employee_id=e.id,
                kind=kind,
                title=title,
                issuer=issuer,
                awarded_on=awarded,
                expires_on=expires,
            )
        )
    return rows


def seed_baseline(db: Session, gen: random.Random, as_of: date) -> None:
    """One hire row, one active contract and some qualifications per existing employee."""
    for e in db.execute(select(HrEmployee).order_by(HrEmployee.id)).scalars():
        title = e.job_title
        promoted = "Senior " in title and (as_of - e.hire_date).days > 900
        db.add(_hire_row(e, title.replace("Senior ", "") if promoted else title))
        if promoted:
            when = min(e.hire_date + timedelta(days=gen.randint(540, 800)), as_of)
            db.add(
                HrJobHistory(
                    employee_id=e.id,
                    effective_date=when,
                    change_type="promotion",
                    job_title=title,
                    department_id=e.department_id,
                    manager_id=e.manager_id,
                    position_id=None,
                    note=None,
                    termination_type=None,
                    source=SOURCE,
                    recorded_by_user_id=None,
                    recorded_at=_stamp(when),
                )
            )
        db.add(_contract_for(e, as_of))
        db.add_all(_qualifications(e, gen, as_of))
    db.flush()


# --- 24-month workforce history ---------------------------------------------------------


@dataclass(frozen=True)
class HistorySummary:
    voluntary_leavers: int
    involuntary_leavers: int
    hires: int
    active_before: int
    active_after: int


def _sigmoid(x: float) -> float:
    return 1.0 / (1.0 + math.exp(-x))


def _clip(x: float, low: float, high: float) -> float:
    return max(low, min(high, x))


def _ascii(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c)
    ).lower()


@dataclass(frozen=True)
class Vacancy:
    """What a leaver leaves behind. The replacement hire copies it."""

    department_id: int
    job_title: str
    manager_id: int | None
    pay_of: int  # employee whose pay row sets the grade of the replacement


def seed_workforce_history(
    db: Session,
    gen: random.Random,
    as_of: date = HISTORY_AS_OF,
    months: int = HISTORY_MONTHS,
) -> HistorySummary:
    employees = list(db.execute(select(HrEmployee).order_by(HrEmployee.id)).scalars())
    if not employees:
        return HistorySummary(0, 0, 0, 0, 0)
    by_id = {e.id: e for e in employees}
    comp = {c.employee_id: c for c in db.execute(select(HrCompensation)).scalars()}
    grade_median = {
        grade: Decimal(
            str(median(float(c.annual_base) for c in comp.values() if c.pay_grade == grade))
        )
        for grade in {c.pay_grade for c in comp.values()}
    }
    heads = {
        h for h in db.execute(select(HrDepartment.head_employee_id)).scalars() if h is not None
    }
    accounts = {a.employee_id for a in AccountDirectory(db).all_workforce()}
    protected = heads | {i for i in accounts if i is not None}
    domain = employees[0].work_email.split("@", 1)[1]
    pools = {
        "first": sorted({e.first_name for e in employees}),
        "last": sorted({e.last_name for e in employees}),
        "city": sorted({e.home_city for e in employees}),
        "location": sorted({e.location for e in employees}),
    }
    prefix = len(rules.EMPLOYEE_NUMBER_PREFIX)
    next_number = max(int(e.employee_number[prefix:]) for e in employees)

    active = {e.id for e in employees if e.status != "terminated"}
    reports: dict[int, set[int]] = defaultdict(set)
    for i in active:
        manager = by_id[i].manager_id
        if manager is not None:
            reports[manager].add(i)
    leaver_log: list[tuple[int, int | None]] = []  # (month index, manager id)
    pending: dict[int, list[Vacancy]] = defaultdict(list)  # month index -> vacancies to fill
    counts = {"voluntary": 0, "involuntary": 0, "hires": 0}
    active_before = len(active)

    def make_hire(vacancy: Vacancy, hire_on: date) -> None:
        nonlocal next_number
        next_number += 1
        first, last = gen.choice(pools["first"]), gen.choice(pools["last"])
        manager = vacancy.manager_id if vacancy.manager_id in active else None
        if manager is None:
            department = db.get(HrDepartment, vacancy.department_id)
            manager = department.head_employee_id if department else None
        title = vacancy.job_title.replace("Senior ", "")
        e = HrEmployee(
            employee_number=f"{rules.EMPLOYEE_NUMBER_PREFIX}{next_number}",
            first_name=first,
            last_name=last,
            work_email=f"{_ascii(first)}.{_ascii(last)}.{next_number}@{domain}",
            job_title=title,
            department_id=vacancy.department_id,
            manager_id=manager,
            location=gen.choice(pools["location"]),
            hire_date=hire_on,
            employment_type=gen.choices(["full_time", "part_time", "contractor"], [88, 7, 5])[0],
            birth_date=date(1970, 1, 1) + timedelta(days=gen.randint(0, 12000)),
            phone=f"+90 5{gen.randint(30, 59)} {gen.randint(100, 999)} {gen.randint(1000, 9999)}",
            home_city=gen.choice(pools["city"]),
            status="active",
        )
        db.add(e)
        db.flush()
        model_pay = comp.get(vacancy.pay_of)
        if model_pay is not None:
            factor = Decimal(str(round(gen.uniform(0.9, 1.1), 3)))
            pay = HrCompensation(
                employee_id=e.id,
                currency=model_pay.currency,
                annual_base=Decimal(round(grade_median[model_pay.pay_grade] * factor, -3)),
                bonus_target_pct=model_pay.bonus_target_pct,
                pay_grade=model_pay.pay_grade,
                effective_from=hire_on,
            )
            db.add(pay)
            comp[e.id] = pay
        for leave_type, entitled, used_max in (
            ("annual", 14, 6),
            ("sick", 10, 2),
            ("personal", 3, 1),
        ):
            db.add(
                HrLeaveBalance(
                    employee_id=e.id,
                    leave_type=leave_type,
                    year=as_of.year,
                    entitled_days=Decimal(entitled),
                    used_days=Decimal(gen.randint(0, used_max)),
                )
            )
        db.add(_contract_for(e, as_of))
        db.add(_hire_row(e, title))
        db.flush()
        by_id[e.id] = e
        active.add(e.id)
        if manager is not None:
            reports[manager].add(e.id)
        counts["hires"] += 1

    def leave(e: HrEmployee, month_index: int, on: date, voluntary: bool, last_day: date) -> None:
        if voluntary:
            old = (on - e.birth_date).days > 60 * 365
            reason = "retirement" if old and gen.random() < 0.7 else "resignation"
        elif e.employment_type == "contractor":
            reason = "end_of_contract"
        else:
            reason = "dismissal" if gen.random() < 0.6 else "redundancy"
        manager = e.manager_id
        vacancy = Vacancy(e.department_id, e.job_title, manager, e.id)
        db.add(
            HrJobHistory(
                employee_id=e.id,
                effective_date=on,
                change_type="termination",
                job_title=e.job_title,
                department_id=e.department_id,
                manager_id=manager,
                position_id=None,
                note=None,
                termination_type=rules.TERMINATION_REASONS[reason],
                source=SOURCE,
                recorded_by_user_id=None,
                recorded_at=_stamp(on),
            )
        )
        e.status = "terminated"
        e.termination_date = on
        e.termination_reason = reason
        e.manager_id = None
        for contract in db.execute(
            select(HrContract).where(HrContract.employee_id == e.id, HrContract.status == "active")
        ).scalars():
            if contract.start_date > on:  # a contractor's renewal that came after the exit
                contract.start_date = _last_anniversary(e.hire_date, on)
                contract.created_at = _stamp(contract.start_date)
            contract.status = "ended"
            if contract.end_date is None or contract.end_date > on:
                contract.end_date = on
        db.flush()
        active.discard(e.id)
        if manager is not None:
            reports[manager].discard(e.id)
        leaver_log.append((month_index, manager))
        counts["voluntary" if voluntary else "involuntary"] += 1
        # Half of the vacancies are filled within the month, the rest in the next month.
        # A vacancy still open at the end of the history stays open.
        hire_on = min(last_day, on + timedelta(days=gen.randint(1, 20)))
        if gen.random() < 0.5 and hire_on > on:
            make_hire(vacancy, hire_on)
        else:
            pending[month_index + 1].append(vacancy)

    first_month = _add_months(as_of, -months + 1)
    for m in range(months):
        month_start = _add_months(first_month, m)
        month_end = _add_months(month_start, 1) - timedelta(days=1)
        last_day = min(month_end, as_of)
        for vacancy in pending.pop(m, []):
            span_days = (last_day - month_start).days
            make_hire(vacancy, month_start + timedelta(days=gen.randint(0, span_days)))
        team_leavers: dict[int, int] = defaultdict(int)
        for idx, mgr in leaver_log:
            if m - 12 <= idx < m and mgr is not None:
                team_leavers[mgr] += 1
        mid = month_start + timedelta(days=14)
        for i in sorted(active):
            e = by_id[i]
            if e.hire_date >= month_start or i in protected or reports.get(i):
                continue
            tenure_months = (mid - e.hire_date).days / 30.4
            pay = comp.get(i)
            midpoint = grade_median.get(pay.pay_grade) if pay else None
            compa = float(pay.annual_base / midpoint) if pay and midpoint else 1.0
            manager = e.manager_id
            span = len(reports[manager]) if manager is not None else 8
            lost = team_leavers.get(manager, 0) if manager is not None else 0
            logit = (
                HIDDEN_COEFFICIENTS["intercept"]
                + HIDDEN_COEFFICIENTS["short_tenure"] * _clip(1 - tenure_months / 36, 0, 1)
                + HIDDEN_COEFFICIENTS["low_pay_position"] * _clip(1 - compa, -0.3, 0.3)
                + HIDDEN_COEFFICIENTS["large_team"] * _clip((span - 8) / 8, -1, 1)
                + HIDDEN_COEFFICIENTS["team_leavers"] * (lost / max(span + lost, 1))
            )
            voluntary = gen.random() < _sigmoid(logit)
            involuntary = gen.random() < INVOLUNTARY_PER_YEAR / 12
            if not (voluntary or involuntary):
                continue
            earliest = max(month_start, e.hire_date + timedelta(days=1))
            if earliest > last_day:
                continue
            on = earliest + timedelta(days=gen.randint(0, (last_day - earliest).days))
            leave(e, m, on, voluntary, last_day)
    return HistorySummary(
        voluntary_leavers=counts["voluntary"],
        involuntary_leavers=counts["involuntary"],
        hires=counts["hires"],
        active_before=active_before,
        active_after=len(active),
    )
