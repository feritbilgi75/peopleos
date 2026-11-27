"""Decision support application service (PDF §4.2.3; FR-DECISION-001…005).

Scope: HR may analyse anyone; managers only their direct and indirect reports;
employees only themselves (self-development view, never persisted as a recommendation).
Recommendations are proposals until a human accepts or dismisses them.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.core_hr.ports import CoreHRDirectory, EmployeeDTO
from app.modules.experience.decision import scoring
from app.modules.experience.decision.models import XpRecommendation, XpRoleRequirement
from app.modules.experience.support import deny, record
from app.modules.talent.ports import SkillsDirectory
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Permission, Principal


class InvalidDecisionInput(AppError):
    status_code = 422
    code = "invalid_input"


@dataclass(frozen=True)
class RoleView:
    key: str
    title: str
    description: str
    skills: list[dict[str, Any]]
    updated_at: datetime


@dataclass(frozen=True)
class AnalysisView:
    employee_id: int
    employee_name: str
    job_title: str
    role_key: str
    role_title: str
    score: float
    breakdown: list[dict[str, Any]]
    courses: list[dict[str, Any]]
    explanation: str


@dataclass(frozen=True)
class RecommendationView:
    id: int
    kind: str
    status: str
    analysis: AnalysisView
    created_by: str
    created_at: datetime
    reviewed_by: str | None
    reviewed_at: datetime | None
    review_note: str | None


class DecisionService:
    def __init__(
        self,
        db: Session,
        directory: CoreHRDirectory,
        skills: SkillsDirectory,
        accounts: AccountDirectory,
        audit: AuditService,
        clock: Clock,
        meta: RequestMeta,
    ) -> None:
        self._db = db
        self._dir = directory
        self._skills = skills
        self._accounts = accounts
        self._audit = audit
        self._clock = clock
        self._meta = meta

    # --- Catalogue ---------------------------------------------------------------

    def skill_names(self) -> dict[str, str]:
        return {s.key: s.name for s in self._skills.skills()}

    def roles(self) -> list[RoleView]:
        rows = self._db.execute(
            select(XpRoleRequirement)
            .where(XpRoleRequirement.is_active.is_(True))
            .order_by(XpRoleRequirement.title)
        ).scalars()
        return [RoleView(r.key, r.title, r.description, list(r.skills), r.updated_at) for r in rows]

    def save_role(
        self,
        p: Principal | None,
        *,
        key: str,
        title: str,
        description: str,
        skills: list[dict[str, Any]],
    ) -> RoleView:
        known = self.skill_names()
        if not 1 <= len(skills) <= 12:
            raise InvalidDecisionInput("A role needs between 1 and 12 skills.")
        clean = []
        seen = set()
        for s in skills:
            k, level, weight = s.get("skill_key"), s.get("level"), s.get("weight")
            if k not in known or k in seen:
                raise InvalidDecisionInput("Each skill must be a known, unique skill.")
            if not (isinstance(level, int) and 1 <= level <= 5):
                raise InvalidDecisionInput("Skill levels go from 1 to 5.")
            if not (isinstance(weight, int) and 1 <= weight <= 5):
                raise InvalidDecisionInput("Weights go from 1 to 5.")
            seen.add(k)
            clean.append({"skill_key": k, "level": level, "weight": weight})
        key = key.strip().lower()
        if not key.replace("_", "").isalnum() or len(key) > 40:
            raise InvalidDecisionInput("The role key may contain letters, digits and underscores.")
        row = self._db.execute(
            select(XpRoleRequirement).where(XpRoleRequirement.key == key)
        ).scalar_one_or_none()
        now = self._clock.now()
        if row is None:
            row = XpRoleRequirement(key=key, is_active=True)
            self._db.add(row)
        row.title, row.description, row.skills = title.strip(), description.strip(), clean
        row.updated_at, row.updated_by_user_id = now, p.user_id if p else None
        self._db.flush()
        if p is not None:
            record(self._audit, self._meta, p, "role_requirement.saved", f"role:{key}")
        return RoleView(row.key, row.title, row.description, clean, row.updated_at)

    def _role(self, key: str) -> XpRoleRequirement:
        row = self._db.execute(
            select(XpRoleRequirement).where(
                XpRoleRequirement.key == key, XpRoleRequirement.is_active.is_(True)
            )
        ).scalar_one_or_none()
        if row is None:
            raise NotFound("Role profile not found.")
        return row

    # --- Scope ---------------------------------------------------------------------

    def _team(self, p: Principal) -> frozenset[int]:
        if p.employee_id is None or not p.has(Permission.EMPLOYEE_READ_TEAM):
            return frozenset()
        return self._dir.reports_of(p.employee_id)

    def _in_scope(self, p: Principal, employee_id: int) -> bool:
        if p.has(Permission.EMPLOYEE_READ_ALL):
            return True
        return employee_id in self._team(p)

    # --- Analysis ------------------------------------------------------------------

    def _analyse(self, emp: EmployeeDTO, role: XpRoleRequirement) -> AnalysisView:
        names = self.skill_names()
        reqs = [scoring.RequiredSkill(s["skill_key"], s["level"], s["weight"]) for s in role.skills]
        result = scoring.score(self._skills.profile(emp.id), reqs)
        courses = scoring.suggest_courses(result, self._skills.courses())
        return AnalysisView(
            employee_id=emp.id,
            employee_name=f"{emp.first_name} {emp.last_name}",
            job_title=emp.job_title,
            role_key=role.key,
            role_title=role.title,
            score=result.score,
            breakdown=[
                {
                    "skill_key": c.skill_key,
                    "skill_name": names.get(c.skill_key, c.skill_key),
                    "required": c.required,
                    "actual": c.actual,
                    "weight": c.weight,
                    "max_points": c.max_points,
                    "points": c.points,
                    "gap": c.gap,
                }
                for c in result.contributions
            ],
            courses=[
                {
                    "course_key": s.course.key,
                    "title": s.course.title,
                    "hours": s.course.hours,
                    "target_level": s.course.target_level,
                    "skill_key": s.addresses.skill_key,
                    "skill_name": names.get(s.addresses.skill_key, s.addresses.skill_key),
                    "gap": s.addresses.gap,
                }
                for s in courses
            ],
            explanation=scoring.explain(result, names),
        )

    def my_profile(self, p: Principal) -> list[dict[str, Any]]:
        if p.employee_id is None:
            return []
        names = self.skill_names()
        levels = self._skills.profile(p.employee_id)
        return [
            {"skill_key": k, "skill_name": names.get(k, k), "level": v}
            for k, v in sorted(levels.items(), key=lambda kv: names.get(kv[0], kv[0]))
        ]

    def self_analysis(self, p: Principal, role_key: str) -> AnalysisView:
        """An employee compares themself with a role profile. Nothing is stored."""
        if p.employee_id is None:
            raise NotFound("No employee record is linked to this account.")
        emp = self._dir.get(p.employee_id)
        assert emp is not None
        return self._analyse(emp, self._role(role_key))

    def analyse(self, p: Principal, employee_id: int, role_key: str) -> AnalysisView:
        emp = self._dir.get(employee_id)
        if emp is None:
            raise NotFound("Employee not found.")
        if not self._in_scope(p, employee_id):
            raise deny(self._audit, self._meta, p, f"employee:{employee_id}:skills", "out_of_scope")
        return self._analyse(emp, self._role(role_key))

    def match(
        self, p: Principal, role_key: str, *, department_id: int | None, limit: int
    ) -> list[AnalysisView]:
        """Rank the people in the caller's scope for a role profile (live, not stored)."""
        role = self._role(role_key)
        if p.has(Permission.EMPLOYEE_READ_ALL):
            emps, _ = self._dir.search(
                query=None, department_id=department_id, limit=10_000, offset=0
            )
        else:
            team = self._team(p)
            emps = [e for i in sorted(team) if (e := self._dir.get(i)) is not None]
            if department_id is not None:
                emps = [e for e in emps if e.department_id == department_id]
        reqs = [scoring.RequiredSkill(s["skill_key"], s["level"], s["weight"]) for s in role.skills]
        profiles = self._skills.profiles(e.id for e in emps)
        scorer = scoring.make_scorer(reqs)
        scores = {e.id: scorer(profiles.get(e.id, {})) for e in emps}
        # Same order as sorting everyone and slicing (the key ends in the unique id).
        ranked = heapq.nsmallest(limit, emps, key=lambda e: (-scores[e.id], e.last_name, e.id))
        return [self._analyse(e, role) for e in ranked]

    # --- Recommendations & human review -------------------------------------------------

    def propose(
        self, p: Principal, employee_id: int, role_key: str, kind: str
    ) -> RecommendationView:
        if kind not in ("role_match", "development"):
            raise InvalidDecisionInput("Unknown recommendation type.")
        a = self.analyse(p, employee_id, role_key)
        role = self._role(role_key)
        rec = XpRecommendation(
            kind=kind,
            subject_employee_id=employee_id,
            role_key=role_key,
            role_version_at=role.updated_at,
            score=a.score,
            breakdown=a.breakdown,
            courses=a.courses,
            explanation=a.explanation,
            status="proposed",
            created_by_user_id=p.user_id,
            created_at=self._clock.now(),
        )
        self._db.add(rec)
        self._db.flush()
        record(
            self._audit,
            self._meta,
            p,
            "recommendation.created",
            f"recommendation:{rec.id}",
            {"kind": kind, "role": role_key, "employee": employee_id},
        )
        return self._view(rec)

    def recommendations(self, p: Principal, status: str | None) -> list[RecommendationView]:
        q = select(XpRecommendation)
        if not p.has(Permission.EMPLOYEE_READ_ALL):
            team = self._team(p)
            q = q.where(
                or_(
                    XpRecommendation.created_by_user_id == p.user_id,
                    XpRecommendation.subject_employee_id.in_(team or {-1}),
                )
            )
        if status:
            q = q.where(XpRecommendation.status == status)
        rows = self._db.execute(q.order_by(XpRecommendation.id.desc()).limit(100)).scalars()
        return [self._view(r) for r in rows]

    def review(
        self, p: Principal, rec_id: int, decision: str, note: str | None
    ) -> RecommendationView:
        rec = self._db.execute(
            select(XpRecommendation)
            .where(XpRecommendation.id == rec_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        ).scalar_one_or_none()
        if rec is None:
            raise NotFound("Recommendation not found.")
        if not self._in_scope(p, rec.subject_employee_id):
            raise deny(self._audit, self._meta, p, f"recommendation:{rec.id}", "out_of_scope")
        if rec.created_by_user_id == p.user_id:
            # Four-eyes: the human check must be a second person, not the proposer.
            raise deny(self._audit, self._meta, p, f"recommendation:{rec.id}", "self_review")
        if decision not in ("accept", "dismiss"):
            raise InvalidDecisionInput("Choose accept or dismiss.")
        note = (note or "").strip() or None
        if decision == "dismiss" and not note:
            raise InvalidDecisionInput("Say why you are dismissing this recommendation.")
        if rec.status != "proposed":
            raise Conflict(
                "This recommendation has already been reviewed.", code="already_reviewed"
            )
        rec.status = "accepted" if decision == "accept" else "dismissed"
        rec.reviewed_by_user_id = p.user_id
        rec.reviewed_at = self._clock.now()
        rec.review_note = note
        self._db.flush()
        record(
            self._audit,
            self._meta,
            p,
            "recommendation.reviewed",
            f"recommendation:{rec.id}",
            {"decision": rec.status},
        )
        return self._view(rec)

    def _view(self, r: XpRecommendation) -> RecommendationView:
        emp = self._dir.get(r.subject_employee_id)
        users = self._accounts.by_ids(
            [i for i in (r.created_by_user_id, r.reviewed_by_user_id) if i is not None]
        )
        analysis = AnalysisView(
            employee_id=r.subject_employee_id,
            employee_name=f"{emp.first_name} {emp.last_name}" if emp else "Former employee",
            job_title=emp.job_title if emp else "",
            role_key=r.role_key,
            role_title=next((x.title for x in self.roles() if x.key == r.role_key), r.role_key),
            score=r.score,
            breakdown=list(r.breakdown),
            courses=list(r.courses),
            explanation=r.explanation,
        )
        return RecommendationView(
            id=r.id,
            kind=r.kind,
            status=r.status,
            analysis=analysis,
            created_by=users[r.created_by_user_id].display_name
            if r.created_by_user_id in users
            else "Former user",
            created_at=r.created_at,
            reviewed_by=users[r.reviewed_by_user_id].display_name
            if r.reviewed_by_user_id in users
            else None,
            reviewed_at=r.reviewed_at,
            review_note=r.review_note,
        )
