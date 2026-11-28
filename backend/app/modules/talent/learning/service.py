"""Module 2 learning and development: application service (no FastAPI imports).

Rules live in ``levels.py``, ``policy.py`` and ``recommend.py``. SQL lives in
``repository.py``. This layer checks who may act, runs each change in one transaction
and writes audit events. A denial writes ``access.denied`` first, then raises an error
the API layer commits before it returns 403 (or 404 for private reads).

Audit details hold keys and codes only: never notes, ratings or evidence text.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound
from app.modules.core_hr.ports import CoreHRDirectory
from app.modules.talent import support
from app.modules.talent.learning import levels, policy
from app.modules.talent.learning.levels import GapItem, Requirement
from app.modules.talent.learning.models import (
    TaCertificationType,
    TaEmployeeCertification,
    TaEnrolment,
    TaTrainingProgram,
)
from app.modules.talent.learning.recommend import (
    CertificationFact,
    CourseOption,
    EnrolmentFact,
    recommend,
)
from app.modules.talent.learning.repository import LearningRepository
from app.modules.talent.models import TaCourse
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Permission, Principal
from app.platform.notifications.service import EventPublisher

ADVICE = "Suggestions are advice. Enrolling is your decision."
TEAM_LIMIT = 100
CERT_LIMIT = 200


class LearningInvalid(AppError):
    status_code = 422
    code = "invalid_learning"

    def __init__(self, message: str, *, field: str | None = None, code: str | None = None) -> None:
        super().__init__(message, code=code)
        self.field = field


class AuditedHidden(NotFound):
    """A private read outside the caller's scope. The denial is audited, the answer is 404."""


# --- Views returned to the API layer --------------------------------------------------


@dataclass(frozen=True)
class SkillView:
    key: str
    name: str
    category: str


@dataclass(frozen=True)
class CourseView:
    key: str
    title: str
    skill_key: str
    skill_name: str
    target_level: int
    hours: int
    active: bool
    provider: str | None
    delivery: str | None
    capacity: int | None
    enrolled_count: int
    seats_left: int | None
    my_status: str | None  # enrolled | passed | None


@dataclass(frozen=True)
class ProgramCourseView:
    key: str
    title: str
    hours: int


@dataclass(frozen=True)
class ProgramView:
    key: str
    title: str
    description: str
    active: bool
    courses: list[ProgramCourseView]
    total_hours: int


@dataclass(frozen=True)
class EnrolmentView:
    id: int
    employee_id: int
    course_key: str
    course_title: str
    skill_name: str
    hours: int
    program_key: str | None
    status: str
    outcome: str | None
    enrolled_at: datetime
    completed_at: datetime | None


@dataclass(frozen=True)
class EnrolResult:
    items: list[EnrolmentView]


@dataclass(frozen=True)
class EmployeeSkillView:
    skill_key: str
    name: str
    category: str
    current_level: int | None
    current_source: str | None
    assessed_at: datetime | None
    self_level: int | None
    self_assessed_at: datetime | None


@dataclass(frozen=True)
class AssessmentView:
    id: int
    skill_key: str
    skill_name: str
    level: int
    source: str
    assessor_name: str | None
    note: str | None
    assessed_at: datetime


@dataclass(frozen=True)
class AssessmentResult:
    skill_key: str
    source: str
    level: int
    current_level: int | None
    self_level: int | None
    changed: bool


@dataclass(frozen=True)
class StepView:
    id: int
    path_name: str
    title: str
    position: int
    skills: int


@dataclass(frozen=True)
class GapView:
    skill_key: str
    skill_name: str
    required: int
    current: int
    gap: int
    weight: int


@dataclass(frozen=True)
class GapsView:
    needs_target: bool
    step: StepView | None
    items: list[GapView]
    skills_met: int
    skills_total: int


@dataclass(frozen=True)
class SuggestionView:
    kind: str
    skill_key: str | None
    course_key: str | None
    certification_id: int | None
    title: str
    hours: int | None
    reason: str


@dataclass(frozen=True)
class RecommendationsView:
    needs_target: bool
    step: StepView | None
    items: list[SuggestionView]
    advice: str


@dataclass(frozen=True)
class CertTypeView:
    key: str
    name: str
    skill_key: str | None
    skill_name: str | None
    grants_level: int | None
    validity_months: int | None


@dataclass(frozen=True)
class CertificationView:
    id: int
    employee_id: int
    employee_name: str
    type_key: str
    type_name: str
    skill_name: str | None
    issued_on: date
    expires_on: date | None
    status: str  # valid | expiring | expired | revoked
    status_text: str
    days_left: int | None
    evidence_ref: str | None


@dataclass(frozen=True)
class TeamMemberView:
    employee_id: int
    name: str
    job_title: str
    skills_count: int
    open_enrolments: int
    passed_courses: int
    expiring_certifications: int
    target_step: str | None
    gap_count: int
    gap_skills: list[str]


@dataclass(frozen=True)
class TeamGapView:
    skill_key: str
    skill_name: str
    people: int
    total_gap: int


@dataclass(frozen=True)
class TeamView:
    members: list[TeamMemberView]
    gaps: list[TeamGapView]


def add_months(day: date, months: int) -> date:
    """``day`` plus whole calendar months. The day is clamped to the month's last day."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


class LearningService:
    def __init__(
        self,
        repo: LearningRepository,
        directory: CoreHRDirectory,
        accounts: AccountDirectory,
        audit: AuditService,
        publisher: EventPublisher,
        clock: Clock,
        meta: RequestMeta,
    ) -> None:
        self._repo = repo
        self._dir = directory
        self._accounts = accounts
        self._audit = audit
        self._publisher = publisher
        self._clock = clock
        self._meta = meta

    # --- helpers -----------------------------------------------------------------------

    def _today(self) -> date:
        return self._clock.now().date()

    def _team(self, p: Principal) -> frozenset[int]:
        if p.employee_id is None or not p.has(Permission.LEARNING_TEAM):
            return frozenset()
        return self._dir.reports_of(p.employee_id)

    def _deny(self, p: Principal, target: str, reason: str) -> support.AuditedDenial:
        return support.deny(self._audit, self._meta, p, target, reason)

    def _hide(self, p: Principal, target: str, reason: str) -> AuditedHidden:
        support.deny(self._audit, self._meta, p, target, reason)
        return AuditedHidden("Not found.")

    def _record(self, p: Principal, event: str, target: str, **details: Any) -> None:
        support.record(self._audit, self._meta, p, event, target, details)

    def _employee(self, employee_id: int) -> Any:
        emp = self._dir.get(employee_id)
        if emp is None:
            raise NotFound("Employee not found.", code="employee_not_found")
        return emp

    def _scope_read(self, p: Principal, employee_id: int) -> None:
        """Read access to one person's data. Outside the scope the answer is 404."""
        reason = policy.view_denial(p, employee_id, self._team(p))
        if reason is not None:
            raise self._hide(p, f"employee:{employee_id}", reason)
        self._employee(employee_id)

    def _account_of(self, employee_id: int) -> int | None:
        acc = self._accounts.for_employees([employee_id]).get(employee_id)
        return None if acc is None else acc.user_id

    def _step_view(self, step: Any, path_name: str, skills: int) -> StepView:
        return StepView(step.id, path_name, step.title, step.position, skills)

    # --- catalogue ---------------------------------------------------------------------

    def skills(self) -> list[SkillView]:
        return [SkillView(s.key, s.name, s.category) for s in self._repo.skills()]

    def list_courses(
        self, p: Principal, *, query: str | None = None, skill_key: str | None = None
    ) -> list[CourseView]:
        hr = policy.is_hr(p)
        rows = self._repo.courses(include_inactive=hr, query=query, skill_key=skill_key)
        names = self._repo.skill_names()
        counts = self._repo.open_counts()
        mine: dict[str, str] = {}
        if p.employee_id is not None:
            for e in reversed(self._repo.enrolments_for(p.employee_id)):
                if e.status == "enrolled":
                    mine[e.course_key] = "enrolled"
                elif e.status == "completed" and e.outcome == "pass":
                    mine.setdefault(e.course_key, "passed")
        return [self._course_view(c, names, counts, mine.get(c.key)) for c in rows]

    @staticmethod
    def _course_view(
        c: TaCourse, names: dict[str, str], counts: dict[str, int], my_status: str | None
    ) -> CourseView:
        used = counts.get(c.key, 0)
        return CourseView(
            c.key,
            c.title,
            c.skill_key,
            names.get(c.skill_key, c.skill_key),
            c.target_level,
            c.hours,
            bool(c.active),
            c.provider,
            c.delivery,
            c.capacity,
            used,
            None if c.capacity is None else max(0, c.capacity - used),
            my_status,
        )

    def save_course(
        self, p: Principal, key: str, fields: dict[str, Any], *, create: bool
    ) -> CourseView:
        if self._repo.skill(fields["skill_key"]) is None:
            raise LearningInvalid("Unknown skill.", field="skill_key", code="unknown_skill")
        course = self._repo.course(key, lock=True)
        if create:
            if course is not None:
                raise Conflict("A course with this key exists.", code="course_exists")
            course = TaCourse(key=key, **fields)
            self._repo.add_course(course)
        else:
            if course is None:
                raise NotFound("Course not found.", code="course_not_found")
            capacity = fields.get("capacity")
            if capacity is not None and capacity < self._repo.open_count(key):
                raise Conflict(
                    "More people are enrolled than the new capacity.",
                    code="capacity_below_enrolled",
                )
            for name, value in fields.items():
                setattr(course, name, value)
            self._repo.add_course(course)
        self._record(p, "course.saved", f"course:{key}", created=create)
        counts = self._repo.open_counts()
        return self._course_view(course, self._repo.skill_names(), counts, None)

    def _program_view(
        self, program: TaTrainingProgram, members: dict[str, list[str]], by_key: dict[str, TaCourse]
    ) -> ProgramView:
        courses = [
            ProgramCourseView(k, by_key[k].title, by_key[k].hours)
            for k in members.get(program.key, [])
            if k in by_key
        ]
        return ProgramView(
            program.key,
            program.title,
            program.description,
            bool(program.active),
            courses,
            sum(c.hours for c in courses),
        )

    def list_programs(self, p: Principal) -> list[ProgramView]:
        members = self._repo.program_courses()
        by_key = {
            c.key: c for c in self._repo.courses(include_inactive=True, query=None, skill_key=None)
        }
        return [
            self._program_view(pr, members, by_key)
            for pr in self._repo.programs(include_inactive=policy.is_hr(p))
        ]

    def save_program(
        self,
        p: Principal,
        key: str,
        *,
        title: str,
        description: str,
        active: bool,
        course_keys: list[str],
        create: bool,
    ) -> ProgramView:
        by_key = {
            c.key: c for c in self._repo.courses(include_inactive=True, query=None, skill_key=None)
        }
        unknown = [k for k in course_keys if k not in by_key]
        if unknown:
            raise LearningInvalid(
                f"Unknown course: {unknown[0]}.", field="course_keys", code="unknown_course"
            )
        if len(set(course_keys)) != len(course_keys):
            raise LearningInvalid(
                "A course appears twice.", field="course_keys", code="duplicate_course"
            )
        program = self._repo.program(key)
        if create:
            if program is not None:
                raise Conflict("A program with this key exists.", code="program_exists")
            program = TaTrainingProgram(
                key=key, title=title, description=description, active=active
            )
            self._repo.add_program(program)
        else:
            if program is None:
                raise NotFound("Program not found.", code="program_not_found")
            program.title, program.description, program.active = title, description, active
        self._repo.set_program_courses(key, course_keys)
        self._record(p, "program.saved", f"program:{key}", created=create, courses=len(course_keys))
        return self._program_view(program, {key: course_keys}, by_key)

    # --- enrolments --------------------------------------------------------------------

    def _enrolment_views(self, rows: list[TaEnrolment]) -> list[EnrolmentView]:
        courses = {
            c.key: c for c in self._repo.courses(include_inactive=True, query=None, skill_key=None)
        }
        names = self._repo.skill_names()
        out = []
        for e in rows:
            c = courses.get(e.course_key)
            out.append(
                EnrolmentView(
                    e.id,
                    e.employee_id,
                    e.course_key,
                    c.title if c else e.course_key,
                    names.get(c.skill_key, "") if c else "",
                    c.hours if c else 0,
                    e.program_key,
                    e.status,
                    e.outcome,
                    e.enrolled_at,
                    e.completed_at,
                )
            )
        return out

    def list_enrolments(self, p: Principal, employee_id: int | None) -> list[EnrolmentView]:
        target = employee_id if employee_id is not None else p.employee_id
        if target is None:
            raise NotFound("You have no employee record.", code="no_employee_record")
        self._scope_read(p, target)
        return self._enrolment_views(self._repo.enrolments_for(target))

    def enrol(
        self,
        p: Principal,
        *,
        employee_id: int | None,
        course_key: str | None,
        program_key: str | None,
    ) -> EnrolResult:
        if (course_key is None) == (program_key is None):
            raise LearningInvalid(
                "Give either a course or a program.", field="course_key", code="course_or_program"
            )
        target = employee_id if employee_id is not None else p.employee_id
        if target is None:
            raise NotFound("You have no employee record.", code="no_employee_record")
        self._employee(target)
        reason = policy.enrol_denial(p, target, self._team(p))
        if reason is not None:
            raise self._deny(p, f"employee:{target}", reason)

        if course_key is not None:
            course = self._repo.course(course_key, lock=True)
            if course is None:
                raise NotFound("Course not found.", code="course_not_found")
            if not course.active:
                raise Conflict("This course is not open for enrolment.", code="course_inactive")
            plan = [course]
        else:
            assert program_key is not None
            program = self._repo.program(program_key)
            if program is None:
                raise NotFound("Program not found.", code="program_not_found")
            if not program.active:
                raise Conflict("This program is not open for enrolment.", code="program_inactive")
            plan = []
            for key in self._repo.program_courses().get(program_key, []):
                c = self._repo.course(key, lock=True)
                if c is not None and c.active:
                    plan.append(c)
            if not plan:
                raise Conflict("This program has no open courses.", code="empty_program")

        created: list[TaEnrolment] = []
        for course in plan:
            if self._repo.open_enrolment(target, course.key) is not None:
                if program_key is None:
                    raise Conflict("Already enrolled in this course.", code="already_enrolled")
                continue  # a program skips courses the person already follows
            if course.capacity is not None and self._repo.open_count(course.key) >= course.capacity:
                raise Conflict(f"{course.title} is full.", code="course_full")
            row = TaEnrolment(
                employee_id=target,
                course_key=course.key,
                program_key=program_key,
                status="enrolled",
                enrolled_by_user_id=p.user_id,
                enrolled_at=self._clock.now(),
            )
            try:
                self._repo.add_enrolment(row)
            except IntegrityError as exc:
                raise Conflict("Already enrolled in this course.", code="already_enrolled") from exc
            created.append(row)
            self._record(
                p,
                "enrolment.created",
                f"enrolment:{row.id}",
                course=course.key,
                program=program_key,
                employee=target,
            )
        if not created:
            raise Conflict(
                "Already enrolled in every course of this program.", code="already_enrolled"
            )
        self._notify_enrolled(p, target, plan, created)
        return EnrolResult(self._enrolment_views(created))

    def _notify_enrolled(
        self, p: Principal, target: int, plan: list[TaCourse], created: list[TaEnrolment]
    ) -> None:
        if p.employee_id == target:
            return
        user_id = self._account_of(target)
        if user_id is None:
            return
        titles = {c.key: c.title for c in plan}
        names = ", ".join(titles[e.course_key] for e in created)
        self._publisher.publish(
            "enrolment.created",
            recipients=[user_id],
            title="You were enrolled in learning",
            body=f"{p.display_name} enrolled you in: {names}.",
            link="/learning",
            data={"employee_id": target, "courses": [e.course_key for e in created]},
        )

    def complete(self, p: Principal, enrolment_id: int, outcome: str) -> EnrolmentView:
        row = self._repo.enrolment(enrolment_id, lock=True)
        if row is None:
            raise NotFound("Enrolment not found.", code="enrolment_not_found")
        reason = policy.complete_denial(p, row.employee_id, self._team(p))
        if reason is not None:
            raise self._deny(p, f"enrolment:{row.id}", reason)
        if row.status != "enrolled":
            raise Conflict("This enrolment is not open.", code="not_open")
        row.status = "completed"
        row.outcome = outcome
        row.completed_at = self._clock.now()
        row.completed_by_user_id = p.user_id
        changed = False
        if outcome == "pass":
            course = self._repo.course(row.course_key)
            if course is not None:
                changed = self._apply_level(
                    row.employee_id,
                    course.skill_key,
                    course.target_level,
                    "course",
                    p.user_id,
                    f"Passed {course.title}",
                ).changed
        self._record(
            p,
            "enrolment.completed",
            f"enrolment:{row.id}",
            course=row.course_key,
            outcome=outcome,
            level_changed=changed,
        )
        return self._enrolment_views([row])[0]

    def withdraw(self, p: Principal, enrolment_id: int) -> EnrolmentView:
        row = self._repo.enrolment(enrolment_id, lock=True)
        if row is None:
            raise NotFound("Enrolment not found.", code="enrolment_not_found")
        reason = policy.enrol_denial(p, row.employee_id, self._team(p))
        if reason is not None:
            raise self._deny(p, f"enrolment:{row.id}", reason)
        if row.status != "enrolled":
            raise Conflict("This enrolment is not open.", code="not_open")
        row.status = "withdrawn"
        self._record(p, "enrolment.withdrawn", f"enrolment:{row.id}", course=row.course_key)
        return self._enrolment_views([row])[0]

    # --- skill levels and assessments --------------------------------------------------

    def _apply_level(
        self,
        employee_id: int,
        skill_key: str,
        level: int,
        source: str,
        user_id: int | None,
        note: str | None,
    ) -> levels.LevelChange:
        """One transaction: history row, current level, outbox event (Module 3 reads it)."""
        row = self._repo.employee_skill(employee_id, skill_key)
        before = None if row is None else row.level
        change = levels.next_level(before, source, level)
        if source in ("self", "manager") or change.changed:
            self._repo.add_assessment(
                employee_id=employee_id,
                skill_key=skill_key,
                level=level,
                source=source,
                assessor_user_id=user_id,
                note=note,
                at=self._clock.now(),
            )
        if change.changed and change.new_level is not None:
            self._repo.set_current_level(
                employee_id, skill_key, change.new_level, source, self._clock.now()
            )
            self._publisher.publish(
                "skill.level_changed",
                recipients=[],
                title="Skill level changed",
                body=skill_key,
                data={
                    "employee_id": employee_id,
                    "skill_key": skill_key,
                    "from_level": before,
                    "to_level": change.new_level,
                    "source": source,
                },
            )
        return change

    def assess(
        self,
        p: Principal,
        *,
        employee_id: int | None,
        skill_key: str,
        level: int,
        source: str,
        note: str | None,
    ) -> AssessmentResult:
        target = employee_id if employee_id is not None else p.employee_id
        if target is None:
            raise NotFound("You have no employee record.", code="no_employee_record")
        reason = policy.assess_denial(p, target, self._team(p), source)
        if reason is not None:
            raise self._deny(p, f"employee:{target}", reason)
        self._employee(target)
        if self._repo.skill(skill_key) is None:
            raise NotFound("Skill not found.", code="skill_not_found")
        change = self._apply_level(target, skill_key, level, source, p.user_id, note)
        self._record(
            p,
            "competency.assessed",
            f"employee:{target}",
            skill=skill_key,
            source=source,
            level=level,
            level_changed=change.changed,
        )
        selfs = self._repo.latest_self_levels(target).get(skill_key)
        return AssessmentResult(
            skill_key,
            source,
            level,
            change.new_level,
            None if selfs is None else selfs.level,
            change.changed,
        )

    def employee_skills(self, p: Principal, employee_id: int) -> list[EmployeeSkillView]:
        self._scope_read(p, employee_id)
        current = {r.skill_key: r for r in self._repo.employee_skills(employee_id)}
        selfs = self._repo.latest_self_levels(employee_id)
        catalogue = {s.key: s for s in self._repo.skills()}
        keys = [k for k in catalogue if k in current or k in selfs]
        return [
            EmployeeSkillView(
                k,
                catalogue[k].name,
                catalogue[k].category,
                current[k].level if k in current else None,
                current[k].source if k in current else None,
                current[k].assessed_at if k in current else None,
                selfs[k].level if k in selfs else None,
                selfs[k].assessed_at if k in selfs else None,
            )
            for k in keys
        ]

    def assessment_history(self, p: Principal, employee_id: int) -> list[AssessmentView]:
        self._scope_read(p, employee_id)
        rows = self._repo.assessments(employee_id)
        names = self._repo.skill_names()
        accounts = self._accounts.by_ids([r.assessor_user_id for r in rows if r.assessor_user_id])
        return [
            AssessmentView(
                r.id,
                r.skill_key,
                names.get(r.skill_key, r.skill_key),
                r.level,
                r.source,
                accounts[r.assessor_user_id].display_name
                if r.assessor_user_id in accounts
                else None,
                r.note,
                r.assessed_at,
            )
            for r in rows
        ]

    # --- steps, gaps and suggestions -----------------------------------------------------

    def steps(self) -> list[StepView]:
        rows = self._repo.steps()
        reqs = self._repo.step_requirements([s.id for s, _ in rows])
        return [self._step_view(s, n, len(reqs.get(s.id, []))) for s, n in rows]

    def _resolve_step(
        self, employee_id: int, step_id: int | None
    ) -> tuple[StepView, list[Requirement]] | None:
        wanted = step_id if step_id is not None else self._repo.target_step_id(employee_id)
        if wanted is None:
            return None
        found = self._repo.step(wanted)
        if found is None:
            raise NotFound("Career step not found.", code="step_not_found")
        step, path_name = found
        reqs = self._repo.step_requirements([step.id])[step.id]
        return self._step_view(step, path_name, len(reqs)), reqs

    def _gap_items(self, employee_id: int, reqs: list[Requirement]) -> list[GapItem]:
        current = self._repo.levels_for([employee_id]).get(employee_id, {})
        return levels.skill_gaps(reqs, current)

    def gaps(self, p: Principal, employee_id: int, step_id: int | None) -> GapsView:
        self._scope_read(p, employee_id)
        resolved = self._resolve_step(employee_id, step_id)
        if resolved is None:
            return GapsView(True, None, [], 0, 0)
        step, reqs = resolved
        items = self._gap_items(employee_id, reqs)
        return GapsView(
            False,
            step,
            [
                GapView(i.skill_key, i.skill_name, i.required, i.current, i.gap, i.weight)
                for i in items
            ],
            sum(1 for i in items if i.gap == 0),
            len(items),
        )

    def recommendations(
        self, p: Principal, employee_id: int, step_id: int | None
    ) -> RecommendationsView:
        self._scope_read(p, employee_id)
        resolved = self._resolve_step(employee_id, step_id)
        if resolved is None:
            return RecommendationsView(True, None, [], ADVICE)
        step, reqs = resolved
        types = {t.key: t.name for t in self._repo.cert_types()}
        items = recommend(
            gaps=self._gap_items(employee_id, reqs),
            courses=[
                CourseOption(c.key, c.title, c.skill_key, c.target_level, c.hours)
                for c in self._repo.active_courses()
            ],
            enrolments=[
                EnrolmentFact(e.course_key, e.status, e.outcome)
                for e in self._repo.enrolments_for(employee_id)
            ],
            certifications=[
                CertificationFact(
                    c.id, types.get(c.type_key, c.type_key), c.expires_on, c.revoked_at is not None
                )
                for c in self._repo.certs_for(employee_id)
            ],
            step_title=step.title,
            today=self._today(),
        )
        return RecommendationsView(
            False,
            step,
            [
                SuggestionView(
                    s.kind,
                    s.skill_key,
                    s.course_key,
                    s.certification_id,
                    s.title,
                    s.hours,
                    s.reason,
                )
                for s in items
            ],
            ADVICE,
        )

    # --- certifications ----------------------------------------------------------------

    def cert_types(self) -> list[CertTypeView]:
        names = self._repo.skill_names()
        return [
            CertTypeView(
                t.key,
                t.name,
                t.skill_key,
                names.get(t.skill_key) if t.skill_key else None,
                t.grants_level,
                t.validity_months,
            )
            for t in self._repo.cert_types()
        ]

    def save_cert_type(
        self,
        p: Principal,
        key: str,
        *,
        name: str,
        skill_key: str | None,
        grants_level: int | None,
        validity_months: int | None,
    ) -> CertTypeView:
        if self._repo.cert_type(key) is not None:
            raise Conflict("A certification type with this key exists.", code="type_exists")
        if skill_key is not None and self._repo.skill(skill_key) is None:
            raise LearningInvalid("Unknown skill.", field="skill_key", code="unknown_skill")
        if grants_level is not None and skill_key is None:
            raise LearningInvalid(
                "A granted level needs a skill.", field="skill_key", code="level_needs_skill"
            )
        self._repo.add_cert_type(
            TaCertificationType(
                key=key,
                name=name,
                skill_key=skill_key,
                grants_level=grants_level,
                validity_months=validity_months,
            )
        )
        self._record(p, "certification.type_saved", f"certification_type:{key}")
        return next(t for t in self.cert_types() if t.key == key)

    def _cert_views(self, rows: list[TaEmployeeCertification]) -> list[CertificationView]:
        types = {t.key: t for t in self._repo.cert_types()}
        names = self._repo.skill_names()
        today = self._today()
        people: dict[int, str] = {}
        out = []
        for c in rows:
            if c.employee_id not in people:
                emp = self._dir.get(c.employee_id)
                people[c.employee_id] = f"{emp.first_name} {emp.last_name}" if emp else "Unknown"
            t = types.get(c.type_key)
            status = levels.certification_status(c.expires_on, c.revoked_at is not None, today)
            out.append(
                CertificationView(
                    c.id,
                    c.employee_id,
                    people[c.employee_id],
                    c.type_key,
                    t.name if t else c.type_key,
                    names.get(t.skill_key) if t and t.skill_key else None,
                    c.issued_on,
                    c.expires_on,
                    status.code,
                    status.text,
                    status.days_left,
                    c.evidence_ref,
                )
            )
        return out

    def list_certifications(
        self,
        p: Principal,
        *,
        employee_id: int | None,
        scope: str,
        status: str | None,
    ) -> list[CertificationView]:
        if employee_id is not None:
            self._scope_read(p, employee_id)
            ids: list[int] | None = [employee_id]
        elif scope == "all":
            if not policy.is_hr(p):
                raise self._deny(p, "certifications:all", policy.OUT_OF_SCOPE)
            ids = None
        elif scope == "team":
            if not p.has(Permission.LEARNING_TEAM):
                raise self._deny(p, "certifications:team", policy.OUT_OF_SCOPE)
            ids = sorted(self._team(p))
        else:
            if p.employee_id is None:
                raise NotFound("You have no employee record.", code="no_employee_record")
            ids = [p.employee_id]
        if ids is not None and not ids:
            return []
        rows = self._repo.certs(
            employee_ids=ids, status=status, today=self._today(), limit=CERT_LIMIT
        )
        return self._cert_views(rows)

    def record_certification(
        self,
        p: Principal,
        *,
        employee_id: int,
        type_key: str,
        issued_on: date,
        expires_on: date | None,
        evidence_ref: str | None,
    ) -> CertificationView:
        self._employee(employee_id)
        ctype = self._repo.cert_type(type_key)
        if ctype is None:
            raise NotFound("Certification type not found.", code="type_not_found")
        today = self._today()
        if issued_on > today:
            raise LearningInvalid(
                "The issue date cannot be in the future.",
                field="issued_on",
                code="issued_in_future",
            )
        if expires_on is not None and expires_on < issued_on:
            raise LearningInvalid(
                "The expiry date is before the issue date.",
                field="expires_on",
                code="expiry_before_issue",
            )
        if expires_on is None and ctype.validity_months is not None:
            expires_on = add_months(issued_on, ctype.validity_months)
        if self._repo.cert_exists(employee_id, type_key, issued_on):
            raise Conflict("This certification is already recorded.", code="certification_exists")
        row = TaEmployeeCertification(
            employee_id=employee_id,
            type_key=type_key,
            issued_on=issued_on,
            expires_on=expires_on,
            evidence_ref=evidence_ref,
            verified_by_user_id=p.user_id,
        )
        try:
            self._repo.add_cert(row)
        except IntegrityError as exc:
            raise Conflict(
                "This certification is already recorded.", code="certification_exists"
            ) from exc
        granted = False
        status = levels.certification_status(expires_on, False, today)
        if ctype.skill_key and ctype.grants_level and levels.grants_level_now(status):
            granted = self._apply_level(
                employee_id,
                ctype.skill_key,
                ctype.grants_level,
                "certification",
                p.user_id,
                f"Certification: {ctype.name}",
            ).changed
        user_id = self._account_of(employee_id)
        self._publisher.publish(
            "certification.earned",
            recipients=[user_id] if user_id else [],
            title="Certification recorded",
            body=f"{ctype.name} was added to your record.",
            link="/learning/certifications",
            data={"employee_id": employee_id, "type_key": type_key, "certification_id": row.id},
        )
        self._record(
            p,
            "certification.recorded",
            f"certification:{row.id}",
            type=type_key,
            employee=employee_id,
            level_changed=granted,
        )
        return self._cert_views([row])[0]

    def revoke_certification(self, p: Principal, cert_id: int) -> CertificationView:
        row = self._repo.cert(cert_id, lock=True)
        if row is None:
            raise NotFound("Certification not found.", code="certification_not_found")
        if row.revoked_at is not None:
            raise Conflict("This certification is already revoked.", code="already_revoked")
        row.revoked_at = self._clock.now()
        self._record(p, "certification.revoked", f"certification:{row.id}", type=row.type_key)
        return self._cert_views([row])[0]

    # --- team view ---------------------------------------------------------------------

    def team(self, p: Principal) -> TeamView:
        """Reports with their learning facts, and the skills the team lacks for its targets."""
        ids = sorted(self._team(p))[:TEAM_LIMIT]
        if not ids:
            return TeamView([], [])
        today = self._today()
        levels_by = self._repo.levels_for(ids)
        enrol = self._repo.team_enrolment_counts(ids)
        expiring = self._repo.certs_expiring(ids, today)
        targets = self._repo.target_step_ids(ids)
        found = {s: self._repo.step(s) for s in set(targets.values())}
        reqs = self._repo.step_requirements(set(targets.values()))
        members: list[TeamMemberView] = []
        totals: dict[str, list[Any]] = {}
        for emp_id in ids:
            emp = self._dir.get(emp_id)
            if emp is None:
                continue
            step_id = targets.get(emp_id)
            step = found.get(step_id) if step_id is not None else None
            gap_items = (
                [
                    g
                    for g in levels.skill_gaps(reqs[step_id], levels_by.get(emp_id, {}))
                    if g.gap > 0
                ]
                if step_id is not None and step is not None
                else []
            )
            for g in gap_items:
                bucket = totals.setdefault(g.skill_key, [g.skill_name, 0, 0])
                bucket[1] += 1
                bucket[2] += g.gap
            open_n, passed = enrol.get(emp_id, (0, 0))
            members.append(
                TeamMemberView(
                    emp_id,
                    f"{emp.first_name} {emp.last_name}",
                    emp.job_title,
                    len(levels_by.get(emp_id, {})),
                    open_n,
                    passed,
                    expiring.get(emp_id, 0),
                    step[0].title if step else None,
                    len(gap_items),
                    [
                        g.skill_name
                        for g in sorted(gap_items, key=lambda g: (-g.gap * g.weight, g.skill_key))[
                            :3
                        ]
                    ],
                )
            )
        members.sort(key=lambda m: m.name)
        gaps = [
            TeamGapView(k, v[0], v[1], v[2])
            for k, v in sorted(totals.items(), key=lambda kv: (-kv[1][2], kv[0]))
        ]
        return TeamView(members, gaps)


# --- Certification expiry scan -------------------------------------------------------


@dataclass(frozen=True)
class ScanResult:
    checked: int
    reminders: int


def certification_expiry_scan(
    repo: LearningRepository,
    accounts: AccountDirectory,
    publisher: EventPublisher,
    types: dict[str, str],
    now: datetime,
) -> ScanResult:
    """Send one reminder per certification and threshold (60, 30 and 0 days).

    The reminder row is inserted first, inside a savepoint. Its primary key refuses a
    second row for the same pair, so two workers never both send it. A certification that
    crossed several thresholds since the last scan gets one message for the tightest one.
    """
    today = now.date()
    certs = repo.scan_candidates(today)
    sent = repo.reminders_sent([c.id for c in certs])
    owners = accounts.for_employees([c.employee_id for c in certs])
    reminders = 0
    for cert in certs:
        assert cert.expires_on is not None
        days_left = (cert.expires_on - today).days
        claimed: list[int] = []
        for threshold in levels.due_reminders(days_left, sent.get(cert.id, set())):
            if repo.claim_reminder(cert.id, threshold, now):
                claimed.append(threshold)  # False: another worker already sent it
        if not claimed:
            continue
        reminders += len(claimed)
        owner = owners.get(cert.employee_id)
        if owner is None:
            continue
        name = types.get(cert.type_key, cert.type_key)
        when = (
            f"expired {abs(days_left)} days ago"
            if days_left < 0
            else "expires today"
            if days_left == 0
            else f"expires in {days_left} days"
        )
        publisher.publish(
            "certification.expiring",
            recipients=[owner.user_id],
            title="Certification expiry",
            body=f"Your {name} certification {when}.",
            link="/learning/certifications",
            data={"certification_id": cert.id, "threshold_days": min(claimed)},
        )
    return ScanResult(len(certs), reminders)
