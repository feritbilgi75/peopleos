"""Module 2 performance and goals: fictional demo data.

Called once by ``seed_talent`` with its own generator (``Random(4133)``), so the existing
seed values (``Random(411)``) never move. Output depends only on the organisation size, and
rows are written with bulk inserts (5,000 employees run in seconds).

What it writes:
- Six review cycles: five released (2024 H1 to 2026 H1) and the current 2026 H2 cycle in its
  self review phase.
- Company and department objectives each cycle, and for every employee one key result under
  their department objective. About six in ten also have a KPI of their own.
- Released cycles: submitted self and manager reviews with final ratings (a few calibrated).
  The rating follows the employee's goal progress, plus noise.
- The current cycle: partly submitted self reviews, one check-in per measured goal.
- A small 360 and notes demo around the demo employee and the demo manager.

Draw order is fixed: cycles in order, employees by id, then the demo extras and notes.
"""

from __future__ import annotations

import random
import uuid
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, insert, select
from sqlalchemy.orm import Session

from app.modules.core_hr.ports import DepartmentDTO, EmployeeDTO
from app.modules.talent.performance import cycle as cycle_rules
from app.modules.talent.performance.models import (
    TaFeedbackNote,
    TaFeedbackRequest,
    TaFeedbackResponse,
    TaGoal,
    TaGoalCheckin,
    TaReview,
    TaReviewCycle,
)

if TYPE_CHECKING:
    from app.container import Ports

CHUNK = 5000
DEMO_EMPLOYEE = "ayla.demir@corvane.example"
DEMO_MANAGER = "mert.kaya@corvane.example"
# (name, start, end, status)
CYCLES = (
    ("2024 H1 review", date(2024, 1, 1), date(2024, 6, 30), "released"),
    ("2024 H2 review", date(2024, 7, 1), date(2024, 12, 31), "released"),
    ("2025 H1 review", date(2025, 1, 1), date(2025, 6, 30), "released"),
    ("2025 H2 review", date(2025, 7, 1), date(2025, 12, 31), "released"),
    ("2026 H1 review", date(2026, 1, 1), date(2026, 6, 30), "released"),
    ("2026 H2 review", date(2026, 7, 1), date(2026, 12, 31), "self_review"),
)
COMPANY_OBJECTIVES = (
    "Keep delivery reliable for customers",
    "Make Corvane a place people want to stay",
    "Grow with the customers we already have",
)
# Key result templates per department code: (title, unit, baseline, target).
KEY_RESULTS: dict[str, tuple[tuple[str, str, float, float], ...]] = {
    "ENG": (
        ("Shorten median pull request review time", "hours", 30, 12),
        ("Raise unit test coverage", "%", 62, 80),
        ("Cut production incidents", "per quarter", 9, 4),
    ),
    "PRD": (
        ("Ship planned roadmap items on time", "%", 55, 85),
        ("Run customer interviews", "interviews", 0, 12),
    ),
    "PPL": (
        ("Shorten time to hire", "days", 52, 38),
        ("Raise onboarding survey completion", "%", 40, 90),
    ),
    "FIN": (("Shorten the monthly close", "days", 9, 5), ("Cut invoice errors", "%", 4.0, 1.5)),
    "OPS": (
        ("Raise on-time delivery", "%", 88, 96),
        ("Lower handling cost per order", "EUR", 4.2, 3.6),
    ),
    "SAL": (
        ("Grow qualified pipeline", "k EUR", 400, 650),
        ("Raise proposal win rate", "%", 18, 27),
    ),
    "SUP": (
        ("Lower first response time", "minutes", 55, 25),
        ("Raise customer satisfaction", "%", 82, 91),
    ),
    "ITS": (
        ("Patch critical issues within SLA", "%", 70, 95),
        ("Shorten access request lead time", "hours", 24, 8),
    ),
}
DEFAULT_KEY_RESULTS = (("Finish planned team deliverables", "%", 40, 90),)
KPIS = (
    ("Focus hours per week", "hours", 18, 26),
    ("Peer review turnaround", "hours", 48, 24),
    ("Documentation pages kept current", "pages", 6, 18),
    ("Stakeholder updates sent on time", "%", 60, 95),
)
SELF_COMMENTS = (
    "I met most of my goals and I want more ownership next period.",
    "A busy period. I finished the main deliverables and I am learning from the misses.",
    "I worked closely with my team and kept my commitments.",
    "I would like clearer priorities and more time for development.",
)
MANAGER_COMMENTS = (
    "Reliable delivery and good collaboration with the team.",
    "Strong results on the main goals. Next step is to lead more of the planning.",
    "Solid period. We agreed to focus on communication in the next one.",
    "Meets expectations. Growth areas were discussed in the one-to-one.",
)
CALIBRATION_NOTES = (
    "Aligned with the department's other ratings.",
    "Adjusted after the cross-team calibration meeting.",
)
RECOGNITION = (
    "Thank you for staying late to unblock the release.",
    "Great demo today. The customer feedback was warm.",
    "Your documentation made my first week much easier.",
    "Thanks for covering the on-call shift.",
)
PRIVATE_NOTES = (
    "Try to share status earlier in the week. It helps the team plan.",
    "Your last review comments were clear and kind. Keep them coming.",
    "Please ask for help sooner when a task is blocked.",
)
RATING_WEIGHTS = {1: 4, 2: 12, 3: 44, 4: 30, 5: 10}


def _at(day: date, hour: int = 12) -> datetime:
    return datetime.combine(day, time(hour, 0), tzinfo=UTC)


def _bulk(db: Session, model: type, rows: list[dict[str, Any]]) -> None:
    for i in range(0, len(rows), CHUNK):
        db.execute(insert(model), rows[i : i + CHUNK])


def _employees(ports: Ports, db: Session) -> list[EmployeeDTO]:
    directory = ports.core_hr(db)
    found: list[EmployeeDTO] = []
    offset = 0
    while True:
        page, total = directory.search(query=None, department_id=None, limit=500, offset=offset)
        found += page
        offset += 500
        if offset >= total:
            break
    return sorted(found, key=lambda e: e.id)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


class _Ids:
    def __init__(self, db: Session, model: Any) -> None:
        self.next = int(db.execute(select(func.coalesce(func.max(model.id), 0))).scalar_one()) + 1

    def take(self) -> int:
        n = self.next
        self.next += 1
        return n


def _round_value(baseline: float, target: float, share: float) -> float:
    return round(baseline + (target - baseline) * share, 1)


class _Writer:
    """Collects goal and check-in rows for one cycle."""

    def __init__(
        self,
        rng: random.Random,
        ids: _Ids,
        goals: list[dict[str, Any]],
        checkins: list[dict[str, Any]],
        cycle_id: int,
        start: date,
        end: date,
        released: bool,
    ) -> None:
        self.rng = rng
        self.ids = ids
        self.goals = goals
        self.checkins = checkins
        self.cycle_id = cycle_id
        self.start = start
        self.end = end
        self.released = released
        self.mean = 0.72 if released else 0.4

    def measured(
        self,
        employee_id: int,
        kind: str,
        tpl: tuple[str, str, float, float],
        parent_id: int | None,
    ) -> float:
        """One key result or KPI. Returns its progress share (0 to 1)."""
        title, unit, baseline, target = tpl
        share = _clamp(self.rng.gauss(self.mean, 0.22), 0.0, 1.0)
        gid = self.ids.take()
        value = _round_value(baseline, target, share)
        touched = _at(self.end if self.released else date(2026, 11, 20), 9)
        self.goals.append(
            _goal_row(
                gid,
                self.cycle_id,
                "person",
                employee_id,
                None,
                parent_id,
                kind,
                title,
                unit,
                baseline,
                target,
                value,
                self.rng.choice((1.0, 1.0, 2.0)),
                self.end,
                _at(self.start, 9),
                touched,
            )
        )
        if not self.released:
            self.checkins.append(_checkin_row(gid, value, touched))
        return share

    def objective(self, employee_id: int, parent_id: int | None, title: str) -> int:
        gid = self.ids.take()
        self.goals.append(
            _goal_row(
                gid,
                self.cycle_id,
                "person",
                employee_id,
                None,
                parent_id,
                "objective",
                title,
                None,
                None,
                None,
                None,
                1.0,
                self.end,
                _at(self.start, 9),
                _at(self.start, 9),
            )
        )
        return gid


def seed_performance(db: Session, rng: random.Random, ports: Ports) -> None:
    """Called once by the module seed entry point."""
    people = _employees(ports, db)
    if not people:
        return
    departments: list[DepartmentDTO] = ports.core_hr(db).departments()
    code_of = {d.id: d.code for d in departments}
    by_email = {e.work_email: e for e in people}
    demo = by_email.get(DEMO_EMPLOYEE)
    demo_manager = by_email.get(DEMO_MANAGER)
    goal_ids = _Ids(db, TaGoal)
    cycles = _seed_cycles(db)
    goals: list[dict[str, Any]] = []
    checkins: list[dict[str, Any]] = []
    reviews: list[dict[str, Any]] = []
    progress_of: dict[tuple[int, int], float] = {}

    for cycle_id, (_name, start, end, status) in zip(cycles, CYCLES, strict=True):
        released = status == "released"
        staff = [e for e in people if e.hire_date <= end - timedelta(days=60)]
        dept_objective = _company_and_department_goals(
            goals, goal_ids, cycle_id, start, end, departments
        )
        writer = _Writer(rng, goal_ids, goals, checkins, cycle_id, start, end, released)
        for e in staff:
            parent = dept_objective.get(e.department_id)
            templates = KEY_RESULTS.get(code_of.get(e.department_id, ""), DEFAULT_KEY_RESULTS)
            shares: list[float] = []
            if e is demo or e is demo_manager:
                objective = writer.objective(
                    e.id, parent, "Raise the quality of my team's delivery"
                )
                shares += [writer.measured(e.id, "key_result", t, objective) for t in templates[:2]]
            else:
                shares.append(writer.measured(e.id, "key_result", rng.choice(templates), parent))
            if rng.random() < 0.6:
                shares.append(writer.measured(e.id, "kpi", rng.choice(KPIS), None))
            progress_of[(cycle_id, e.id)] = 100.0 * sum(shares) / len(shares)

        if released:
            _released_reviews(reviews, rng, cycle_id, staff, progress_of, end, demo)
        else:
            _current_reviews(reviews, rng, cycle_id, staff, demo)

    _bulk(db, TaGoal, goals)
    _bulk(db, TaGoalCheckin, checkins)
    _bulk(db, TaReview, reviews)
    _seed_feedback(db, rng, cycles, people, demo, demo_manager)
    _seed_notes(db, rng, people, demo, demo_manager)
    db.flush()


def _seed_cycles(db: Session) -> list[int]:
    rows = []
    for name, start, end, status in CYCLES:
        released = status == "released"
        rows.append(
            TaReviewCycle(
                name=name,
                period_start=start,
                period_end=end,
                status=status,
                self_due=end + timedelta(days=14) if released else end - timedelta(days=16),
                manager_due=end + timedelta(days=28) if released else end,
                created_by_user_id=None,
                created_at=_at(start - timedelta(days=14), 9),
                released_at=_at(end + timedelta(days=35), 9) if released else None,
            )
        )
    db.add_all(rows)
    db.flush()
    return [r.id for r in rows]


def _goal_row(
    gid: int,
    cycle_id: int,
    owner_kind: str,
    employee_id: int | None,
    department_id: int | None,
    parent_id: int | None,
    kind: str,
    title: str,
    unit: str | None,
    baseline: float | None,
    target: float | None,
    current: float | None,
    weight: float,
    due_on: date | None,
    created_at: datetime,
    updated_at: datetime,
) -> dict[str, Any]:
    return {
        "id": gid,
        "cycle_id": cycle_id,
        "owner_kind": owner_kind,
        "owner_employee_id": employee_id,
        "owner_department_id": department_id,
        "parent_goal_id": parent_id,
        "kind": kind,
        "title": title,
        "description": None,
        "unit": unit,
        "baseline": baseline,
        "target": target,
        "current": current,
        "weight": weight,
        "status": "active",
        "due_on": due_on,
        "created_by_user_id": None,
        "created_at": created_at,
        "updated_at": updated_at,
    }


def _checkin_row(goal_id: int, value: float, at: datetime) -> dict[str, Any]:
    return {"goal_id": goal_id, "value": value, "note": None, "by_user_id": None, "at": at}


def _company_and_department_goals(
    rows: list[dict[str, Any]],
    ids: _Ids,
    cycle_id: int,
    start: date,
    end: date,
    departments: list[DepartmentDTO],
) -> dict[int, int]:
    """Company objectives, then one objective per department under the first one."""
    company: list[int] = []
    for title in COMPANY_OBJECTIVES:
        gid = ids.take()
        company.append(gid)
        rows.append(
            _goal_row(
                gid,
                cycle_id,
                "company",
                None,
                None,
                None,
                "objective",
                title,
                None,
                None,
                None,
                None,
                1.0,
                end,
                _at(start, 9),
                _at(start, 9),
            )
        )
    out: dict[int, int] = {}
    for i, d in enumerate(sorted(departments, key=lambda x: x.id)):
        gid = ids.take()
        out[d.id] = gid
        rows.append(
            _goal_row(
                gid,
                cycle_id,
                "department",
                None,
                d.id,
                company[i % len(company)],
                "objective",
                f"{d.name}: deliver the plan for the period",
                None,
                None,
                None,
                None,
                1.0,
                end,
                _at(start, 9),
                _at(start, 9),
            )
        )
    return out


def _review_row(
    cycle_id: int,
    employee_id: int,
    reviewer_id: int | None,
    kind: str,
    ratings: dict[str, int],
    overall: int | None,
    comments: str | None,
    status: str,
    submitted_at: datetime | None,
) -> dict[str, Any]:
    return {
        "cycle_id": cycle_id,
        "employee_id": employee_id,
        "reviewer_employee_id": reviewer_id,
        "kind": kind,
        "ratings": ratings,
        "overall": overall,
        "comments": comments,
        "status": status,
        "submitted_at": submitted_at,
        "calibrated_overall": None,
        "calibration_note": None,
        "calibrated_by_user_id": None,
        "calibrated_at": None,
        "final_overall": None,
        "released_at": None,
    }


def _ratings_around(rng: random.Random, overall: int) -> dict[str, int]:
    return {
        key: int(_clamp(overall + rng.choice((-1, 0, 0, 1)), 1, 5))
        for key in cycle_rules.COMPETENCIES
    }


def _overall_from(rng: random.Random, progress_pct: float) -> int:
    """Goal progress moves the rating, noise keeps it from being a formula."""
    expected = 1.5 + progress_pct / 100.0 * 3.0 + rng.gauss(0.0, 0.6)
    return int(_clamp(round(expected), 1, 5))


def _released_reviews(
    rows: list[dict[str, Any]],
    rng: random.Random,
    cycle_id: int,
    staff: list[EmployeeDTO],
    progress_of: dict[tuple[int, int], float],
    end: date,
    demo: EmployeeDTO | None,
) -> None:
    submitted = _at(end + timedelta(days=10), 10)
    released_at = _at(end + timedelta(days=35), 9)
    for e in staff:
        everyone = e is demo
        if everyone or rng.random() < 0.92:
            overall = _overall_from(rng, progress_of[(cycle_id, e.id)])
            rows.append(
                {
                    **_review_row(
                        cycle_id,
                        e.id,
                        e.id,
                        "self",
                        _ratings_around(rng, overall),
                        overall,
                        rng.choice(SELF_COMMENTS),
                        "submitted",
                        submitted,
                    ),
                    "released_at": released_at,
                }
            )
        if e.manager_id is None or not (everyone or rng.random() < 0.97):
            continue
        overall = _overall_from(rng, progress_of[(cycle_id, e.id)])
        row = _review_row(
            cycle_id,
            e.id,
            e.manager_id,
            "manager",
            _ratings_around(rng, overall),
            overall,
            rng.choice(MANAGER_COMMENTS),
            "submitted",
            submitted + timedelta(days=7),
        )
        final = overall
        if not everyone and rng.random() < 0.1:
            final = int(_clamp(overall + rng.choice((-1, 1)), 1, 5))
            row.update(
                calibrated_overall=final,
                calibration_note=rng.choice(CALIBRATION_NOTES),
                calibrated_at=released_at - timedelta(days=3),
            )
        row.update(final_overall=final, released_at=released_at)
        rows.append(row)


def _current_reviews(
    rows: list[dict[str, Any]],
    rng: random.Random,
    cycle_id: int,
    staff: list[EmployeeDTO],
    demo: EmployeeDTO | None,
) -> None:
    for e in staff:
        if e is demo:
            continue  # the demo employee starts from an empty form
        roll = rng.random()
        if roll < 0.35:
            overall = int(_clamp(round(rng.gauss(3.4, 0.9)), 1, 5))
            rows.append(
                _review_row(
                    cycle_id,
                    e.id,
                    e.id,
                    "self",
                    _ratings_around(rng, overall),
                    overall,
                    rng.choice(SELF_COMMENTS),
                    "submitted",
                    _at(date(2026, 11, 20), 10),
                )
            )
        elif roll < 0.45:
            rows.append(
                _review_row(
                    cycle_id, e.id, e.id, "self", {"delivery": 3}, None, None, "draft", None
                )
            )


def _response_row(cycle_id: int, subject: int, rng: random.Random, day: date) -> dict[str, Any]:
    base = int(_clamp(round(rng.gauss(4.0, 0.6)), 1, 5))
    return {
        "id": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
        "cycle_id": cycle_id,
        "subject_employee_id": subject,
        "ratings": _ratings_around(rng, base),
        "comments": rng.choice(
            (
                "Clear communicator and easy to work with.",
                "Always follows through. Could delegate more.",
                "Helps others learn. Sometimes slow to say no.",
                None,
            )
        ),
        "submitted_on": day,
    }


def _seed_feedback(
    db: Session,
    rng: random.Random,
    cycles: list[int],
    people: list[EmployeeDTO],
    demo: EmployeeDTO | None,
    demo_manager: EmployeeDTO | None,
) -> None:
    if demo is None or demo_manager is None:
        return
    # Colleagues first (same manager), then the same department, then anyone else.
    rest = [e for e in people if e.id not in (demo.id, demo_manager.id)]
    rest.sort(
        key=lambda e: (
            e.manager_id != demo_manager.id,
            e.department_id != demo.department_id,
            e.id,
        )
    )
    peers = rest[:6]
    if len(peers) < 4:
        return
    requests: list[dict[str, Any]] = []
    responses: list[dict[str, Any]] = []

    def ask(
        cycle_id: int, subject: int, providers: list[EmployeeDTO], answered: int, day: date
    ) -> None:
        for i, p in enumerate(providers):
            done = i < answered
            requests.append(
                {
                    "cycle_id": cycle_id,
                    "subject_employee_id": subject,
                    "provider_employee_id": p.id,
                    "requested_by_user_id": None,
                    "status": "answered" if done else "requested",
                    "due_on": day + timedelta(days=21),
                    "created_on": day,
                }
            )
            if done:
                responses.append(_response_row(cycle_id, subject, rng, day + timedelta(days=5)))

    ask(cycles[4], demo.id, peers[:5], 5, date(2026, 2, 2))  # released: all five answered
    ask(cycles[5], demo.id, peers[:5], 3, date(2026, 10, 12))  # current: three of five answered
    ask(cycles[5], peers[0].id, [demo, peers[1], peers[2]], 0, date(2026, 11, 2))  # Ayla owes one
    _bulk(db, TaFeedbackRequest, requests)
    _bulk(db, TaFeedbackResponse, responses)


def _seed_notes(
    db: Session,
    rng: random.Random,
    people: list[EmployeeDTO],
    demo: EmployeeDTO | None,
    demo_manager: EmployeeDTO | None,
) -> None:
    rows: list[dict[str, Any]] = []
    base = datetime(2026, 11, 20, 9, 0, tzinfo=UTC)

    def note(src: int, dst: int, kind: str, text: str, visibility: str, days_ago: int) -> None:
        rows.append(
            {
                "from_employee_id": src,
                "to_employee_id": dst,
                "kind": kind,
                "text": text,
                "visibility": visibility,
                "created_at": base - timedelta(days=days_ago, hours=len(rows)),
            }
        )

    if demo is not None and demo_manager is not None:
        note(demo_manager.id, demo.id, "recognition", RECOGNITION[0], "shared", 3)
        note(demo_manager.id, demo.id, "note", PRIVATE_NOTES[0], "private", 9)
        note(demo.id, demo_manager.id, "recognition", RECOGNITION[3], "shared", 6)
    sample = rng.sample(people, min(len(people), 60))
    for i in range(0, len(sample) - 1, 2):
        src, dst = sample[i], sample[i + 1]
        if rng.random() < 0.7:
            note(
                src.id, dst.id, "recognition", rng.choice(RECOGNITION), "shared", rng.randint(1, 60)
            )
        else:
            note(src.id, dst.id, "note", rng.choice(PRIVATE_NOTES), "private", rng.randint(1, 60))
    _bulk(db, TaFeedbackNote, rows)
