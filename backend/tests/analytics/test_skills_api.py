"""Skills and talent intelligence API (FR-ANALYTICS-304, MODULE3_PLAN.md section 3.4).

The container's Module 3 ports are swapped for the in-memory fakes in
``tests/analytics/fakes.py``, so the tests run on a known workforce. The ``RoleMatcher`` is
the real Module 4 adapter over the real role table. Logins and audit rows use the normal
seeded database.
"""

from __future__ import annotations

import math
import random
from collections import Counter
from collections.abc import Iterator
from typing import Any

import pytest
from sqlalchemy import select, update

from app.container import Ports
from app.modules.analytics.models import PaSkillTarget
from app.modules.analytics.skills.seed import seed_skills
from app.modules.experience.decision import scoring
from app.modules.experience.ports import RoleDTO
from app.platform.audit.models import AuditEventRow
from app.platform.identity.models import UserAccount
from tests.analytics.fakes import (
    ROLES,
    SKILLS,
    TINY_DEPARTMENT,
    TODAY,
    FakePorts,
    FakeSkillsDirectory,
    SyntheticWorkforce,
)
from tests.analytics.test_skills_support import fake_ports, install_roles, workforce
from tests.conftest import EMAILS, Ctx

API = "/api/v1/analytics/skills"
K = 5


@pytest.fixture
def fp(ctx: Ctx) -> Iterator[FakePorts]:
    install_roles(ctx)
    with fake_ports(ctx) as fakes:
        yield fakes


def _as_manager_of(ctx: Ctx, fake_employee_id: int) -> Any:
    """Point the demo manager account at a manager in the synthetic company."""
    with ctx.db() as db, db.begin():
        db.execute(
            update(UserAccount)
            .where(UserAccount.email == EMAILS["manager"])
            .values(employee_id=fake_employee_id)
        )
    return ctx.as_role("manager")


def _events(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow).where(AuditEventRow.event_type == event_type)
            ).scalars()
        )


def _members(wf: SyntheticWorkforce, department_id: int | None = None) -> list[int]:
    return [
        p.id
        for p in wf.employed_on(TODAY)
        if department_id is None or p.department_id == department_id
    ]


def _hand_supply(wf: SyntheticWorkforce, members: list[int], skill: str, level: int = 3) -> int:
    return sum(1 for m in members if wf.skill_levels[m].get(skill, 0) >= level)


def _group(body: dict[str, Any], department_id: int | None) -> dict[str, Any]:
    (g,) = [g for g in body["groups"] if g["department_id"] == department_id]
    return g


def _cell(group: dict[str, Any], skill: str) -> dict[str, Any]:
    (c,) = [c for c in group["cells"] if c["skill_key"] == skill]
    return c


def _put_targets(ctx: Ctx, role: str, department_id: int, targets: list[dict[str, Any]]) -> Any:
    c = ctx.as_role(role)
    return ctx.put(c, f"{API}/targets", {"department_id": department_id, "targets": targets})


def _target(skill: str, level: int, share: float) -> dict[str, Any]:
    return {"skill_key": skill, "target_level": level, "target_share": share}


# --- Supply -----------------------------------------------------------------------------------


def test_supply_share_equals_hand_count_from_skill_rows(ctx: Ctx, fp: FakePorts) -> None:
    wf = fp.wf
    r = ctx.as_role("hr_specialist").get(f"{API}/supply", params={"department_id": 1})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["scope"] == {"kind": "department", "department_id": 1}
    assert body["level"] == 3 and body["min_group_size"] == K
    assert [s["key"] for s in body["skills"]] == [k for k, _n, _c in SKILLS]
    (group,) = body["groups"]  # one department: no company total next to it
    members = _members(wf, 1)
    assert group["headcount"] == len(members) == 69 and group["suppressed"] is False
    for key, _name, _cat in SKILLS:
        cell = _cell(group, key)
        holders = _hand_supply(wf, members, key)
        assert cell["holders"] == holders
        assert cell["share"] == round(100 * holders / len(members), 1)
    python = [wf.skill_levels[m]["python"] for m in members if "python" in wf.skill_levels[m]]
    assert _cell(group, "python")["mean_level"] == round(sum(python) / len(python), 2)


def test_company_supply_has_total_and_all_departments(ctx: Ctx, fp: FakePorts) -> None:
    wf = fp.wf
    body = ctx.as_role("hr_admin").get(f"{API}/supply").json()
    assert body["scope"] == {"kind": "company", "department_id": None}
    total = _group(body, None)
    assert total["label"] == "Company" and total["headcount"] == len(_members(wf)) == 243
    assert _cell(total, "sql")["holders"] == _hand_supply(wf, _members(wf), "sql")
    assert {g["department_id"] for g in body["groups"]} == {None, *range(1, 9)}


def test_supply_hides_small_departments_and_the_next_smallest(ctx: Ctx, fp: FakePorts) -> None:
    body = ctx.as_role("hr_specialist").get(f"{API}/supply").json()
    tiny, next_smallest = _group(body, TINY_DEPARTMENT), _group(body, 5)
    for g in (tiny, next_smallest):  # Legal has 4 people, People & Culture the next smallest, 13
        assert g["suppressed"] is True and g["headcount"] is None
        assert all(
            c["holders"] is None and c["share"] is None and c["mean_level"] is None
            for c in g["cells"]
        )
    total = _group(body, None)
    assert total["suppressed"] is False
    visible = sum(
        g["headcount"] for g in body["groups"] if g["department_id"] and not g["suppressed"]
    )
    assert total["headcount"] - visible >= K  # subtraction describes at least five people
    for skill, _n, _c in SKILLS:  # same for a skill: total - visible departments
        hidden_holders = _cell(total, skill)["holders"] - sum(
            _cell(g, skill)["holders"]
            for g in body["groups"]
            if g["department_id"] and not g["suppressed"]
        )
        assert hidden_holders >= 0


def test_one_department_asked_alone_gets_the_company_view_answer(ctx: Ctx, fp: FakePorts) -> None:
    """HR asks for the company, then for each department alone, and subtracts."""
    hr = ctx.as_role("hr_specialist")
    company = hr.get(f"{API}/supply").json()
    for dept in range(1, 9):
        alone = hr.get(f"{API}/supply", params={"department_id": dept}).json()
        (g,) = alone["groups"]
        assert g == _group(company, dept), dept
    assert _group(company, 5)["suppressed"] is True  # hidden only by complementary suppression


def test_supply_hides_mean_level_when_fewer_than_five_people_have_the_skill(
    ctx: Ctx, fp: FakePorts
) -> None:
    wf = fp.wf
    members = _members(wf, 4)  # Finance, 20 people, only its head and lead have leadership
    assessed = [m for m in members if "leadership" in wf.skill_levels[m]]
    assert 0 < len(assessed) < K
    body = ctx.as_role("hr_specialist").get(f"{API}/supply", params={"department_id": 4}).json()
    cell = _cell(body["groups"][0], "leadership")
    assert cell["mean_level"] is None
    assert cell["holders"] == _hand_supply(wf, members, "leadership")


def test_manager_supply_covers_only_the_own_reporting_tree(ctx: Ctx, fp: FakePorts) -> None:
    wf = fp.wf
    lead = wf.leads[1][0]
    team = [m for m in wf.tree_of(lead) if wf.people[m].employed_on(TODAY)]
    assert len(team) >= K
    body = _as_manager_of(ctx, lead).get(f"{API}/supply").json()
    assert body["scope"] == {"kind": "team", "department_id": None}
    (group,) = body["groups"]  # no company total in a team view
    assert group["department_id"] == 1 and group["headcount"] == len(team)
    assert _cell(group, "python")["holders"] == _hand_supply(wf, team, "python")
    assert len(team) < len(_members(wf, 1))


def test_manager_with_three_reports_sees_only_suppressed_cells(ctx: Ctx, fp: FakePorts) -> None:
    head = fp.wf.heads[TINY_DEPARTMENT]
    assert len(fp.wf.tree_of(head)) == 3
    body = _as_manager_of(ctx, head).get(f"{API}/supply").json()
    assert body["groups"]
    for g in body["groups"]:
        assert g["suppressed"] is True and g["headcount"] is None
        assert all(c["holders"] is None and c["share"] is None for c in g["cells"])
    gaps = _as_manager_of(ctx, head).get(f"{API}/gaps").json()
    assert all(row["suppressed"] for row in gaps["gaps"])


@pytest.mark.parametrize("path", ["supply", "gaps"])
def test_manager_asking_for_a_department_gets_403_and_audit(
    ctx: Ctx, fp: FakePorts, path: str
) -> None:
    manager = _as_manager_of(ctx, fp.wf.leads[1][0])
    r = manager.get(f"{API}/{path}", params={"department_id": 2})
    assert r.status_code == 403
    (event,) = _events(ctx, "access.denied")  # committed before the 403, so it survived
    assert event.target == f"analytics:skills:{path}"
    assert event.details == {"reason": "department_outside_team_scope"}
    assert event.actor_user_id == ctx.user_id("manager")


@pytest.mark.parametrize("role", ["employee", "system_admin", "auditor"])
def test_roles_without_analytics_read_cannot_read_supply_or_gaps(
    ctx: Ctx, fp: FakePorts, role: str
) -> None:
    c = ctx.as_role(role)
    assert c.get(f"{API}/supply").status_code == 403
    assert c.get(f"{API}/gaps").status_code == 403
    assert c.get(f"{API}/role-coverage").status_code == 403
    denied = [e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id(role)]
    assert len(denied) == 3
    assert denied[0].target == "permission:analytics:read:team|analytics:read:all"
    assert fp.total_calls()["profiles"] == 0  # nothing was read


def test_unknown_department_is_404(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert hr.get(f"{API}/supply", params={"department_id": 99}).status_code == 404
    assert hr.get(f"{API}/gaps", params={"department_id": 99}).status_code == 404


def test_supply_reads_each_port_in_bulk(ctx: Ctx, fp: FakePorts) -> None:
    assert ctx.as_role("hr_specialist").get(f"{API}/supply").status_code == 200
    calls = fp.total_calls()
    assert calls["profiles"] == 1 and calls["profile"] == 0 and calls["get"] == 0
    assert calls["search"] == 1 and calls["skills"] == 1


# --- Gaps and targets ---------------------------------------------------------------------------


def test_gap_is_target_share_minus_actual_share_for_a_seeded_department(
    ctx: Ctx, fp: FakePorts
) -> None:
    wf = fp.wf
    members = _members(wf, 1)
    r = _put_targets(
        ctx,
        "hr_admin",
        1,
        [_target("python", 3, 60), _target("cloud", 4, 25), _target("sql", 2, 90)],
    )
    assert r.status_code == 200, r.text
    body = ctx.as_role("hr_specialist").get(f"{API}/gaps", params={"department_id": 1}).json()
    rows = {g["skill_key"]: g for g in body["gaps"]}
    assert set(rows) == {"python", "cloud", "sql"}
    for key, level, share in (("python", 3, 60), ("cloud", 4, 25), ("sql", 2, 90)):
        holders = _hand_supply(wf, members, key, level)
        actual = round(100 * holders / len(members), 1)
        row = rows[key]
        assert row["suppressed"] is False
        assert (row["target_level"], row["target_share"]) == (level, share)
        assert row["headcount"] == len(members) and row["holders"] == holders
        assert row["actual_share"] == actual
        assert row["gap_pp"] == round(share - 100 * holders / len(members), 1)
        assert row["people_short"] == max(0, math.ceil(share * len(members) / 100 - 1e-9) - holders)
        assert row["skill_name"] == dict((k, n) for k, n, _c in SKILLS)[key]
    # most people short first
    shorts = [g["people_short"] for g in body["gaps"]]
    assert shorts == sorted(shorts, reverse=True)


def test_people_short_is_exact_for_shares_that_floats_get_wrong(ctx: Ctx, fp: FakePorts) -> None:
    """70% of 20 people is 14 exactly, but 0.7 x 20 is 14.000000000000002 in floats."""
    wf = fp.wf
    _put_targets(ctx, "hr_admin", 4, [_target("accounting", 1, 70)])
    members = _members(wf, 4)
    assert len(members) == 20
    holders = _hand_supply(wf, members, "accounting", 1)
    row = ctx.as_role("hr_admin").get(f"{API}/gaps", params={"department_id": 4}).json()["gaps"][0]
    assert row["people_short"] == max(0, 14 - holders)


def test_gap_list_marks_critical_gaps_and_sorts_hidden_rows_last(ctx: Ctx, fp: FakePorts) -> None:
    _put_targets(ctx, "hr_admin", 1, [_target("python", 5, 90)])  # few people at level 5
    _put_targets(ctx, "hr_admin", TINY_DEPARTMENT, [_target("negotiation", 3, 50)])
    _put_targets(ctx, "hr_admin", 5, [_target("leadership", 3, 50)])
    body = ctx.as_role("hr_specialist").get(f"{API}/gaps").json()
    gaps = body["gaps"]
    assert [g["suppressed"] for g in gaps] == [False, True, True]
    assert gaps[0]["department_id"] == 1 and gaps[0]["critical"] is True
    for g in gaps[1:]:  # Legal (4) and People & Culture (hidden with it): target shown, rest null
        assert g["target_share"] == 50.0 and g["target_level"] == 3
        assert all(
            g[k] is None
            for k in ("headcount", "holders", "actual_share", "gap_pp", "people_short", "critical")
        )


def test_gap_for_one_department_alone_matches_the_company_view(ctx: Ctx, fp: FakePorts) -> None:
    _put_targets(ctx, "hr_admin", 5, [_target("leadership", 3, 50)])
    hr = ctx.as_role("hr_specialist")
    alone = hr.get(f"{API}/gaps", params={"department_id": 5}).json()["gaps"]
    assert [g["suppressed"] for g in alone] == [True]  # same hiding as in the company view


def test_manager_gaps_use_only_the_team_inside_each_department(ctx: Ctx, fp: FakePorts) -> None:
    wf = fp.wf
    _put_targets(ctx, "hr_admin", 1, [_target("python", 3, 60)])
    _put_targets(ctx, "hr_admin", 2, [_target("negotiation", 3, 60)])
    lead = wf.leads[1][0]
    team = [m for m in wf.tree_of(lead) if wf.people[m].employed_on(TODAY)]
    body = _as_manager_of(ctx, lead).get(f"{API}/gaps").json()
    assert body["scope"]["kind"] == "team"
    (row,) = body["gaps"]  # Sales has nobody in this team
    holders = _hand_supply(wf, team, "python")
    assert row["department_id"] == 1 and row["headcount"] == len(team) and row["holders"] == holders


def test_targets_validate_level_and_share(ctx: Ctx, fp: FakePorts) -> None:
    ok = [_target("python", 3, 60)]
    bad: list[tuple[int, list[dict[str, Any]]]] = [
        (1, [_target("python", 0, 60)]),
        (1, [_target("python", 6, 60)]),
        (1, [_target("python", 3, -1)]),
        (1, [_target("python", 3, 100.5)]),
        (1, [_target("python", 3, 33.333)]),  # more than two decimals
        (1, [_target("no_such_skill", 3, 60)]),
        (1, [_target("python", 3, 60), _target("python", 4, 50)]),  # twice
        (99, ok),  # unknown department
        (0, ok),
    ]
    for department_id, targets in bad:
        r = _put_targets(ctx, "hr_admin", department_id, targets)
        assert r.status_code == 422, (department_id, targets, r.text)
    with ctx.db() as db:
        assert db.execute(select(PaSkillTarget)).first() is None  # nothing was saved
    assert (
        _put_targets(
            ctx, "hr_admin", 1, [_target("python", 1, 0), _target("sql", 5, 100)]
        ).status_code
        == 200
    )


@pytest.mark.parametrize("role", ["employee", "manager", "system_admin", "auditor"])
def test_targets_need_plan_permission(ctx: Ctx, fp: FakePorts, role: str) -> None:
    r = _put_targets(ctx, role, 1, [_target("python", 3, 60)])
    assert r.status_code == 403
    (event,) = [e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id(role)]
    assert event.target == "permission:analytics:plan"
    with ctx.db() as db:
        assert db.execute(select(PaSkillTarget)).first() is None


def test_hr_specialist_and_admin_may_set_targets(ctx: Ctx, fp: FakePorts) -> None:
    for role in ("hr_specialist", "hr_admin"):
        r = _put_targets(ctx, role, 2, [_target("negotiation", 3, 50)])
        assert r.status_code == 200 and r.json()["department_name"] == "Sales"


def test_targets_need_a_csrf_token(ctx: Ctx, fp: FakePorts) -> None:
    c = ctx.as_role("hr_admin")
    r = c.put(f"{API}/targets", json={"department_id": 1, "targets": []})
    assert r.status_code == 403


def test_targets_replace_the_whole_department_and_are_audited_without_values(
    ctx: Ctx, fp: FakePorts
) -> None:
    first = _put_targets(ctx, "hr_admin", 1, [_target("python", 3, 60), _target("sql", 3, 50)])
    assert first.json() == {
        "department_id": 1,
        "department_name": "Engineering",
        "count": 2,
        "targets": [
            {
                "skill_key": "python",
                "skill_name": "Python",
                "target_level": 3,
                "target_share": 60.0,
            },
            {"skill_key": "sql", "skill_name": "SQL", "target_level": 3, "target_share": 50.0},
        ],
    }
    _put_targets(ctx, "hr_admin", 2, [_target("negotiation", 3, 40)])
    second = _put_targets(ctx, "hr_admin", 1, [_target("python", 4, 75.5)])
    assert second.json()["count"] == 1
    with ctx.db() as db:
        rows = {
            (r.department_id, r.skill_key): (r.target_level, float(r.target_share))
            for r in db.execute(select(PaSkillTarget)).scalars()
        }
        assert rows == {(1, "python"): (4, 75.5), (2, "negotiation"): (3, 40.0)}
        assert all(
            r.updated_by_user_id == ctx.user_id("hr_admin")
            for r in db.execute(select(PaSkillTarget)).scalars()
        )
    assert _put_targets(ctx, "hr_admin", 1, []).json()["count"] == 0  # an empty list clears
    events = _events(ctx, "skills.targets_updated")
    assert [e.details for e in events] == [
        {"department_id": 1, "count": 2},
        {"department_id": 2, "count": 1},
        {"department_id": 1, "count": 1},
        {"department_id": 1, "count": 0},
    ]  # ids and counts only, no levels or shares
    assert all(e.actor_user_id == ctx.user_id("hr_admin") for e in events)


# --- Role coverage ------------------------------------------------------------------------------


def test_role_coverage_bands_equal_a_hand_count_with_module4_scoring(
    ctx: Ctx, fp: FakePorts
) -> None:
    wf = fp.wf
    r = ctx.as_role("hr_specialist").get(f"{API}/role-coverage")
    assert r.status_code == 200, r.text
    body = r.json()
    assert (body["ready_from"], body["development_from"]) == (80.0, 60.0)
    assert body["headcount"] == 243
    roles = {row["role_key"]: row for row in body["roles"]}
    assert set(roles) == {role.key for role in ROLES}
    for role in ROLES:
        reqs = [scoring.RequiredSkill(k, lvl, w) for k, lvl, w in role.skills]
        scores = [scoring.score(wf.skill_levels[m], reqs).score for m in _members(wf)]
        row = roles[role.key]
        ready = sum(1 for s in scores if s >= 80)
        development = sum(1 for s in scores if 60 <= s < 80)
        rest = sum(1 for s in scores if s < 60)
        assert ready + development + rest == 243
        expected = {"ready": ready, "development": development, "rest": rest}
        hidden_people = 0
        for name, count in expected.items():
            cell = row[name]
            if cell["suppressed"]:
                assert cell["count"] is None
                hidden_people += count
            else:
                assert cell["count"] == count, (role.key, name)  # shown values are the hand count
                assert not 0 < count < K  # a small non-empty cell is never shown
        assert hidden_people == 0 or hidden_people >= K  # total - visible stays above K
        assert row["title"] == role.title


def test_role_coverage_reads_scores_once_per_role(ctx: Ctx, fp: FakePorts) -> None:
    assert ctx.as_role("hr_admin").get(f"{API}/role-coverage").status_code == 200
    calls = fp.total_calls()
    assert calls["profile"] == 0 and calls["profiles"] == len(ROLES) and calls["search"] == 1


class _Levels(FakeSkillsDirectory):
    """Skills port with explicit levels, to build small cells on purpose."""

    def __init__(self, base: FakeSkillsDirectory, levels: dict[int, dict[str, int]]) -> None:
        super().__init__(base._wf)
        self._levels = levels

    def profile(self, employee_id: int) -> dict[str, int]:
        return dict(self._levels.get(employee_id, {}))

    def profiles(self, employee_ids: Any) -> dict[int, dict[str, int]]:
        self.calls["profiles"] += 1
        return {e: dict(self._levels.get(e, {})) for e in employee_ids}


RARE = RoleDTO("rare_role", "Rare role", (("python", 5, 1), ("sql", 5, 1)))


def _coverage_with(ctx: Ctx, ready: int, development: int) -> dict[str, Any]:
    """Company role coverage where exactly ``ready`` people score 100 and ``development`` 70."""
    wf = workforce()
    ids = _members(wf)
    levels: dict[int, dict[str, int]] = {i: {} for i in ids}
    for i in ids[:ready]:
        levels[i] = {"python": 5, "sql": 5}
    for i in ids[ready : ready + development]:
        levels[i] = {"python": 3, "sql": 4}  # (3/5 + 4/5) / 2 = 70
    install_roles(ctx, (RARE,))
    skills = _Levels(FakeSkillsDirectory(wf), levels)
    with fake_ports(ctx, skills=skills):
        r = ctx.as_role("hr_specialist").get(f"{API}/role-coverage")
    assert r.status_code == 200, r.text
    (row,) = r.json()["roles"]
    return row  # type: ignore[no-any-return]


def test_role_coverage_suppresses_small_counts(ctx: Ctx) -> None:
    row = _coverage_with(ctx, ready=3, development=2)
    assert row["ready"] == {"count": None, "suppressed": True}
    assert row["development"] == {"count": None, "suppressed": True}
    assert row["rest"] == {"count": 238, "suppressed": False}  # 3 + 2 hidden people, five in all
    assert row["total"] == 243


def test_role_coverage_hides_a_second_cell_when_one_small_cell_would_leak(ctx: Ctx) -> None:
    row = _coverage_with(ctx, ready=3, development=0)
    assert row["ready"]["suppressed"] is True
    assert row["development"] == {"count": 0, "suppressed": False}  # nobody: nothing to protect
    assert row["rest"]["suppressed"] is True  # else total - development - rest = 3 would leak
    assert row["total"] == 243


def test_role_coverage_shows_cells_of_five_or_more(ctx: Ctx) -> None:
    row = _coverage_with(ctx, ready=5, development=6)
    assert row["ready"]["count"] == 5 and row["development"]["count"] == 6
    assert row["rest"]["count"] == 232 and not row["rest"]["suppressed"]


def test_role_coverage_is_for_hr_only(ctx: Ctx, fp: FakePorts) -> None:
    manager = _as_manager_of(ctx, fp.wf.leads[1][0])
    assert manager.get(f"{API}/role-coverage").status_code == 403
    (event,) = [
        e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id("manager")
    ]
    assert event.target == "permission:analytics:read:all"


# --- Employee matches ---------------------------------------------------------------------------


def _module4_analysis(hr: Any, employee_id: int, role_key: str) -> dict[str, Any]:
    r = hr.get(f"/api/v1/decision/employees/{employee_id}/analysis", params={"role_key": role_key})
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


def test_employee_matches_equal_module4_scores(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    ids = _members(fp.wf, 1)[:12] + _members(fp.wf, 2)[:12] + _members(fp.wf, 5)[:6]
    seen_courses = 0
    for employee_id in ids:
        r = hr.get(f"{API}/employees/{employee_id}/matches")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["employee_id"] == employee_id
        assert 1 <= len(body["matches"]) <= 3
        scores = [m["score"] for m in body["matches"]]
        assert scores == sorted(scores, reverse=True)
        for m in body["matches"]:
            theirs = _module4_analysis(hr, employee_id, m["role_key"])
            assert m["score"] == theirs["score"], (employee_id, m["role_key"])
            assert m["explanation"] == theirs["explanation"]
            keep = ("skill_key", "required", "actual", "weight", "max_points", "points", "gap")
            assert [{k: s[k] for k in keep} for s in m["skills"]] == [
                {k: s[k] for k in keep} for s in theirs["breakdown"]
            ]
            keep_c = ("course_key", "hours", "target_level", "skill_key", "gap")
            assert [{k: c[k] for k in keep_c} for c in m["courses"]] == [
                {k: c[k] for k in keep_c} for c in theirs["courses"]
            ]
            seen_courses += len(m["courses"])
    assert seen_courses > 0  # the sample really contained gaps with course suggestions


def test_employee_matches_are_the_three_best_roles_by_score(ctx: Ctx, fp: FakePorts) -> None:
    wf = fp.wf
    employee_id = _members(wf, 1)[3]
    body = ctx.as_role("hr_admin").get(f"{API}/employees/{employee_id}/matches").json()
    expected = sorted(
        (
            -scoring.score(
                wf.skill_levels[employee_id],
                [scoring.RequiredSkill(k, lvl, w) for k, lvl, w in role.skills],
            ).score,
            role.title,
            role.key,
        )
        for role in ROLES
    )[:3]
    assert [m["role_key"] for m in body["matches"]] == [e[2] for e in expected]
    assert [m["band"] for m in body["matches"]] == [
        "ready" if -e[0] >= 80 else "development" if -e[0] >= 60 else "rest" for e in expected
    ]


def test_course_suggestions_close_the_missing_levels_through_the_api(
    ctx: Ctx, fp: FakePorts
) -> None:
    wf = fp.wf
    hr = ctx.as_role("hr_admin")
    checked = 0
    for employee_id in _members(wf, 1)[:30]:
        for m in hr.get(f"{API}/employees/{employee_id}/matches").json()["matches"]:
            missing = {s["skill_key"]: s for s in m["skills"] if s["gap"] > 0}
            assert {c["skill_key"] for c in m["courses"]} <= set(missing)
            for c in m["courses"]:
                need = missing[c["skill_key"]]
                assert c["target_level"] > need["actual"]  # it raises the level
                assert c["gap"] == need["gap"]
                checked += 1
                if c["target_level"] < need["required"]:  # only when no course reaches it
                    assert (
                        max(
                            course.target_level
                            for course in fp.skills.courses()
                            if course.skill_key == c["skill_key"]
                        )
                        == c["target_level"]
                    )
    assert checked > 0


def test_matches_view_is_audited_with_the_employee_id_only(ctx: Ctx, fp: FakePorts) -> None:
    employee_id = _members(fp.wf, 3)[2]
    assert (
        ctx.as_role("hr_specialist").get(f"{API}/employees/{employee_id}/matches").status_code
        == 200
    )
    (event,) = _events(ctx, "skills.matches_viewed")
    assert event.details == {"employee_id": employee_id}
    assert event.actor_user_id == ctx.user_id("hr_specialist")


def test_matches_response_has_no_personal_attributes(ctx: Ctx, fp: FakePorts) -> None:
    body = ctx.as_role("hr_admin").get(f"{API}/employees/{_members(fp.wf, 1)[0]}/matches").json()
    assert set(body) == {"employee_id", "employee_name", "job_title", "matches"}
    text = str(body).lower()
    for word in ("birth", "phone", "home_city", "email", "salary", "gender", "nationality"):
        assert word not in text


def test_manager_sees_matches_of_own_reports_only(ctx: Ctx, fp: FakePorts) -> None:
    wf = fp.wf
    lead = wf.leads[1][0]
    report = next(m for m in wf.tree_of(lead) if wf.people[m].employed_on(TODAY))
    outsider = _members(wf, 2)[5]
    manager = _as_manager_of(ctx, lead)
    assert manager.get(f"{API}/employees/{report}/matches").status_code == 200
    assert manager.get(f"{API}/employees/{outsider}/matches").status_code == 403
    assert manager.get(f"{API}/employees/{lead}/matches").status_code == 403  # not themselves
    unknown = manager.get(f"{API}/employees/999999/matches")
    assert unknown.status_code == 403  # no hint whether the id exists
    denied = [e for e in _events(ctx, "access.denied") if e.actor_user_id == ctx.user_id("manager")]
    assert [e.target for e in denied] == [
        f"employee:{outsider}:matches",
        f"employee:{lead}:matches",
        "employee:999999:matches",
    ]
    assert all(e.details == {"reason": "out_of_scope"} for e in denied)
    assert len(_events(ctx, "skills.matches_viewed")) == 1  # only the allowed view


def test_employee_role_cannot_read_matches(ctx: Ctx, fp: FakePorts) -> None:
    c = ctx.as_role("employee")
    assert c.get(f"{API}/employees/{_members(fp.wf, 1)[0]}/matches").status_code == 403
    (event,) = _events(ctx, "access.denied")
    assert event.target == "permission:talent:recommend"


def test_unknown_employee_is_404_for_hr_and_id_must_be_positive(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_specialist")
    assert hr.get(f"{API}/employees/999999/matches").status_code == 404
    assert hr.get(f"{API}/employees/0/matches").status_code == 422


# --- Seed ---------------------------------------------------------------------------------------


def test_seed_writes_demo_targets_once_for_skills_the_department_holds(ctx: Ctx) -> None:
    with ctx.db() as db:
        rows = list(db.execute(select(PaSkillTarget)).scalars())
        assert rows  # the test database was seeded with demo targets
        per_department = Counter(r.department_id for r in rows)
        assert max(per_department.values()) <= 3
        assert all(1 <= r.target_level <= 5 and 0 <= r.target_share <= 100 for r in rows)
        with db.begin_nested():
            assert seed_skills(db, random.Random(4144), Ports()) == 0  # a second run adds nothing
        assert len(list(db.execute(select(PaSkillTarget)).scalars())) == len(rows)


def test_seed_is_reproducible(ctx: Ctx) -> None:
    with ctx.db() as db:
        before = sorted(
            (r.department_id, r.skill_key, r.target_level, float(r.target_share))
            for r in db.execute(select(PaSkillTarget)).scalars()
        )
        for r in db.execute(select(PaSkillTarget)).scalars():
            db.delete(r)
        db.flush()
        assert seed_skills(db, random.Random(4144), Ports()) == len(before)
        after = sorted(
            (r.department_id, r.skill_key, r.target_level, float(r.target_share))
            for r in db.execute(select(PaSkillTarget)).scalars()
        )
        assert after == before
        db.rollback()
