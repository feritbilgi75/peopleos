"""Module 2 recruitment and applicant tracking: fictional demo data.

Called once by ``seed_talent`` with its own generator (``Random(4131)``), so the existing
seed values (``Random(411)``) never move. Deterministic for one organisation size and one
calendar date, and written in bulk (5,000 employees run in seconds).

It writes about 12 to 24 months of hiring history:
- requisitions in every state, a few waiting for approval, most closed or open;
- candidates (fictional, ``candidates.example`` e-mail), applications with CV text and history;
- explainable screening scores computed by the real ``screen`` function;
- interviews with panels and feedback, and hire or reject decisions.

Names and e-mail addresses are made up. No real person is described. Draw order is fixed:
requisitions first, then each requisition's applications in order.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import insert, select
from sqlalchemy.orm import Session

from app.modules.talent.models import TaSkill
from app.modules.talent.recruiting import pipeline as pl
from app.modules.talent.recruiting.models import (
    TaApplication,
    TaApplicationEvent,
    TaCandidate,
    TaHireDecision,
    TaInterview,
    TaInterviewFeedback,
    TaInterviewPanelist,
    TaRequisition,
    TaRequisitionKeyword,
    TaRequisitionSkill,
    TaScreeningResult,
)
from app.modules.talent.recruiting.screening import KeywordTerm, SkillTerm, screen
from app.modules.talent.recruiting.vocabulary import DEFAULT_SYNONYMS
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Role

if TYPE_CHECKING:
    from app.container import Ports

CHUNK = 5000
MIN_REQUISITIONS = 12
MAX_REQUISITIONS = 450
DEMO_MANAGER_NAME = "Mert Kaya"

FIRST = [
    "Aiden",
    "Beren",
    "Cleo",
    "Dara",
    "Eren",
    "Fiona",
    "Gael",
    "Hugo",
    "Iris",
    "Jules",
    "Kaia",
    "Lior",
    "Mina",
    "Nils",
    "Opal",
    "Pavel",
    "Quinn",
    "Rhea",
    "Sami",
    "Tara",
    "Ugo",
    "Vera",
    "Wren",
    "Xavi",
    "Yara",
    "Zeno",
]
LAST = [
    "Aldous",
    "Baran",
    "Castell",
    "Dorsey",
    "Ekman",
    "Falk",
    "Garrow",
    "Hollis",
    "Ibarra",
    "Jorvik",
    "Keane",
    "Lund",
    "Marlowe",
    "Nakai",
    "Orsini",
    "Pryce",
    "Quill",
    "Rasmus",
    "Soller",
    "Thorne",
    "Ulrich",
    "Vance",
    "Whitlock",
    "Yamada",
    "Zeller",
]
SOURCES = (("job_board", 40), ("referral", 25), ("agency", 15), ("other", 20))
DEPT_SKILLS: dict[str, list[str]] = {
    "ENG": ["python", "typescript", "sql", "cloud", "testing", "security", "communication"],
    "PRD": ["product_discovery", "ux_research", "data_analysis", "communication"],
    "PPL": ["employment_law", "coaching", "communication", "data_analysis"],
    "FIN": ["financial_modelling", "payroll_compliance", "data_analysis", "sql"],
    "OPS": ["data_analysis", "stakeholder_management", "communication", "negotiation"],
    "SAL": ["negotiation", "customer_empathy", "communication", "stakeholder_management"],
    "SUP": ["customer_empathy", "communication", "testing", "data_analysis"],
    "ITS": ["security", "cloud", "python", "communication"],
}
ROLE_TITLES: dict[str, list[str]] = {
    "ENG": ["Backend engineer", "Senior software engineer", "QA engineer", "Data engineer"],
    "PRD": ["Product manager", "Product designer", "UX researcher"],
    "PPL": ["HR specialist", "Talent partner", "Learning coordinator"],
    "FIN": ["Financial analyst", "Payroll specialist", "Internal auditor"],
    "OPS": ["Operations analyst", "Logistics coordinator", "Facilities lead"],
    "SAL": ["Account executive", "Sales engineer", "Partner manager"],
    "SUP": ["Support specialist", "Support engineer", "Customer success manager"],
    "ITS": ["Systems administrator", "Security analyst", "IT support technician"],
}
FILLER = [
    "Worked in small cross-functional teams.",
    "Wrote clear handover notes and documentation.",
    "Mentored two junior colleagues.",
    "Ran weekly planning with the team.",
    "Reduced a recurring manual task by half.",
    "Presented results to senior stakeholders.",
]
HIRE_REASONS = [
    "Strong results in every interview and a clear fit for the team.",
    "Best match for the required skills and ready to start soon.",
    "Panel agreed. Good examples of past work and steady judgement.",
]
REJECT_REASONS = [
    "Skills do not match the required level yet.",
    "Another candidate was a closer fit for this role.",
    "Salary expectations are outside the budget.",
]
WITHDRAW_REASONS = ["The candidate accepted another job.", "The candidate withdrew interest."]
NOTES = [
    "Clear examples and calm under questions.",
    "Good depth on the main skill. Less sure on the second.",
    "Communicates well. Would like to see more team experience.",
    "Solid answers, a few gaps on design choices.",
]


@dataclass
class _Plan:
    """What happens to one application: the stages it reached, with dates."""

    path: list[tuple[str, date]]
    hired: bool = False


@dataclass
class _Draft:
    candidate: TaCandidate
    req: TaRequisition
    plan: dict[str, Any]
    journey: _Plan
    cv: str
    applied_at: datetime


def _at(day: date, rng: random.Random) -> datetime:
    return datetime.combine(day, time(rng.randint(8, 17), rng.choice((0, 15, 30, 45))), tzinfo=UTC)


def _bulk(db: Session, model: type, rows: list[dict[str, Any]]) -> None:
    for i in range(0, len(rows), CHUNK):
        db.execute(insert(model), rows[i : i + CHUNK])


def _pick(rng: random.Random, weighted: tuple[tuple[str, int], ...]) -> str:
    return rng.choices([w[0] for w in weighted], [w[1] for w in weighted])[0]


def _status_for(rng: random.Random, age: int) -> str:
    """Older requisitions are mostly closed. Recent ones are open or still being prepared."""
    roll = rng.random()
    if age >= 180:
        return "closed" if roll < 0.75 else ("cancelled" if roll < 0.9 else "closed_unfilled")
    if age >= 60:
        if roll < 0.6:
            return "open"
        return "closed" if roll < 0.85 else ("on_hold" if roll < 0.95 else "cancelled")
    if roll < 0.7:
        return "open"
    return "pending" if roll < 0.8 else ("draft" if roll < 0.9 else "on_hold")


def _cv(rng: random.Random, skills: list[str], names: dict[str, str], quality: float) -> str:
    parts: list[str] = []
    for key in skills:
        if rng.random() < 0.2 + 0.75 * quality:
            term = rng.choice(DEFAULT_SYNONYMS.get(key, [names.get(key, key)]))
            parts.append(f"{rng.randint(1, 9)} years of experience with {term}.")
    parts.extend(rng.sample(FILLER, rng.randint(1, 3)))
    rng.shuffle(parts)
    return " ".join(parts)


def _journey(
    rng: random.Random, applied: date, today: date, quality: float, *, hire: bool, terminal: bool
) -> _Plan:
    """The stage path of one application. A stage that would fall after ``today`` is not reached,
    so recent applications stay early in the pipeline. A hire is always completed."""
    path: list[tuple[str, date]] = [("applied", applied)]
    steps = 4 if hire else int(max(0.0, min(4.0, quality * 4 + rng.uniform(-0.8, 0.8))))
    day = applied
    for stage in ("screening", "interview", "offer")[: min(steps, 3)]:
        nxt = day + timedelta(days=rng.randint(2, 9))
        if nxt > today and not hire:
            break
        day = min(today, nxt)
        path.append((stage, day))
    if hire:
        day = min(today, day + timedelta(days=rng.randint(2, 7)))
        path.append(("hired", day))
        return _Plan(path, hired=True)
    last = path[-1][0]
    ends = terminal or (last == "applied" and (today - applied).days > 40) or steps == 0
    if ends or (rng.random() < 0.35 and last != "offer" and (today - day).days > 20):
        final = "rejected" if rng.random() < 0.75 else "withdrawn"
        end = day + timedelta(days=rng.randint(1, 7))
        if end <= today:
            path.append((final, end))
    return _Plan(path)


def seed_recruiting(db: Session, rng: random.Random, ports: Ports) -> None:
    """Called once by the module seed entry point."""
    today = datetime.now(UTC).date()
    # Anchor "now" to the start of today, not the wall clock: a time read per call made two seeds
    # of the same day differ in every value clamped to it (feedback submitted_at).
    now = datetime.combine(today, time.min, tzinfo=UTC)
    directory = ports.core_hr(db)
    total = directory.search(query=None, department_id=None, limit=1, offset=0)[1]
    skills = {s.key: s for s in db.execute(select(TaSkill)).scalars()}
    if total == 0 or not skills:
        return
    skill_names = {k: s.name for k, s in skills.items()}
    accounts = AccountDirectory(db)
    creators = [a.user_id for a in accounts.with_roles([Role.HR_SPECIALIST])] or [0]
    approvers = [a.user_id for a in accounts.with_roles([Role.HR_ADMIN])] or [0]
    org = ports.org(db)

    # Hiring managers and panel pools come through the ports, never from hr_ tables.
    depts = [d for d in directory.departments() if d.code in DEPT_SKILLS]
    managers: dict[int, list[int]] = {}
    pools: dict[int, list[int]] = {}
    for d in depts:
        pool = [
            e.id for e in directory.search(query=None, department_id=d.id, limit=60, offset=0)[0]
        ]
        pools[d.id] = pool
        head = d.head_employee_id or (pool[0] if pool else None)
        managers[d.id] = [head] if head else []
    demo = directory.search(query=DEMO_MANAGER_NAME, department_id=None, limit=5, offset=0)[0]
    for e in demo:
        if e.job_title == "Engineering Manager" and e.department_id in managers:
            managers[e.department_id].append(e.id)
    depts = [d for d in depts if managers[d.id] and pools[d.id]]
    if not depts:
        return
    positions = {
        d.id: [p.id for p in org.positions(department_id=d.id, status="active")] for d in depts
    }
    user_of_manager = accounts.for_employees({m for ms in managers.values() for m in ms})

    # --- Requisitions -----------------------------------------------------------------
    count = max(MIN_REQUISITIONS, min(MAX_REQUISITIONS, total // 10))
    reqs: list[TaRequisition] = []
    plans: list[dict[str, Any]] = []
    for i in range(count):
        dept = depts[i % len(depts)]
        age = rng.randint(15, 120) if rng.random() < 0.45 else rng.randint(120, 700)
        status = _status_for(rng, age)
        prepared = status in ("draft", "pending")
        opened = None if prepared else today - timedelta(days=age)
        if opened is None:
            created = today - timedelta(days=rng.randint(1, 20))
        else:
            created = opened - timedelta(days=rng.randint(2, 9))
        hm = rng.choice(managers[dept.id])
        creator = rng.choice(creators)
        if hm in user_of_manager and rng.random() < 0.4:
            creator = user_of_manager[hm].user_id
        wanted = DEPT_SKILLS[dept.code]
        keys = [k for k in rng.sample(wanted, rng.randint(2, min(5, len(wanted)))) if k in skills]
        use_position = bool(positions[dept.id]) and rng.random() < 0.6
        req = TaRequisition(
            title=rng.choice(ROLE_TITLES[dept.code]),
            department_id=dept.id,
            position_id=rng.choice(positions[dept.id]) if use_position else None,
            hiring_manager_employee_id=hm,
            headcount=rng.choices([1, 2, 3], [70, 22, 8])[0],
            status="open" if status == "closed_unfilled" else status,
            visibility=rng.choices(["external", "both", "internal"], [80, 15, 5])[0],
            created_by_user_id=creator,
            approved_by_user_id=None if prepared else rng.choice(approvers),
            created_at=_at(created, rng),
            opened_at=_at(opened, rng) if opened else None,
        )
        reqs.append(req)
        plans.append({"status": status, "age": age, "keys": keys, "opened": opened, "dept": dept})
    db.add_all(reqs)
    db.flush()

    term_rows: list[dict[str, Any]] = []
    kw_rows: list[dict[str, Any]] = []
    for req, plan in zip(reqs, plans, strict=True):
        mine: list[dict[str, Any]] = [
            {
                "requisition_id": req.id,
                "skill_key": key,
                "min_level": rng.randint(2, 4),
                "weight": rng.randint(2, 5),
                "required": rng.random() < 0.35,
            }
            for key in plan["keys"]
        ]
        extras = rng.sample(
            ["agile", "mentoring", "roadmap", "audit", "reporting"], rng.randint(0, 2)
        )
        words: list[dict[str, Any]] = [
            {"requisition_id": req.id, "term": t, "weight": rng.randint(1, 3)} for t in extras
        ]
        term_rows.extend(mine)
        kw_rows.extend(words)
        plan["terms"], plan["kws"] = mine, words
    _bulk(db, TaRequisitionSkill, term_rows)
    _bulk(db, TaRequisitionKeyword, kw_rows)

    # --- Applications -----------------------------------------------------------------
    candidates: list[TaCandidate] = []
    applied_to: dict[int, set[int]] = {}  # id(candidate) -> requisition ids
    drafts: list[_Draft] = []
    for req, plan in zip(reqs, plans, strict=True):
        if plan["opened"] is None:
            continue
        window = max(1, min(60, plan["age"] - 1))
        filled = plan["status"] == "closed"
        terminal = plan["status"] in ("cancelled", "closed_unfilled") or filled
        hire_slots = req.headcount if filled else 0
        for n in range(rng.randint(5, 14)):
            applied = min(today, plan["opened"] + timedelta(days=rng.randint(0, window)))
            hire = n < hire_slots
            quality = rng.uniform(0.75, 1.0) if hire else rng.random()
            journey = _journey(rng, applied, today, quality, hire=hire, terminal=terminal)
            cand: TaCandidate | None = None
            if candidates and rng.random() < 0.08:
                pick = rng.choice(candidates)
                if req.id not in applied_to[id(pick)]:
                    cand = pick
            if cand is None:
                first, last = rng.choice(FIRST), rng.choice(LAST)
                cand = TaCandidate(
                    display_name=f"{first} {last}",
                    email=f"{first}.{last}.{len(candidates) + 1}@candidates.example".lower(),
                    source=_pick(rng, SOURCES),
                    created_at=_at(applied, rng),
                    retain_until=applied + timedelta(days=730),
                )
                candidates.append(cand)
                applied_to[id(cand)] = set()
            applied_to[id(cand)].add(req.id)
            cv = _cv(rng, plan["keys"], skill_names, quality)
            drafts.append(_Draft(cand, req, plan, journey, cv, _at(applied, rng)))
    db.add_all(candidates)
    db.flush()
    app_rows: list[tuple[TaApplication, _Draft]] = []
    for dr in drafts:
        stage, stage_day = dr.journey.path[-1]
        app_rows.append(
            (
                TaApplication(
                    candidate_id=dr.candidate.id,
                    requisition_id=dr.req.id,
                    stage=stage,
                    cv_text=dr.cv,
                    applied_at=dr.applied_at,
                    updated_at=_at(stage_day, rng),
                ),
                dr,
            )
        )
    apps = [a for a, _ in app_rows]
    db.add_all(apps)
    db.flush()

    # --- History, screening, interviews, decisions ------------------------------------
    events: list[dict[str, Any]] = []
    scores: list[dict[str, Any]] = []
    decisions: list[dict[str, Any]] = []
    interviews: list[tuple[TaInterview, list[int], str]] = []
    for row, draft in app_rows:
        journey, plan = draft.journey, draft.plan
        previous: str | None = None
        for stage, day in journey.path:
            reason = None
            if stage == "rejected":
                reason = rng.choice(REJECT_REASONS)
            elif stage == "withdrawn":
                reason = rng.choice(WITHDRAW_REASONS)
            elif stage == "hired":
                reason = rng.choice(HIRE_REASONS)
            events.append(
                {
                    "application_id": row.id,
                    "from_stage": previous,
                    "to_stage": stage,
                    "actor_user_id": rng.choice(creators),
                    "reason": reason,
                    "at": _at(day, rng),
                }
            )
            previous = stage
        stages = {s: d for s, d in journey.path}
        if len(journey.path) > 1 or rng.random() < 0.5:
            sk = [
                SkillTerm(
                    r["skill_key"],
                    skill_names[r["skill_key"]],
                    tuple(
                        skills[r["skill_key"]].keywords or DEFAULT_SYNONYMS.get(r["skill_key"], [])
                    ),
                    r["weight"],
                    r["required"],
                )
                for r in plan["terms"]
            ]
            result = screen(
                row.cv_text, sk, [KeywordTerm(k["term"], k["weight"]) for k in plan["kws"]]
            )
            scores.append(
                {
                    "application_id": row.id,
                    "score": result.score,
                    "rules_version": result.rules_version,
                    "computed_at": _at(min(today, stages["applied"] + timedelta(days=1)), rng),
                    "explanation": {
                        "terms": [
                            {
                                "kind": t.kind,
                                "label": t.label,
                                "weight": t.weight,
                                "required": t.required,
                                "matched": t.matched,
                                "matched_on": t.matched_on,
                                "snippets": list(t.snippets),
                            }
                            for t in result.terms
                        ],
                        "matched_weight": result.matched_weight,
                        "total_weight": result.total_weight,
                        "missing_required": list(result.missing_required),
                        "note": result.note,
                    },
                }
            )
        decided_on = stages.get("hired") or (stages.get("rejected") if "offer" in stages else None)
        if decided_on is not None and ("hired" in stages or rng.random() < 0.25):
            hire_done = "hired" in stages
            decisions.append(
                {
                    "application_id": row.id,
                    "outcome": "hire" if hire_done else "reject",
                    "reason": rng.choice(HIRE_REASONS if hire_done else REJECT_REASONS),
                    "start_date": decided_on + timedelta(days=rng.randint(14, 45))
                    if hire_done
                    else None,
                    "decided_by_user_id": rng.choice(approvers),
                    "decided_at": _at(decided_on, rng),
                }
            )
        if "interview" in stages:
            after = [
                d for s, d in journey.path if pl.STAGES.index(s) > pl.STAGES.index("interview")
            ]
            last_day = min(after) if after else today
            for _ in range(1 if rng.random() < 0.7 else 2):
                when = min(last_day, stages["interview"] + timedelta(days=rng.randint(0, 3)))
                pool = pools[plan["dept"].id]
                panel = rng.sample(pool, min(len(pool), rng.randint(2, 3)))
                at = _at(when, rng)
                interview = TaInterview(
                    application_id=row.id,
                    kind=rng.choice(pl.INTERVIEW_KINDS),
                    scheduled_at=at,
                    duration_min=rng.choice((30, 45, 60)),
                    status="completed" if at <= now else "scheduled",
                    created_by_user_id=rng.choice(creators),
                )
                interviews.append((interview, panel, "hired" if journey.hired else row.stage))
    _bulk(db, TaApplicationEvent, events)
    _bulk(db, TaScreeningResult, scores)
    _bulk(db, TaHireDecision, decisions)
    db.add_all([i for i, _, _ in interviews])
    db.flush()

    panelists: list[dict[str, Any]] = []
    feedback: list[dict[str, Any]] = []
    for interview, panel, final in interviews:
        base = 4.0 if final == "hired" else (2.5 if final == "rejected" else 3.2)
        for employee in panel:
            panelists.append({"interview_id": interview.id, "employee_id": employee})
            if interview.status != "completed" or rng.random() > 0.9:
                continue
            ratings = {
                c: max(1, min(5, round(base + rng.uniform(-1.2, 1.2))))
                for c in pl.FEEDBACK_CRITERIA
            }
            mean = sum(ratings.values()) / len(ratings)
            rec = (
                "strong_yes"
                if mean >= 4.2
                else "yes"
                if mean >= 3.4
                else "no"
                if mean >= 2.4
                else "strong_no"
            )
            feedback.append(
                {
                    "interview_id": interview.id,
                    "panelist_employee_id": employee,
                    "ratings": ratings,
                    "recommendation": rec,
                    "notes": rng.choice(NOTES),
                    "submitted_at": min(
                        now, interview.scheduled_at + timedelta(hours=rng.randint(1, 30))
                    ),
                }
            )
    _bulk(db, TaInterviewPanelist, panelists)
    _bulk(db, TaInterviewFeedback, feedback)

    # --- Close times ------------------------------------------------------------------
    hire_days: dict[int, date] = {}
    for dec in decisions:
        if dec["outcome"] == "hire":
            hire_days[dec["application_id"]] = dec["decided_at"].date()
    last_event: dict[int, date] = {}
    app_req = {a.id: a.requisition_id for a in apps}
    for ev in events:
        rid = app_req[ev["application_id"]]
        last_event[rid] = max(last_event.get(rid, date.min), ev["at"].date())
    hired_by_req: dict[int, list[date]] = {}
    for app_id, day in hire_days.items():
        hired_by_req.setdefault(app_req[app_id], []).append(day)
    for req, plan in zip(reqs, plans, strict=True):
        status = plan["status"]
        if status in ("closed", "cancelled", "closed_unfilled"):
            if status == "closed" and hired_by_req.get(req.id):
                day = max(hired_by_req[req.id])
                req.status = "closed"
            else:
                day = min(
                    today,
                    last_event.get(req.id, plan["opened"]) + timedelta(days=rng.randint(1, 10)),
                )
                req.status = "cancelled" if status == "cancelled" else "closed"
            req.closed_at = _at(day, rng)
    db.flush()
