"""Module 2 career (PDF 2.2.5): critical positions and succession plans (HR only).

Selin (HR specialist) and Deniz (HR admin) manage plans. Employees and managers never
see them. Every read of a plan is audited like a compensation read.
"""

from __future__ import annotations

from typing import Any

import pytest

from app.modules.talent.career.adapters import SqlCareerFacts
from app.modules.talent.ports import SuccessionCoverageDTO
from tests.conftest import Ctx
from tests.talent.test_career_helpers import (
    API,
    audit,
    denials,
    make_path,
    positions,
    set_level,
    strangers,
    terminate,
)

WHY = "The department cannot run without this role for long."


def mark(ctx: Ctx, hr: Any, position_id: int, reason: str = WHY) -> Any:
    return ctx.put(hr, f"{API}/succession/critical/{position_id}", {"reason": reason})


def make_plan(
    ctx: Ctx,
    hr: Any,
    *,
    successors: list[int] | None = None,
    incumbent: int | None = None,
    risk: str = "medium",
    target_step: int | None = None,
    which: int = 0,
) -> dict[str, Any]:
    """Mark one position critical, create its plan and set the successors."""
    pos = positions(ctx, 4)[which]
    assert mark(ctx, hr, pos.id).status_code == 200
    body = {
        "position_id": pos.id,
        "incumbent_employee_id": incumbent,
        "target_step_id": target_step,
        "risk_of_loss": risk,
    }
    r = ctx.post(hr, f"{API}/succession/plans", body)
    assert r.status_code == 201, r.text
    plan = r.json()
    if successors:
        items = [{"employee_id": e} for e in successors]
        r = ctx.put(hr, f"{API}/succession/plans/{plan['id']}/successors", {"successors": items})
        assert r.status_code == 200, r.text
        plan = r.json()
    return plan


# --- Critical positions ---------------------------------------------------------------------------


def test_hr_marks_a_position_critical_and_lists_it(ctx: Ctx, hr: Any) -> None:
    pos = positions(ctx)[0]
    r = mark(ctx, hr, pos.id)
    assert r.status_code == 200, r.text
    assert r.json()["title"] == pos.title and r.json()["reason"] == WHY
    listed = hr.get(f"{API}/succession/positions").json()
    assert [p["critical"] for p in listed if p["position_id"] == pos.id] == [True]
    assert sum(p["critical"] for p in listed) == 1
    assert [e.target for e in audit(ctx, "succession.critical_marked")] == [f"position:{pos.id}"]


def test_marking_needs_a_known_active_position_and_a_reason(ctx: Ctx, hr: Any) -> None:
    pos = positions(ctx)[0]
    assert mark(ctx, hr, 999999).status_code == 422
    assert mark(ctx, hr, pos.id, "short").status_code == 422
    assert mark(ctx, hr, pos.id, "x" * 301).status_code == 422
    assert hr.get(f"{API}/succession/critical").json()["items"] == []


def test_plan_requires_critical_position(ctx: Ctx, hr: Any) -> None:
    pos = positions(ctx)[0]
    r = ctx.post(hr, f"{API}/succession/plans", {"position_id": pos.id})
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_critical"
    unknown = ctx.post(hr, f"{API}/succession/plans", {"position_id": 999999})
    assert unknown.status_code == 422 and unknown.json()["error"]["code"] == "unknown_position"
    assert hr.get(f"{API}/succession/plans").json() == []


def test_one_plan_per_position(ctx: Ctx, hr: Any) -> None:
    plan = make_plan(ctx, hr)
    r = ctx.post(hr, f"{API}/succession/plans", {"position_id": plan["position_id"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "plan_exists"
    assert len(hr.get(f"{API}/succession/plans").json()) == 1


def test_a_critical_mark_with_a_plan_cannot_be_removed(ctx: Ctx, hr: Any) -> None:
    plan = make_plan(ctx, hr)
    url = f"{API}/succession/critical/{plan['position_id']}"
    r = hr.delete(url, headers=ctx.csrf(hr))
    assert r.status_code == 409 and r.json()["error"]["code"] == "has_plan"
    spare = positions(ctx, 2)[1]
    mark(ctx, hr, spare.id)
    gone = hr.delete(f"{API}/succession/critical/{spare.id}", headers=ctx.csrf(hr))
    assert gone.status_code == 204
    assert len(audit(ctx, "succession.critical_unmarked")) == 1
    again = hr.delete(f"{API}/succession/critical/{spare.id}", headers=ctx.csrf(hr))
    assert again.status_code == 404


# --- Plans and successors -------------------------------------------------------------------------


def test_plan_fields_are_checked(ctx: Ctx, hr: Any) -> None:
    pos = positions(ctx)[0]
    mark(ctx, hr, pos.id)
    base = {"position_id": pos.id}
    (gone,) = strangers(ctx, 1)
    terminate(ctx, gone)
    for label, extra in {
        "bad risk": {"risk_of_loss": "extreme"},
        "unknown incumbent": {"incumbent_employee_id": 999999},
        "left company": {"incumbent_employee_id": gone},
        "unknown step": {"target_step_id": 999999},
    }.items():
        assert ctx.post(hr, f"{API}/succession/plans", {**base, **extra}).status_code == 422, label
    assert hr.get(f"{API}/succession/plans").json() == []


def test_successor_cannot_be_incumbent(ctx: Ctx, hr: Any) -> None:
    a, b = strangers(ctx, 2)
    plan = make_plan(ctx, hr, incumbent=a, successors=[b])
    url = f"{API}/succession/plans/{plan['id']}/successors"
    r = ctx.put(hr, url, {"successors": [{"employee_id": b}, {"employee_id": a}]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "successor_is_incumbent"
    # Naming a current successor as the incumbent is refused as well.
    body = {"incumbent_employee_id": b, "risk_of_loss": "medium"}
    r = ctx.put(hr, f"{API}/succession/plans/{plan['id']}", body)
    assert r.status_code == 422 and r.json()["error"]["code"] == "successor_is_incumbent"
    kept = hr.get(f"{API}/succession/plans/{plan['id']}").json()
    assert kept["incumbent_employee_id"] == a
    assert [s["employee_id"] for s in kept["successors"]] == [b]


def test_more_than_five_successors_is_422(ctx: Ctx, hr: Any) -> None:
    people = strangers(ctx, 6)
    plan = make_plan(ctx, hr, successors=people[:5])
    url = f"{API}/succession/plans/{plan['id']}/successors"
    r = ctx.put(hr, url, {"successors": [{"employee_id": e} for e in people]})
    assert r.status_code == 422
    assert len(hr.get(f"{API}/succession/plans/{plan['id']}").json()["successors"]) == 5


def test_successor_must_be_a_distinct_active_employee(ctx: Ctx, hr: Any) -> None:
    a, b = strangers(ctx, 2)
    plan = make_plan(ctx, hr, successors=[a])
    url = f"{API}/succession/plans/{plan['id']}/successors"
    assert ctx.put(hr, url, {"successors": [{"employee_id": 999999}]}).status_code == 422
    assert (
        ctx.put(hr, url, {"successors": [{"employee_id": a}, {"employee_id": a}]}).status_code
        == 422
    )
    terminate(ctx, b)
    r = ctx.put(hr, url, {"successors": [{"employee_id": b}]})
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_employee"
    bad_level = ctx.put(hr, url, {"successors": [{"employee_id": a, "readiness": "soon"}]})
    assert bad_level.status_code == 422
    kept = hr.get(f"{API}/succession/plans/{plan['id']}").json()
    assert [s["employee_id"] for s in kept["successors"]] == [a]  # a failed call changes nothing


def test_hr_cannot_name_themselves_as_successor(ctx: Ctx, hr: Any) -> None:
    plan = make_plan(ctx, hr)
    me = ctx.employee_id("hr_specialist")
    url = f"{API}/succession/plans/{plan['id']}/successors"
    r = ctx.put(hr, url, {"successors": [{"employee_id": me}]})
    assert r.status_code == 403
    assert len(denials(ctx, "self_successor")) == 1  # committed before the 403
    assert hr.get(f"{API}/succession/plans/{plan['id']}").json()["successors"] == []


def test_plan_lists_ranked_successors_with_readiness_scores(ctx: Ctx, hr: Any) -> None:
    """Acceptance 5: ranked successors with readiness scores, every read audited."""
    _, step = make_path(ctx)  # Senior Engineer: python 4 (3), sql 3 (2), cloud 3 (1)
    full, half, none = strangers(ctx, 3)
    for skill, level in (("python", 4), ("sql", 3), ("cloud", 3)):
        set_level(ctx, full, skill, level)
    set_level(ctx, half, "python", 4)
    set_level(ctx, half, "sql", None)
    set_level(ctx, half, "cloud", None)
    for skill in ("python", "sql", "cloud"):
        set_level(ctx, none, skill, None)
    plan = make_plan(ctx, hr, target_step=step, successors=[half, full, none])
    seen = hr.get(f"{API}/succession/plans/{plan['id']}").json()
    assert seen["target_step_title"] == "Senior Engineer"
    rows = [
        (s["rank"], s["employee_id"], s["readiness_pct"], s["readiness"], s["suggested_readiness"])
        for s in seen["successors"]
    ]
    assert rows == [
        (1, half, 50.0, "one_to_two_years", "one_to_two_years"),
        (2, full, 100.0, "ready_now", "ready_now"),
        (3, none, 0.0, "later", "later"),
    ]
    assert seen["successors"][1]["readiness_text"] == "Ready now"
    assert seen["warnings"] == [{"code": "vacant", "text": "No incumbent named"}]


def test_hr_can_override_the_suggested_readiness_and_it_is_kept(ctx: Ctx, hr: Any) -> None:
    _, step = make_path(ctx)
    (person,) = strangers(ctx, 1)
    plan = make_plan(ctx, hr, target_step=step)
    url = f"{API}/succession/plans/{plan['id']}/successors"
    body = {
        "successors": [{"employee_id": person, "readiness": "ready_now", "note": "Acting lead."}]
    }
    got = ctx.put(hr, url, body).json()["successors"][0]
    assert (got["readiness"], got["suggested_readiness"], got["note"]) == (
        "ready_now",
        "later",
        "Acting lead.",
    )
    assert (
        hr.get(f"{API}/succession/plans/{plan['id']}").json()["successors"][0]["readiness"]
        == "ready_now"
    )


def test_without_a_target_step_the_default_readiness_is_the_longest_wait(ctx: Ctx, hr: Any) -> None:
    (person,) = strangers(ctx, 1)
    plan = make_plan(ctx, hr, successors=[person])
    (s,) = plan["successors"]
    assert (s["readiness"], s["readiness_pct"], s["suggested_readiness"]) == ("later", None, None)


def test_the_successor_list_is_replaced_as_a_whole(ctx: Ctx, hr: Any) -> None:
    a, b, c = strangers(ctx, 3)
    plan = make_plan(ctx, hr, successors=[a, b])
    url = f"{API}/succession/plans/{plan['id']}/successors"
    swapped = ctx.put(hr, url, {"successors": [{"employee_id": c}, {"employee_id": a}]}).json()
    assert [(s["rank"], s["employee_id"]) for s in swapped["successors"]] == [(1, c), (2, a)]
    cleared = ctx.put(hr, url, {"successors": []}).json()
    assert cleared["successors"] == []
    assert {"code": "no_successor", "text": "No successor named"} in cleared["warnings"]
    changed = audit(ctx, "succession.successors_changed")
    assert [e.details for e in changed] == [{"count": 2}, {"count": 2}, {"count": 0}]


def test_updating_a_plan_changes_risk_incumbent_and_step(ctx: Ctx, hr: Any) -> None:
    _, step = make_path(ctx)
    (boss,) = strangers(ctx, 1)
    plan = make_plan(ctx, hr)
    body = {"incumbent_employee_id": boss, "target_step_id": step, "risk_of_loss": "high"}
    r = ctx.put(hr, f"{API}/succession/plans/{plan['id']}", body)
    assert r.status_code == 200, r.text
    got = r.json()
    assert (got["risk_of_loss"], got["incumbent_employee_id"], got["target_step_id"]) == (
        "high",
        boss,
        step,
    )
    assert got["incumbent_name"] and "vacant" not in {w["code"] for w in got["warnings"]}
    assert [e.details["created"] for e in audit(ctx, "succession.plan_saved")] == [True, False]
    assert ctx.put(hr, f"{API}/succession/plans/99999", body).status_code == 404


def test_succession_read_is_audited(ctx: Ctx, hr: Any, hr_admin: Any) -> None:
    plan = make_plan(ctx, hr)
    assert audit(ctx, "data.sensitive_read") == []
    hr.get(f"{API}/succession/plans/{plan['id']}")
    hr_admin.get(f"{API}/succession/critical")
    hr_admin.get(f"{API}/succession/plans")
    reads = audit(ctx, "data.sensitive_read")
    assert [r.target for r in reads] == [
        f"succession_plan:{plan['id']}",
        "succession:overview",
        "succession:plans",
    ]
    assert [r.actor_user_id for r in reads] == [
        ctx.user_id("hr_specialist"),
        ctx.user_id("hr_admin"),
        ctx.user_id("hr_admin"),
    ]
    assert hr.get(f"{API}/succession/plans/99999").status_code == 404


def test_the_critical_overview_warns_about_every_gap(ctx: Ctx, hr: Any) -> None:
    ready, later, boss, filler = strangers(ctx, 4)
    _, step = make_path(ctx)
    for skill, level in (("python", 4), ("sql", 3), ("cloud", 3)):
        set_level(ctx, ready, skill, level)
    set_level(ctx, later, "python", 1)
    covered = make_plan(ctx, hr, incumbent=boss, target_step=step, successors=[ready], which=0)
    thin = make_plan(ctx, hr, incumbent=filler, target_step=step, successors=[later], which=1)
    vacant = make_plan(ctx, hr, which=2)
    unplanned = positions(ctx, 4)[3]
    mark(ctx, hr, unplanned.id)
    overview = hr.get(f"{API}/succession/critical").json()
    by = {i["position_id"]: i for i in overview["items"]}
    codes = {pid: [w["code"] for w in i["warnings"]] for pid, i in by.items()}
    assert codes[covered["position_id"]] == []
    assert codes[thin["position_id"]] == ["no_ready_successor"]
    assert codes[vacant["position_id"]] == ["vacant", "no_successor"]
    assert codes[unplanned.id] == ["no_plan"]
    assert (
        by[covered["position_id"]]["successors_total"],
        by[covered["position_id"]]["successors_ready_now"],
    ) == (1, 1)
    assert by[unplanned.id]["plan_id"] is None and by[unplanned.id]["risk_of_loss"] is None
    assert overview["pool"] == {
        "critical_total": 4,
        "with_plan": 3,
        "with_ready_successor": 1,
        "without_ready_successor": 3,
    }


# --- The CareerFacts port ---------------------------------------------------------------------


def test_succession_coverage_port_gives_counts_only(ctx: Ctx, hr: Any) -> None:
    ready, later, boss = strangers(ctx, 3)
    _, step = make_path(ctx)
    for skill, level in (("python", 4), ("sql", 3), ("cloud", 3)):
        set_level(ctx, ready, skill, level)
    plan = make_plan(
        ctx, hr, incumbent=boss, risk="high", target_step=step, successors=[ready, later]
    )
    unplanned = positions(ctx, 2)[1]
    mark(ctx, hr, unplanned.id)
    with ctx.db() as db:
        rows = SqlCareerFacts(db).succession_coverage()
    by = {r.position_id: r for r in rows}
    assert isinstance(by[plan["position_id"]], SuccessionCoverageDTO)
    got = by[plan["position_id"]]
    assert (got.risk_of_loss, got.successors_ready_now, got.successors_total) == ("high", 1, 2)
    assert got.department_id == positions(ctx, 1)[0].department_id
    assert (by[unplanned.id].risk_of_loss, by[unplanned.id].successors_total) == ("not_assessed", 0)
    fields = set(SuccessionCoverageDTO.__dataclass_fields__)
    assert fields == {
        "position_id",
        "department_id",
        "risk_of_loss",
        "successors_ready_now",
        "successors_total",
    }


@pytest.mark.parametrize("role", ["employee", "manager"])
def test_non_hr_roles_never_reach_the_plan_routes(ctx: Ctx, role: str) -> None:
    plan = make_plan(ctx, ctx.as_role("hr_specialist"))
    c = ctx.as_role(role)
    assert c.get(f"{API}/succession/plans/{plan['id']}").status_code == 403
    assert c.get(f"{API}/succession/critical").status_code == 403
    assert (
        ctx.put(
            c, f"{API}/succession/plans/{plan['id']}/successors", {"successors": []}
        ).status_code
        == 403
    )
