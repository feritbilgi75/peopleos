"""Module 1 time, attendance and leave: fictional demo data.

Called once by ``seed_core_hr`` with its own generator (``Random(4123)``, derived from 412), so
the existing seed values (``Random(411)``) never move. Everything is deterministic for one
organisation size and one calendar date, and written with bulk inserts (5,000 employees run in
seconds). Draw order is fixed: ledger (no draws), absences, overtime weeks, detail weeks, flex.

What it writes:
- Opening ledger lines that explain every existing leave balance.
- 12 to 24 months of absences (taken leave, sickness, a few unpaid and unexcused days). The
  current year is derived from the balances, so taken days equal ``used_days``.
- Approved timesheets for weeks with overtime over the last 52 weeks (analytics history).
- Full week detail (entries, timesheets) for the demo people and a few of the manager's reports.
- A few flexible work arrangements, one of them waiting for a decision.
"""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import UTC, date, datetime, time, timedelta
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.core.clock import SystemClock
from app.modules.core_hr.attendance import domain as rules
from app.modules.core_hr.attendance.models import (
    HrAbsence,
    HrFlexArrangement,
    HrLeaveEntry,
    HrTimeEntry,
    HrTimesheet,
)
from app.modules.core_hr.models import HrDepartment, HrEmployee, HrLeaveBalance

if TYPE_CHECKING:
    from app.container import Ports

CHUNK = 5000
HISTORY_WEEKS = 52
DETAIL_WEEKS = 8
DETAIL_REPORTS = 12
DEMO_EMPLOYEE = "ayla.demir@corvane.example"
DEMO_MANAGER = "mert.kaya@corvane.example"
DEMO_PEOPLE = (
    DEMO_EMPLOYEE,
    DEMO_MANAGER,
    "selin.aydin@corvane.example",
    "deniz.arslan@corvane.example",
)
# Past-year episodes: (kind, weight, shortest, longest) in working days.
PAST_KINDS = (
    ("leave", 55, 2, 9),
    ("sick", 38, 1, 4),
    ("unpaid", 4, 1, 5),
    ("unexcused", 3, 1, 2),
)
BUSY_DEPARTMENTS = {"ENG": 0.14, "OPS": 0.14, "SUP": 0.14}
DEFAULT_OVERTIME_CHANCE = 0.07


def _at(day: date, hour: int = 12, minute: int = 0) -> datetime:
    return datetime.combine(day, time(hour, minute), tzinfo=UTC)


def _next_working_day(day: date) -> date:
    while not rules.is_working_day(day):
        day += timedelta(days=1)
    return day


def _add_working_days(day: date, count: int) -> date:
    """The date that is ``count`` working days after ``day`` (``day`` must be a working day)."""
    while count > 0:
        day += timedelta(days=1)
        if rules.is_working_day(day):
            count -= 1
    return day


def _bulk(db: Session, model: type, rows: list[dict[str, object]]) -> None:
    for i in range(0, len(rows), CHUNK):
        db.execute(insert(model), rows[i : i + CHUNK])


def _absence_row(employee_id: int, kind: str, start: date, end: date) -> dict[str, object]:
    return {
        "employee_id": employee_id,
        "kind": kind,
        "start_date": start,
        "end_date": end,
        "days": Decimal(rules.working_days_between(start, end)),
        "note": None,
        "recorded_by_user_id": None,
        "recorded_at": _at(end, 17),
    }


def _opening_ledger(db: Session) -> list[HrLeaveBalance]:
    """One grant line and, when days were used, one use line per existing balance."""
    balances = list(db.execute(select(HrLeaveBalance).order_by(HrLeaveBalance.id)).scalars())
    lines: list[dict[str, object]] = []
    for b in balances:
        base = {
            "employee_id": b.employee_id,
            "leave_type": b.leave_type,
            "year": b.year,
            "source": "adjustment",
            "reference": None,
            "reason": "opening balance",
            "created_by_user_id": None,
            "created_at": _at(date(b.year, 1, 1), 0),
        }
        lines.append({**base, "delta_days": b.entitled_days})
        if b.used_days > 0:
            lines.append({**base, "delta_days": -b.used_days})
    _bulk(db, HrLeaveEntry, lines)
    return balances


def _past_absences(
    rng: random.Random, employee: HrEmployee, anchor: date, last_day: date
) -> list[dict[str, object]]:
    """12 to 24 months of episodes, from the start of the window up to ``last_day``."""
    window = anchor - timedelta(days=rng.randint(365, 730))
    cursor = max(window, employee.hire_date + timedelta(days=1))
    rows: list[dict[str, object]] = []
    while True:
        cursor = _next_working_day(cursor + timedelta(days=rng.randint(25, 90)))
        if cursor > last_day:
            return rows
        kind, _, shortest, longest = rng.choices(PAST_KINDS, [k[1] for k in PAST_KINDS])[0]
        start = cursor
        end = _add_working_days(start, rng.randint(shortest, longest) - 1)
        if end > last_day:
            return rows
        rows.append(_absence_row(employee.id, kind, start, end))
        cursor = end + timedelta(days=1)


def _current_year_absences(
    rng: random.Random, employee_id: int, used: dict[str, Decimal], days: list[date]
) -> list[dict[str, object]]:
    """Episodes whose working days add up to the balances' ``used_days`` (no overlaps)."""
    episodes: list[tuple[str, int]] = []
    plan = (("annual", "leave", 2, 6), ("personal", "leave", 1, 1), ("sick", "sick", 1, 2))
    for leave_type, kind, shortest, longest in plan:
        left = int(used.get(leave_type, 0))
        while left > 0:
            n = min(left, rng.randint(shortest, longest))
            episodes.append((kind, n))
            left -= n
    if not episodes:
        return []
    rng.shuffle(episodes)
    free = len(days) - sum(n for _, n in episodes)
    gap = max(0, free // (len(episodes) + 1))
    cursor = rng.randint(0, gap) if gap else 0
    remaining = sum(n for _, n in episodes)
    rows = []
    for kind, n in episodes:
        start = min(cursor, len(days) - remaining)
        rows.append(_absence_row(employee_id, kind, days[start], days[start + n - 1]))
        remaining -= n
        cursor = start + n + (rng.randint(0, 2 * gap) if gap else 0)
    return rows


def _seed_absences(
    db: Session,
    rng: random.Random,
    employees: list[HrEmployee],
    balances: list[HrLeaveBalance],
    anchor: date,
) -> None:
    year = max((b.year for b in balances), default=anchor.year)
    used: dict[int, dict[str, Decimal]] = defaultdict(dict)
    for b in balances:
        if b.year == year:
            used[b.employee_id][b.leave_type] = b.used_days
    january = date(year, 1, 1)
    to_anchor = [
        d
        for d in (
            january + timedelta(days=i)
            for i in range((min(anchor, date(year, 12, 31)) - january).days + 1)
        )
        if rules.is_working_day(d)
    ]
    # Spread over the whole year when the anchor is too early to hold a full year of leave.
    year_days = (
        to_anchor
        if len(to_anchor) >= 30
        else [
            d
            for d in (january + timedelta(days=i) for i in range(365 if year % 4 else 366))
            if rules.is_working_day(d)
        ]
    )
    rows: list[dict[str, object]] = []
    for e in employees:
        rows.extend(_past_absences(rng, e, anchor, date(year - 1, 12, 31)))
        rows.extend(_current_year_absences(rng, e.id, used.get(e.id, {}), year_days))
    _bulk(db, HrAbsence, rows)


def _completed_weeks(anchor: date, count: int) -> list[tuple[int, int, date]]:
    """The last ``count`` finished ISO weeks before the anchor's week, oldest first."""
    this_monday = anchor - timedelta(days=anchor.weekday())
    mondays = [this_monday - timedelta(weeks=i) for i in range(count, 0, -1)]
    return [(*rules.week_of(m), m) for m in mondays]


def _seed_overtime_weeks(
    db: Session,
    rng: random.Random,
    employees: list[HrEmployee],
    dept_code: dict[int, str],
    anchor: date,
    skip: set[tuple[int, int, int]],
) -> None:
    weeks = _completed_weeks(anchor, HISTORY_WEEKS)
    rows: list[dict[str, object]] = []
    for e in employees:
        chance = BUSY_DEPARTMENTS.get(dept_code.get(e.department_id, ""), DEFAULT_OVERTIME_CHANCE)
        for iso_year, iso_week, monday in weeks:
            if monday < e.hire_date or rng.random() >= chance:
                continue
            if (e.id, iso_year, iso_week) in skip:
                continue
            overtime = 15 * rng.randint(2, 32)
            rows.append(
                {
                    "employee_id": e.id,
                    "iso_year": iso_year,
                    "iso_week": iso_week,
                    "status": "approved",
                    "total_minutes": rules.WEEKLY_LIMIT_MINUTES + overtime,
                    "overtime_minutes": overtime,
                    "submitted_at": _at(monday + timedelta(days=4), 17, 30),
                    "decided_by_user_id": None,
                    "decided_at": _at(monday + timedelta(days=7), 10),
                    "decision_note": None,
                }
            )
    _bulk(db, HrTimesheet, rows)


def _seed_detail_weeks(
    db: Session,
    rng: random.Random,
    group: list[HrEmployee],
    demo_employee_id: int | None,
    anchor: date,
) -> None:
    """Entries and timesheets for the last weeks, for the demo group only."""
    weeks = _completed_weeks(anchor, DETAIL_WEEKS)
    for e in group:
        for index, (iso_year, iso_week, monday) in enumerate(weeks):
            if monday < e.hire_date:
                continue
            latest = index == len(weeks) - 1
            overtime_week = rng.random() < 0.2
            sheet = HrTimesheet(
                employee_id=e.id, iso_year=iso_year, iso_week=iso_week, status="approved"
            )
            db.add(sheet)
            db.flush()
            total = 0
            for offset in range(5):
                day = monday + timedelta(days=offset)
                start = _at(day, 8, 30) + timedelta(minutes=10 * rng.randint(0, 6))
                hours = rng.choice((8.0, 8.5, 9.0)) + (1.5 if overtime_week and offset < 3 else 0)
                end = start + timedelta(minutes=int(hours * 60))
                minutes = rules.daily_minutes(start, end)
                total += minutes
                db.add(
                    HrTimeEntry(
                        employee_id=e.id,
                        work_date=day,
                        clock_in=start,
                        clock_out=end,
                        minutes=minutes,
                        source="clock" if rng.random() < 0.7 else "manual",
                        timesheet_id=sheet.id,
                        created_at=end,
                    )
                )
            sheet.total_minutes = total
            sheet.overtime_minutes = rules.weekly_overtime(total)
            sheet.submitted_at = _at(monday + timedelta(days=4), 17, 30)
            pending = latest and (e.id == demo_employee_id or rng.random() < 0.5)
            if pending:
                sheet.status = "submitted"
            else:
                sheet.decided_at = _at(monday + timedelta(days=7), 10)
    db.flush()


def _flex_row(
    employee_id: int,
    kind: str,
    weekdays: str,
    hours: Decimal | None,
    start: date,
    status: str,
    requested: datetime,
) -> dict[str, object]:
    return {
        "employee_id": employee_id,
        "kind": kind,
        "weekdays": weekdays,
        "weekly_hours": hours,
        "start_date": start,
        "end_date": None,
        "status": status,
        "requested_at": requested,
        "decided_by_user_id": None,
        "decided_at": None if status == "requested" else requested + timedelta(days=1),
        "decision_note": None,
    }


def _seed_flex(
    db: Session,
    rng: random.Random,
    employees: list[HrEmployee],
    demo: HrEmployee | None,
    report_ids: list[int],
    anchor: date,
) -> None:
    rows: list[dict[str, object]] = []
    long_ago = _at(anchor - timedelta(days=90), 9)
    skip = {demo.id} if demo else set()
    for e in employees:
        if e.id in skip:
            continue
        if e.employment_type == "part_time":
            hours = Decimal(rng.choice((20, 24, 30)))
            rows.append(
                _flex_row(e.id, "reduced_hours", "", hours, e.hire_date, "approved", long_ago)
            )
        elif rng.random() < 0.03:
            days = ",".join(rng.sample(("MON", "TUE", "WED", "THU", "FRI"), 2)).split(",")
            ordered = ",".join(d for d in rules.WEEKDAYS if d in days)
            rows.append(
                _flex_row(
                    e.id,
                    "remote_days",
                    ordered,
                    None,
                    anchor - timedelta(days=60),
                    "approved",
                    long_ago,
                )
            )
    if demo is not None:
        rows.append(
            _flex_row(
                demo.id,
                "remote_days",
                "MON,FRI",
                None,
                anchor - timedelta(days=120),
                "approved",
                long_ago,
            )
        )
    if report_ids:
        # Waiting for the manager: lets the approval screen show a real request.
        rows.append(
            _flex_row(
                report_ids[0],
                "compressed_week",
                "MON,TUE,WED,THU",
                Decimal(40),
                anchor + timedelta(days=14),
                "requested",
                _at(anchor - timedelta(days=1), 9),
            )
        )
    _bulk(db, HrFlexArrangement, rows)


def seed_attendance(db: Session, rng: random.Random, ports: Ports) -> None:
    """Called once by the module seed entry point."""
    anchor = SystemClock().now().date()
    employees = list(db.execute(select(HrEmployee).order_by(HrEmployee.id)).scalars())
    if not employees:
        return
    dept_code = {d.id: d.code for d in db.execute(select(HrDepartment)).scalars()}
    by_email = {e.work_email: e for e in employees}

    balances = _opening_ledger(db)
    _seed_absences(db, rng, employees, balances, anchor)

    demo = by_email.get(DEMO_EMPLOYEE)
    manager = by_email.get(DEMO_MANAGER)
    team_ids = sorted(ports.core_hr(db).reports_of(manager.id))[:DETAIL_REPORTS] if manager else []
    group = [by_email[m] for m in DEMO_PEOPLE if m in by_email]
    group += [e for e in employees if e.id in set(team_ids) and e not in group]
    skip = {(e.id, y, w) for e in group for y, w, _ in _completed_weeks(anchor, DETAIL_WEEKS)}
    _seed_overtime_weeks(db, rng, employees, dept_code, anchor, skip)
    _seed_detail_weeks(db, rng, group, demo.id if demo else None, anchor)
    report_ids = [i for i in team_ids if demo is None or i != demo.id]
    _seed_flex(db, rng, employees, demo, report_ids, anchor)
    db.flush()
