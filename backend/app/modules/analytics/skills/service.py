"""Module 3 skills and talent intelligence: application service (no FastAPI imports).

MODULE3_PLAN.md section 3.4, FR-ANALYTICS-304. Reads Core HR, the skills port and the Module 4
``RoleMatcher`` through ports only (ADR-012). Privacy rules:

- A group of fewer than ``k`` people is hidden. In the company view the departments and the
  company total are hidden together (complementary suppression), so ``total - visible``
  never describes fewer than ``k`` people. A single department asked for on its own gets the
  same answer as in the company view.
- Role coverage counts are cells of one total. Counts under ``k`` are hidden the same way.
- A manager sees only the people of their own reporting tree, and may not filter by department.
- Skill targets are HR input, not people data. They are always shown.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.exceptions import AppError, NotFound
from app.modules.analytics.domain import suppress_cells, visible
from app.modules.analytics.policy import Scope, ScopeDenied, dashboard_scope
from app.modules.analytics.skills.gaps import (
    SKILLS_MATCHES_VIEWED,
    SKILLS_TARGETS_UPDATED,
    SkillGap,
    SkillTarget,
    shortage_key,
    skill_gap,
)
from app.modules.analytics.skills.matching import (
    DEVELOPMENT,
    DEVELOPMENT_FROM,
    READY,
    READY_FROM,
    REST,
    CourseHint,
    RoleMatch,
    band,
    count_bands,
    describe,
    explain_match,
    rank_matches,
    suggest_courses,
)
from app.modules.analytics.skills.repository import SkillTargetRepository
from app.modules.analytics.skills.supply import SUPPLY_LEVEL, skill_supply, supply_by_skill
from app.modules.analytics.support import deny, record
from app.modules.core_hr.ports import CoreHRDirectory, EmployeeDTO
from app.modules.experience.ports import RoleMatcher
from app.modules.talent.ports import SkillsDirectory
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Permission, Principal

if TYPE_CHECKING:
    from app.container import Ports

PAGE = 5000
MAX_TARGETS = 60


class InvalidSkillsInput(AppError):
    status_code = 422
    code = "invalid_input"


@dataclass(frozen=True)
class Sources:
    """The ports this slice reads. Built per request from ``container.Ports``."""

    directory: CoreHRDirectory
    skills: SkillsDirectory
    matcher: RoleMatcher

    @classmethod
    def from_ports(cls, ports: Ports, db: Session) -> Sources:
        return cls(ports.core_hr(db), ports.skills(db), ports.role_matcher(db))


# --- Views ----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Group:
    """People counted together: one department, or the company."""

    department_id: int | None
    label: str
    members: tuple[int, ...]
    suppressed: bool


@dataclass(frozen=True)
class SupplyCell:
    skill_key: str
    holders: int | None
    share: float | None
    mean_level: float | None


@dataclass(frozen=True)
class SupplyGroup:
    department_id: int | None
    label: str
    headcount: int | None
    suppressed: bool
    cells: list[SupplyCell]


@dataclass(frozen=True)
class SupplyView:
    scope: Scope
    min_group_size: int
    level: int
    skills: list[tuple[str, str]]  # (key, name)
    groups: list[SupplyGroup]


@dataclass(frozen=True)
class GapRow:
    department_id: int
    department_name: str
    skill_key: str
    skill_name: str
    target_level: int
    target_share: float
    gap: SkillGap | None  # None when the group is hidden
    suppressed: bool


@dataclass(frozen=True)
class GapsView:
    scope: Scope
    min_group_size: int
    rows: list[GapRow]


@dataclass(frozen=True)
class TargetsView:
    department_id: int
    department_name: str
    count: int
    targets: list[tuple[SkillTarget, str]]  # (target, skill name)


@dataclass(frozen=True)
class CountCell:
    count: int | None
    suppressed: bool


@dataclass(frozen=True)
class CoverageRow:
    role_key: str
    title: str
    total: int | None
    ready: CountCell
    development: CountCell
    rest: CountCell


@dataclass(frozen=True)
class CoverageView:
    min_group_size: int
    headcount: int | None
    ready_from: float
    development_from: float
    roles: list[CoverageRow]


@dataclass(frozen=True)
class RoleMatchView:
    score: float  # the Module 4 number
    band: str
    match: RoleMatch
    explanation: str
    courses: list[CourseHint]


@dataclass(frozen=True)
class MatchesView:
    employee: EmployeeDTO
    skill_names: dict[str, str]
    matches: list[RoleMatchView]


# --- Service --------------------------------------------------------------------------------


class SkillsService:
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
        self._repo = SkillTargetRepository(db)
        self._audit = audit
        self._clock = clock
        self._meta = meta
        self._k = min_group_size

    # --- shared steps ---

    def _scope(self, p: Principal, department_id: int | None, target: str) -> Scope:
        try:
            return dashboard_scope(p.permissions, p.employee_id, department_id)
        except ScopeDenied as exc:
            raise deny(self._audit, self._meta, p, target, exc.reason) from exc

    def _department_names(self) -> dict[int, str]:
        return {d.id: d.name for d in self._src.directory.departments()}

    def _everyone(self) -> list[EmployeeDTO]:
        """Every active employee, read in pages from Core HR."""
        out: list[EmployeeDTO] = []
        while True:
            page, total = self._src.directory.search(
                query=None, department_id=None, limit=PAGE, offset=len(out)
            )
            out.extend(page)
            if not page or len(out) >= total:
                return out

    def _groups(self, scope: Scope, names: dict[int, str]) -> tuple[list[Group], Group | None]:
        """Department groups of the scope, and the company group when it may be shown.

        Hiding is decided on the whole company (or on the whole team), then the requested
        department is picked out, so one request cannot be subtracted from another.
        """
        if scope.kind == "department" and scope.department_id not in names:
            raise NotFound("Department not found.")
        people = self._everyone()
        if scope.kind == "team":
            team = self._src.directory.reports_of(scope.root_employee_id or 0)
            people = [e for e in people if e.id in team]
        by_dept: dict[int, list[int]] = defaultdict(list)
        for e in people:
            by_dept[e.department_id].append(e.id)
        sizes = {d: len(ids) for d, ids in by_dept.items()}
        with_total = scope.kind != "team" and visible(len(people), self._k)
        hidden, total_ok = suppress_cells(sizes, self._k, total_shown=with_total)
        groups = [
            Group(d, names.get(d, f"Department {d}"), tuple(ids), d in hidden)
            for d, ids in sorted(by_dept.items(), key=lambda kv: (names.get(kv[0], ""), kv[0]))
        ]
        total = None
        if scope.kind != "team" and people:
            total = Group(None, "Company", tuple(e.id for e in people), not total_ok)
        if scope.kind == "department":
            groups = [g for g in groups if g.department_id == scope.department_id]
            total = None
        return groups, total

    # --- supply ---

    def supply(self, p: Principal, department_id: int | None) -> SupplyView:
        scope = self._scope(p, department_id, "analytics:skills:supply")
        groups, total = self._groups(scope, self._department_names())
        catalogue = self._src.skills.skills()
        shown = [g for g in ([total] if total else []) + groups if not g.suppressed]
        profiles = self._src.skills.profiles({m for g in shown for m in g.members})
        out = []
        for g in ([total] if total else []) + groups:
            if g.suppressed:
                cells = [SupplyCell(s.key, None, None, None) for s in catalogue]
                out.append(SupplyGroup(g.department_id, g.label, None, True, cells))
                continue
            cells = []
            by_skill = supply_by_skill([s.key for s in catalogue], g.members, profiles)
            for s in catalogue:
                sup = by_skill[s.key]
                mean = sup.mean_level if visible(sup.assessed, self._k) else None
                cells.append(SupplyCell(s.key, sup.holders(), sup.share(), mean))
            out.append(SupplyGroup(g.department_id, g.label, len(g.members), False, cells))
        return SupplyView(scope, self._k, SUPPLY_LEVEL, [(s.key, s.name) for s in catalogue], out)

    # --- gaps ---

    def gaps(self, p: Principal, department_id: int | None) -> GapsView:
        scope = self._scope(p, department_id, "analytics:skills:gaps")
        names = self._department_names()
        groups, _total = self._groups(scope, names)
        by_dept = {g.department_id: g for g in groups}
        skill_names = {s.key: s.name for s in self._src.skills.skills()}
        wanted = scope.department_id if scope.kind == "department" else None
        targets = self._repo.list(wanted)
        profiles = self._src.skills.profiles(
            {m for g in groups if not g.suppressed for m in g.members}
        )
        rows: list[GapRow] = []
        for dept, target in targets:
            group = by_dept.get(dept)
            if scope.kind == "team" and group is None:
                continue  # the team has nobody in this department
            gap = None
            if group is not None and not group.suppressed:
                gap = skill_gap(target, skill_supply(target.skill_key, group.members, profiles))
            rows.append(
                GapRow(
                    dept,
                    names.get(dept, f"Department {dept}"),
                    target.skill_key,
                    skill_names.get(target.skill_key, target.skill_key),
                    target.target_level,
                    float(target.target_share),
                    gap,
                    gap is None,
                )
            )
        shown_rows = sorted(
            (r for r in rows if r.gap is not None),
            key=lambda r: (shortage_key(r.gap), r.department_id),  # type: ignore[arg-type]
        )
        hidden_rows = sorted(
            (r for r in rows if r.gap is None), key=lambda r: (r.department_id, r.skill_key)
        )
        rows = shown_rows + hidden_rows
        return GapsView(scope, self._k, rows)

    # --- targets ---

    def set_targets(
        self, p: Principal, department_id: int, targets: Sequence[SkillTarget]
    ) -> TargetsView:
        names = self._department_names()
        if department_id not in names:
            raise InvalidSkillsInput("Unknown department.")
        skill_names = {s.key: s.name for s in self._src.skills.skills()}
        if len(targets) > MAX_TARGETS:
            raise InvalidSkillsInput(f"At most {MAX_TARGETS} targets per department.")
        seen: set[str] = set()
        for t in targets:
            if t.skill_key not in skill_names:
                raise InvalidSkillsInput(f"Unknown skill: {t.skill_key}.")
            if t.skill_key in seen:
                raise InvalidSkillsInput(f"Skill listed twice: {t.skill_key}.")
            seen.add(t.skill_key)
            if not 1 <= t.target_level <= 5:
                raise InvalidSkillsInput("Target levels go from 1 to 5.")
            if not Decimal(0) <= t.target_share <= Decimal(100):
                raise InvalidSkillsInput("Target shares go from 0 to 100.")
        count = self._repo.replace(department_id, targets, user_id=p.user_id, now=self._clock.now())
        record(
            self._audit,
            self._meta,
            p,
            SKILLS_TARGETS_UPDATED,
            f"analytics:skills:targets:{department_id}",
            {"department_id": department_id, "count": count},
        )
        saved = sorted(targets, key=lambda t: t.skill_key)
        return TargetsView(
            department_id,
            names[department_id],
            count,
            [(t, skill_names[t.skill_key]) for t in saved],
        )

    # --- role coverage ---

    def role_coverage(self) -> CoverageView:
        people = self._everyone()
        ids = [e.id for e in people]
        shown = visible(len(ids), self._k)
        rows: list[CoverageRow] = []
        for role in self._src.matcher.roles():
            if not shown:
                hidden_cell = CountCell(None, True)
                rows.append(
                    CoverageRow(role.key, role.title, None, hidden_cell, hidden_cell, hidden_cell)
                )
                continue
            scores = self._src.matcher.scores(role.key, ids)
            counts = count_bands(scores.get(i, 0.0) for i in ids)
            hidden, total_ok = suppress_cells(counts, self._k, total_shown=True)
            cells = {
                name: CountCell(None, True) if name in hidden else CountCell(n, False)
                for name, n in counts.items()
            }
            rows.append(
                CoverageRow(
                    role.key,
                    role.title,
                    len(ids) if total_ok else None,
                    cells[READY],
                    cells[DEVELOPMENT],
                    cells[REST],
                )
            )
        return CoverageView(
            self._k,
            len(ids) if shown else None,
            READY_FROM,
            DEVELOPMENT_FROM,
            rows,
        )

    # --- employee matches ---

    def _may_see(self, p: Principal, employee_id: int) -> bool:
        """Module 4 rule: HR sees everyone, a manager only their reporting tree."""
        if p.has(Permission.EMPLOYEE_READ_ALL):
            return True
        if p.employee_id is None or not p.has(Permission.EMPLOYEE_READ_TEAM):
            return False
        return employee_id in self._src.directory.reports_of(p.employee_id)

    def matches(self, p: Principal, employee_id: int) -> MatchesView:
        target = f"employee:{employee_id}:matches"
        if not self._may_see(p, employee_id):
            raise deny(self._audit, self._meta, p, target, "out_of_scope")
        employee = self._src.directory.get(employee_id)
        if employee is None:
            raise NotFound("Employee not found.")
        levels = self._src.skills.profile(employee_id)
        courses = self._src.skills.courses()
        skill_names = {s.key: s.name for s in self._src.skills.skills()}
        scored = []
        for role in self._src.matcher.roles():
            score = self._src.matcher.scores(role.key, [employee_id]).get(employee_id, 0.0)
            scored.append((score, explain_match(role, levels)))
        views = [
            RoleMatchView(
                score,
                band(score),
                match,
                describe(match, score, skill_names),
                suggest_courses(match, courses),
            )
            for score, match in rank_matches(scored)
        ]
        record(
            self._audit,
            self._meta,
            p,
            SKILLS_MATCHES_VIEWED,
            target,
            {"employee_id": employee_id},
        )
        return MatchesView(employee, skill_names, views)
