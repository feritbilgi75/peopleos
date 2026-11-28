"""Module 2 career (PDF 2.2.5): paths, targets, internal mobility and high potential.

Roles: Ayla (employee) reports to Mert (manager). Selin (HR specialist) and Deniz (HR admin)
are HR. The frozen clock is 24 Nov 2026. The demo organisation has no career data, so each
test builds the paths, openings and ratings it needs. Succession has its own test file.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import select, update

from app.modules.core_hr.models import HrEmployee
from app.modules.talent.career.adapters import SqlCareerFacts
from app.modules.talent.career.models import TaCareerTarget
from app.modules.talent.recruiting.models import TaApplication, TaRequisition
from tests.conftest import Ctx
from tests.talent.test_career_helpers import (
    API,
    LEARNING,
    RECRUITING,
    audit,
    denials,
    events,
    install_fakes,
    make_path,
    make_requisition,
    notices,
    set_level,
    set_target,
    strangers,
    terminate,
)


@pytest.fixture(autouse=True)
def clean_slate(ctx: Ctx) -> None:
    """The recruiting seed has internal requisitions. Hide them: each test makes its own."""
    with ctx.db() as db, db.begin():
        db.execute(update(TaRequisition).values(visibility="external"))


# --- Career paths and my target ---------------------------------------------------------------


def path_body(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "key": "eng-track",
        "name": "Engineering craft",
        "description": "From features to direction.",
        "active": True,
        "steps": [
            {
                "title": "Engineer",
                "summary": "Delivers features.",
                "skills": [
                    {"skill_key": "python", "required_level": 3, "weight": 3},
                    {"skill_key": "sql", "required_level": 2, "weight": 1},
                ],
            },
            {
                "title": "Senior Engineer",
                "skills": [{"skill_key": "python", "required_level": 4, "weight": 3}],
            },
        ],
    }
    body.update(over)
    return body


def test_hr_defines_a_path_and_an_employee_reads_it(ctx: Ctx, hr: Any, employee: Any) -> None:
    r = ctx.post(hr, f"{API}/paths", path_body())
    assert r.status_code == 201, r.text
    made = r.json()
    assert [s["title"] for s in made["steps"]] == ["Engineer", "Senior Engineer"]
    assert [s["position"] for s in made["steps"]] == [1, 2]
    assert made["steps"][0]["skills"][0] == {
        "skill_key": "python",
        "skill_name": "Python",
        "required_level": 3,
        "weight": 3,
    }
    listed = employee.get(f"{API}/paths").json()
    assert [p["key"] for p in listed] == ["eng-track"]
    assert employee.get(f"{API}/paths/eng-track").json()["steps"][1]["title"] == "Senior Engineer"
    saved = audit(ctx, "career.path_saved")
    assert len(saved) == 1 and saved[0].details == {"created": True, "steps": 2}


def test_employee_and_manager_cannot_write_paths(ctx: Ctx, employee: Any, manager: Any) -> None:
    for client in (employee, manager):
        assert ctx.post(client, f"{API}/paths", path_body()).status_code == 403
    assert employee.get(f"{API}/paths").json() == []


def test_path_validation_returns_422(ctx: Ctx, hr: Any) -> None:
    def skill(key: str = "python", level: int = 3) -> dict[str, Any]:
        return {"skill_key": key, "required_level": level, "weight": 1}

    def one(**step: Any) -> dict[str, Any]:
        return path_body(steps=[{"title": "Engineer", "skills": [skill()], **step}])

    twelve = [skill(k) for k in ("python", "typescript", "sql", "cloud", "testing", "security")]
    twelve += [
        skill(k)
        for k in (
            "data_analysis",
            "product_discovery",
            "ux_research",
            "coaching",
            "leadership",
            "communication",
        )
    ]
    assert len(twelve) == 12
    bad = {
        "level too high": one(skills=[skill(level=6)]),
        "level too low": one(skills=[skill(level=0)]),
        "13 skills": one(skills=[*twelve, skill("negotiation")]),
        "unknown skill": one(skills=[skill("juggling")]),
        "skill twice": one(skills=[skill(), skill()]),
        "no steps": path_body(steps=[]),
        "11 steps": path_body(steps=[{"title": f"Step {i}", "skills": []} for i in range(11)]),
        "short title": one(title="x"),
        "bad key": path_body(key="Not A Key"),
        "short name": path_body(name="x"),
    }
    for label, body in bad.items():
        r = ctx.post(hr, f"{API}/paths", body)
        assert r.status_code == 422, label
    assert (
        ctx.post(
            hr, f"{API}/paths", path_body(steps=[{"title": "Engineer", "skills": twelve}])
        ).status_code
        == 201
    )
    assert audit(ctx, "career.path_saved")[0].details["steps"] == 1


def test_creating_a_path_twice_is_409(ctx: Ctx, hr: Any) -> None:
    assert ctx.post(hr, f"{API}/paths", path_body()).status_code == 201
    r = ctx.post(hr, f"{API}/paths", path_body())
    assert r.status_code == 409 and r.json()["error"]["code"] == "path_exists"


def test_editing_a_path_keeps_step_ids_and_orders_by_list(ctx: Ctx, hr: Any) -> None:
    made = ctx.post(hr, f"{API}/paths", path_body()).json()
    first, second = (s["id"] for s in made["steps"])
    body = path_body()
    del body["key"]
    body["steps"] = [
        {"id": second, "title": "Senior Engineer", "skills": []},
        {"id": first, "title": "Engineer", "skills": []},
        {"title": "Staff Engineer", "skills": [{"skill_key": "cloud", "required_level": 4}]},
    ]
    r = ctx.put(hr, f"{API}/paths/eng-track", body)
    assert r.status_code == 200, r.text
    steps = r.json()["steps"]
    assert [(s["id"], s["position"]) for s in steps[:2]] == [(second, 1), (first, 2)]
    assert steps[2]["title"] == "Staff Engineer" and steps[2]["skills"][0]["weight"] == 1
    assert audit(ctx, "career.path_saved")[-1].details == {"created": False, "steps": 3}


def test_a_step_that_someone_targets_cannot_be_removed(ctx: Ctx, hr: Any) -> None:
    made = ctx.post(hr, f"{API}/paths", path_body()).json()
    first, second = (s["id"] for s in made["steps"])
    set_target(ctx, ctx.employee_id("employee"), second)
    body = path_body()
    del body["key"]
    body["steps"] = [{"id": first, "title": "Engineer", "skills": []}]
    r = ctx.put(hr, f"{API}/paths/eng-track", body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "step_in_use"
    assert len(hr.get(f"{API}/paths/eng-track").json()["steps"]) == 2


def test_a_step_of_another_path_is_rejected(ctx: Ctx, hr: Any) -> None:
    other = make_path(ctx, "other")
    ctx.post(hr, f"{API}/paths", path_body())
    body = path_body()
    del body["key"]
    body["steps"] = [{"id": other[0], "title": "Engineer", "skills": []}]
    assert ctx.put(hr, f"{API}/paths/eng-track", body).status_code == 422
    assert ctx.put(hr, f"{API}/paths/missing-path", body).status_code == 404


def test_inactive_paths_are_hidden_from_employees(ctx: Ctx, hr: Any, employee: Any) -> None:
    make_path(ctx, "old-track", active=False)
    assert employee.get(f"{API}/paths").json() == []
    assert employee.get(f"{API}/paths/old-track").status_code == 404
    assert [p["key"] for p in hr.get(f"{API}/paths").json()] == ["old-track"]
    assert hr.get(f"{API}/paths/old-track").status_code == 200


def test_employee_sets_own_target_only(ctx: Ctx, employee: Any, manager: Any) -> None:
    first, second = make_path(ctx)
    ayla, mert = ctx.employee_id("employee"), ctx.employee_id("manager")
    assert employee.get(f"{API}/me/target").json() == {"target": None}
    r = ctx.put(employee, f"{API}/me/target", {"step_id": second})
    assert r.status_code == 200 and r.json()["target"]["step_title"] == "Senior Engineer"
    # A target is always your own: a body that names someone else is refused.
    r = ctx.put(employee, f"{API}/me/target", {"step_id": first, "employee_id": mert})
    assert r.status_code == 422
    with ctx.db() as db:
        rows = {t.employee_id: t.step_id for t in db.execute(select(TaCareerTarget)).scalars()}
    assert rows == {ayla: second}  # nothing was written for the manager
    ctx.put(manager, f"{API}/me/target", {"step_id": first})
    assert employee.get(f"{API}/me/target").json()["target"]["step_id"] == second
    assert manager.get(f"{API}/me/target").json()["target"]["step_id"] == first
    assert [e.details for e in audit(ctx, "career.target_set")] == [
        {"step_id": second},
        {"step_id": first},
    ]


def test_the_learning_gap_screen_uses_the_saved_target(ctx: Ctx, employee: Any) -> None:
    """Acceptance 1: an employee sets a target step and learning uses it."""
    _, second = make_path(ctx)
    ayla = ctx.employee_id("employee")
    before = employee.get(f"{LEARNING}/employees/{ayla}/gaps").json()
    assert before["needs_target"] is True and before["items"] == []
    ctx.put(employee, f"{API}/me/target", {"step_id": second})
    after = employee.get(f"{LEARNING}/employees/{ayla}/gaps").json()
    assert after["needs_target"] is False and after["step"]["id"] == second
    assert {i["skill_key"] for i in after["items"]} == {"python", "sql", "cloud"}


def test_target_must_be_a_real_step_of_an_active_path(ctx: Ctx, employee: Any) -> None:
    (step,) = make_path(ctx, "old", [("Old step", [])], active=False)
    for step_id in (step, 99999):
        r = ctx.put(employee, f"{API}/me/target", {"step_id": step_id})
        assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_step"
    assert ctx.put(employee, f"{API}/me/target", {"step_id": 0}).status_code == 422


def test_clearing_the_target(ctx: Ctx, employee: Any) -> None:
    _, second = make_path(ctx)
    ctx.put(employee, f"{API}/me/target", {"step_id": second})
    r = employee.delete(f"{API}/me/target", headers=ctx.csrf(employee))
    assert r.status_code == 200 and r.json() == {"target": None}
    assert employee.get(f"{API}/me/target").json() == {"target": None}
    assert len(audit(ctx, "career.target_cleared")) == 1


def test_readiness_shows_the_percentage_and_the_missing_skills(ctx: Ctx, employee: Any) -> None:
    first, second = make_path(ctx)
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 4)  # meets both steps' python bar
    set_level(ctx, ayla, "sql", 2)  # meets step 1 (2), misses step 2 (3)
    set_level(ctx, ayla, "cloud", None)
    ctx.put(employee, f"{API}/me/target", {"step_id": second})
    body = employee.get(f"{API}/me/readiness").json()
    assert body["target_step_id"] == second
    by = {s["step_id"]: s for s in body["steps"]}
    assert by[first]["readiness_pct"] == 100.0 and by[first]["missing"] == []
    senior = by[second]
    # Step 2: python (3) met; sql (2) and cloud (1) not met: 3 of 6 weight.
    assert senior["readiness_pct"] == 50.0 and senior["is_target"] is True
    assert (senior["skills_met"], senior["skills_total"]) == (1, 3)
    assert [(m["skill_key"], m["required"], m["current"]) for m in senior["missing"]] == [
        ("sql", 3, 2),
        ("cloud", 3, 0),
    ]


# --- Internal openings and applications ---------------------------------------------------------


def test_internal_openings_hide_external_requisitions(ctx: Ctx, employee: Any) -> None:
    internal = make_requisition(ctx, title="Internal only", visibility="internal")
    both = make_requisition(ctx, title="Both", visibility="both")
    make_requisition(ctx, title="External", visibility="external")
    make_requisition(ctx, title="Closed internal", visibility="internal", status="closed")
    make_requisition(ctx, title="Draft internal", visibility="internal", status="draft")
    got = employee.get(f"{API}/openings").json()
    assert {o["id"] for o in got} == {internal, both}
    assert all(o["can_apply"] for o in got)


def test_openings_show_my_fit_per_required_skill(ctx: Ctx, employee: Any) -> None:
    set_level(ctx, ctx.employee_id("employee"), "python", 4)
    set_level(ctx, ctx.employee_id("employee"), "cloud", 2)
    make_requisition(ctx, skills=[("python", 4, 4, True), ("cloud", 3, 2, False)])
    (opening,) = employee.get(f"{API}/openings").json()
    fit = {s["skill_key"]: (s["min_level"], s["my_level"], s["met"]) for s in opening["skills"]}
    assert fit == {"python": (4, 4, True), "cloud": (3, 2, False)}
    assert (opening["skills_met"], opening["skills_total"]) == (1, 2)


def test_internal_apply_once(ctx: Ctx, employee: Any) -> None:
    req = make_requisition(ctx)
    r = ctx.post(employee, f"{API}/openings/{req}/apply", {"note": "I would like to move."})
    assert r.status_code == 201, r.text
    assert r.json()["stage"] == "applied" and r.json()["title"] == "Senior Engineer"
    again = ctx.post(employee, f"{API}/openings/{req}/apply", {})
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_applied"
    with ctx.db() as db:
        rows = list(
            db.execute(
                select(TaApplication).where(TaApplication.employee_id.is_not(None))
            ).scalars()
        )
    assert [(a.employee_id, a.candidate_id, a.stage) for a in rows] == [
        (ctx.employee_id("employee"), None, "applied")
    ]
    assert [e.target for e in audit(ctx, "internal.applied")] == [f"application:{rows[0].id}"]
    assert employee.get(f"{API}/openings").json()[0]["my_application_stage"] == "applied"


def test_a_repeated_idempotency_key_returns_the_same_application(ctx: Ctx, employee: Any) -> None:
    req = make_requisition(ctx)
    headers = {"Idempotency-Key": "apply-key-0001"}
    first = ctx.post(employee, f"{API}/openings/{req}/apply", {}, headers=headers)
    replay = ctx.post(employee, f"{API}/openings/{req}/apply", {}, headers=headers)
    assert (first.status_code, replay.status_code) == (201, 200)
    assert first.json()["id"] == replay.json()["id"]
    other = make_requisition(ctx, title="Another")
    wrong = ctx.post(employee, f"{API}/openings/{other}/apply", {}, headers=headers)
    assert wrong.status_code == 422


def test_applying_to_a_requisition_that_is_not_internal_is_404(ctx: Ctx, employee: Any) -> None:
    for kind in (
        {"visibility": "external"},
        {"visibility": "internal", "status": "closed"},
        {"visibility": "internal", "status": "pending"},
    ):
        req = make_requisition(ctx, **kind)
        assert ctx.post(employee, f"{API}/openings/{req}/apply", {}).status_code == 404
    assert ctx.post(employee, f"{API}/openings/99999/apply", {}).status_code == 404
    with ctx.db() as db:
        assert (
            db.execute(select(TaApplication).where(TaApplication.employee_id.is_not(None))).first()
            is None
        )


def test_hiring_manager_cannot_apply_to_own_requisition(ctx: Ctx, manager: Any) -> None:
    req = make_requisition(ctx, hiring_manager=ctx.employee_id("manager"))
    r = ctx.post(manager, f"{API}/openings/{req}/apply", {})
    assert r.status_code == 403
    assert len(denials(ctx, "hiring_manager")) == 1  # committed before the 403
    (opening,) = manager.get(f"{API}/openings").json()
    assert opening["can_apply"] is False and "hiring manager" in opening["blocked_reason"]


def test_my_applications_are_private_to_me(ctx: Ctx, employee: Any, manager: Any) -> None:
    req = make_requisition(ctx)
    ctx.post(employee, f"{API}/openings/{req}/apply", {})
    mine = employee.get(f"{API}/me/applications").json()
    assert [(a["requisition_id"], a["stage"]) for a in mine] == [(req, "applied")]
    assert manager.get(f"{API}/me/applications").json() == []


def _applied(ctx: Ctx, employee: Any, **req_args: Any) -> tuple[int, int]:
    req = make_requisition(ctx, **req_args)
    app_id = ctx.post(employee, f"{API}/openings/{req}/apply", {}).json()["id"]
    return req, app_id


def _move(ctx: Ctx, hr: Any, app_id: int, *stages: str) -> None:
    for stage in stages:
        r = ctx.post(hr, f"{RECRUITING}/applications/{app_id}/stage", {"stage": stage})
        assert r.status_code == 200, r.text


def _sync(ctx: Ctx) -> Any:
    """Run the internal mobility scan as HR would (the worker runs the same scan hourly)."""
    r = ctx.post(ctx.as_role("hr_admin"), f"{API}/internal/sync", {})
    assert r.status_code == 200, r.text
    return r.json()


def _outbox_size(ctx: Ctx) -> int:
    from sqlalchemy import func

    from app.platform.notifications.models import NtfOutboxEvent

    with ctx.db() as db:
        return int(db.execute(select(func.count()).select_from(NtfOutboxEvent)).scalar_one())


def test_reading_openings_and_my_applications_never_runs_the_scan(
    ctx: Ctx, employee: Any, hr: Any
) -> None:
    """GET is a pure read: the scan (and its notifications) belongs to the worker and to
    HR's sync, not to whoever happens to open the page."""
    _, app_id = _applied(ctx, employee)
    _move(ctx, hr, app_id, "screening", "interview")
    before = _outbox_size(ctx)
    for path in ("/me/applications", "/openings", "/me/applications"):
        assert employee.get(f"{API}{path}").status_code == 200
    assert _outbox_size(ctx) == before
    assert events(ctx, "internal.stage_changed") == []
    first = _sync(ctx)
    assert first["handled"] == 2 and first["applicant_notices"] == 2
    assert len(events(ctx, "internal.stage_changed")) == 2


def test_manager_not_notified_before_interview_stage(ctx: Ctx, employee: Any, hr: Any) -> None:
    _, app_id = _applied(ctx, employee)
    _move(ctx, hr, app_id, "screening")
    _sync(ctx)
    ctx.relay()
    assert notices(ctx, "manager", "A report reached an internal interview") == []
    assert [n.title for n in notices(ctx, "employee")] == ["Your internal application moved"]


def test_manager_notified_at_interview_stage(ctx: Ctx, employee: Any, hr: Any) -> None:
    _, app_id = _applied(ctx, employee)
    _move(ctx, hr, app_id, "screening", "interview")
    _sync(ctx)
    ctx.relay()
    (note,) = notices(ctx, "manager", "A report reached an internal interview")
    assert "Ayla Demir" in note.body and "Senior Engineer" in note.body
    assert len(notices(ctx, "employee")) == 2  # one per stage change
    _sync(ctx)  # a second scan adds nothing
    ctx.relay()
    assert len(notices(ctx, "manager", "A report reached an internal interview")) == 1
    assert len(notices(ctx, "employee")) == 2


def test_the_applicant_hears_about_every_stage_change(ctx: Ctx, employee: Any, hr: Any) -> None:
    _, app_id = _applied(ctx, employee)
    _move(ctx, hr, app_id, "screening")
    r = ctx.post(
        hr,
        f"{RECRUITING}/applications/{app_id}/stage",
        {"stage": "rejected", "reason": "Another colleague fits the role better."},
    )
    assert r.status_code == 200, r.text
    mine = employee.get(f"{API}/me/applications").json()
    assert (mine[0]["stage"], mine[0]["stage_text"]) == ("rejected", "closed without an offer")
    _sync(ctx)
    ctx.relay()
    bodies = [n.body for n in notices(ctx, "employee")]
    assert len(bodies) == 2 and "screening stage" in bodies[0] and "closed without" in bodies[1]
    # The reason HR wrote stays in recruiting: it is not copied into the notice.
    assert not any("colleague fits" in b for b in bodies)


def _hire(ctx: Ctx, hr: Any, hr_admin: Any, app_id: int) -> None:
    _move(ctx, hr, app_id, "screening", "interview", "offer")
    start = (ctx.clock.now() + timedelta(days=14)).date().isoformat()
    r = ctx.post(
        hr_admin,
        f"{RECRUITING}/applications/{app_id}/decision",
        {"outcome": "hire", "reason": "Strong interviews.", "start_date": start},
    )
    assert r.status_code == 200, r.text


def test_internal_hire_emits_employee_moved_once(
    ctx: Ctx, employee: Any, hr: Any, hr_admin: Any
) -> None:
    _, app_id = _applied(ctx, employee, title="Account Executive")
    _hire(ctx, hr, hr_admin, app_id)
    assert events(ctx, "employee.moved") == []  # nothing is sent until the scan runs
    assert ctx.post(hr_admin, f"{API}/internal/sync", {}).json()["moves"] == 1
    ctx.post(hr_admin, f"{API}/internal/sync", {})
    employee.get(f"{API}/me/applications")  # reading adds nothing either
    (moved,) = events(ctx, "employee.moved")
    data = moved.payload["data"]
    assert data["employee_id"] == ctx.employee_id("employee")
    assert data["application_id"] == app_id and data["kind"] == "lateral"
    assert data["to_department_id"] is not None and data["moved_on"] == "2026-11-24"
    assert moved.payload["recipients"] == []
    assert not {"name", "first_name", "email"} & set(data)  # ids, dates and codes only
    assert events(ctx, "employee.promoted") == []


def test_a_move_to_a_later_career_step_is_a_promotion(
    ctx: Ctx, employee: Any, hr: Any, hr_admin: Any
) -> None:
    make_path(ctx)  # Engineer -> Senior Engineer
    with ctx.db() as db, db.begin():
        db.execute(
            update(HrEmployee)
            .where(HrEmployee.id == ctx.employee_id("employee"))
            .values(job_title="Engineer")
        )
    _, app_id = _applied(ctx, employee, title="Senior Engineer")
    _hire(ctx, hr, hr_admin, app_id)
    ctx.post(hr_admin, f"{API}/internal/sync", {})
    (moved,) = events(ctx, "employee.moved")
    assert moved.payload["data"]["kind"] == "promotion"
    assert len(events(ctx, "employee.promoted")) == 1
    with ctx.db() as db:
        out = SqlCareerFacts(db).movements(
            since=ctx.clock.now().date() - timedelta(days=1), until=ctx.clock.now().date()
        )
    assert [(m.employee_id, m.kind, m.source_ref) for m in out] == [
        (ctx.employee_id("employee"), "promotion", f"application:{app_id}")
    ]
    assert out[0].to_department_id is not None


def test_only_hr_can_run_the_internal_scan(ctx: Ctx, employee: Any, manager: Any) -> None:
    for client in (employee, manager):
        assert ctx.post(client, f"{API}/internal/sync", {}).status_code == 403


# --- High potential: suggestions ----------------------------------------------------------------


def _rate(ctx: Ctx, ratings: dict[int, tuple[int, float | None]]) -> Any:
    facts = install_fakes(ctx)
    facts.ratings.update(ratings)
    return facts


def test_manager_sees_suggestions_for_reports_only(ctx: Ctx, manager: Any, hr: Any) -> None:
    ayla = ctx.employee_id("employee")
    (stranger,) = strangers(ctx, 1)
    _rate(ctx, {ayla: (5, 95.0), stranger: (5, 95.0)})
    mine = manager.get(f"{API}/potential/suggestions").json()
    assert [i["employee_id"] for i in mine["items"]] == [ayla]
    assert "advice" in mine["advice"].lower()
    everyone = {i["employee_id"] for i in hr.get(f"{API}/potential/suggestions").json()["items"]}
    assert {ayla, stranger} <= everyone


def test_suggestion_list_shows_all_three_criteria_with_values(ctx: Ctx, manager: Any) -> None:
    """Acceptance 2."""
    ayla = ctx.employee_id("employee")
    _rate(ctx, {ayla: (4, 82.0)})
    (item,) = manager.get(f"{API}/potential/suggestions").json()["items"]
    crit = {c["key"]: c for c in item["criteria"]}
    assert list(crit) == ["rating", "goals", "growth"]
    assert (crit["rating"]["met"], crit["rating"]["value"]) == (True, "4 of 5")
    assert (crit["goals"]["met"], crit["goals"]["value"]) == (True, "82%")
    assert crit["growth"]["met"] is False and crit["growth"]["has_data"] is False
    assert crit["growth"]["value"] == "No data"
    assert all(c["rule"] and c["detail"] for c in crit.values())
    assert (item["met_count"], item["suggested"], item["nomination_status"]) == (2, True, None)
    assert item["name"] == "Ayla Demir" and item["job_title"]


def test_people_below_the_bar_are_hidden_unless_asked_for(ctx: Ctx, manager: Any) -> None:
    ayla = ctx.employee_id("employee")
    _rate(ctx, {ayla: (3, 40.0)})
    assert manager.get(f"{API}/potential/suggestions").json()["items"] == []
    shown = manager.get(f"{API}/potential/suggestions", params={"only_suggested": "false"}).json()
    mine = [i for i in shown["items"] if i["employee_id"] == ayla]
    assert [(i["suggested"], i["met_count"]) for i in mine] == [(False, 0)]
    assert all(i["suggested"] is False for i in shown["items"])


def test_passed_courses_and_readiness_meet_the_growth_criterion(ctx: Ctx, manager: Any) -> None:
    ayla = ctx.employee_id("employee")
    facts = _rate(ctx, {ayla: (5, 90.0)})
    facts.passed[ayla] = 2
    (item,) = manager.get(f"{API}/potential/suggestions").json()["items"]
    assert (
        item["criteria"][2]["met"] is True and "2 courses passed" in item["criteria"][2]["detail"]
    )
    facts.passed.clear()
    _, step = make_path(ctx)
    set_target(ctx, ayla, step)
    for skill, level in (("python", 5), ("sql", 4), ("cloud", 4)):
        set_level(ctx, ayla, skill, level)
    (item,) = manager.get(f"{API}/potential/suggestions").json()["items"]
    growth = item["criteria"][2]
    assert growth["met"] is True and "100% ready" in growth["value"]


def test_nobody_is_suggested_to_themselves_and_leavers_are_left_out(ctx: Ctx, hr: Any) -> None:
    me = ctx.employee_id("hr_specialist")
    (gone,) = strangers(ctx, 1)
    _rate(ctx, {me: (5, 99.0), gone: (5, 99.0)})
    terminate(ctx, gone)
    ids = {i["employee_id"] for i in hr.get(f"{API}/potential/suggestions").json()["items"]}
    assert me not in ids and gone not in ids


def test_the_suggestion_list_can_be_narrowed_to_a_department(ctx: Ctx, hr: Any) -> None:
    a, b = strangers(ctx, 40)[0], strangers(ctx, 40)[-1]
    with ctx.db() as db:
        dept = {e: db.get(HrEmployee, e).department_id for e in (a, b)}
    _rate(ctx, {a: (5, 95.0), b: (5, 95.0)})
    got = hr.get(f"{API}/potential/suggestions", params={"department_id": dept[a]}).json()
    ids = {i["employee_id"] for i in got["items"]}
    assert a in ids and (b in ids) == (dept[a] == dept[b])


# --- High potential: nominations ----------------------------------------------------------------

REASON = "Leads the team through hard releases and teaches others."
NOTE = "Confirmed after reading the reasons with the line manager."


def nominate(ctx: Ctx, client: Any, employee_id: int, reason: str = REASON) -> Any:
    return ctx.post(
        client, f"{API}/potential/nominations", {"employee_id": employee_id, "reason": reason}
    )


def decide(
    ctx: Ctx, client: Any, nomination_id: int, decision: str = "confirmed", note: str = NOTE
) -> Any:
    return ctx.post(
        client,
        f"{API}/potential/nominations/{nomination_id}/decide",
        {"decision": decision, "note": note},
    )


def test_manager_nominates_a_report_and_hr_confirms(
    ctx: Ctx, manager: Any, hr: Any, hr_admin: Any
) -> None:
    """Acceptance 3: the flag counts only after HR confirms; the nominator cannot confirm."""
    ayla = ctx.employee_id("employee")
    _rate(ctx, {ayla: (5, 90.0)})
    r = nominate(ctx, manager, ayla)
    assert r.status_code == 201, r.text
    made = r.json()
    assert made["status"] == "nominated" and made["employee_name"] == "Ayla Demir"
    assert made["nominated_by_name"] == "Mert Kaya" and made["met_count"] == 2
    assert made["can_decide"] is False and made["can_withdraw"] is True
    listed = manager.get(f"{API}/potential/suggestions").json()["items"][0]
    assert listed["nomination_status"] == "nominated"  # waiting, not yet a flag
    assert decide(ctx, manager, made["id"]).status_code == 403  # no career:manage
    seen = hr_admin.get(f"{API}/potential/nominations").json()[0]
    assert seen["can_decide"] is True
    done = decide(ctx, hr_admin, made["id"])
    assert done.status_code == 200, done.text
    assert done.json()["status"] == "confirmed" and done.json()["decided_by_name"] == "Deniz Arslan"
    assert (
        manager.get(f"{API}/potential/suggestions").json()["items"][0]["nomination_status"]
        == "confirmed"
    )
    ctx.relay()
    (note,) = notices(ctx, "manager", "Your nomination was decided")
    assert "confirmed" in note.body


def test_nominator_cannot_decide_own_nomination(ctx: Ctx, hr: Any, hr_admin: Any) -> None:
    (person,) = strangers(ctx, 1)
    made = nominate(ctx, hr, person).json()
    r = decide(ctx, hr, made["id"])
    assert r.status_code == 403
    assert len(denials(ctx, "self_review")) == 1  # committed before the 403
    assert hr.get(f"{API}/potential/nominations").json()[0]["status"] == "nominated"
    assert decide(ctx, hr_admin, made["id"]).status_code == 200


def test_nominee_cannot_decide_their_own_nomination(ctx: Ctx, hr: Any, hr_admin: Any) -> None:
    made = nominate(ctx, hr_admin, ctx.employee_id("hr_specialist")).json()
    r = decide(ctx, hr, made["id"])
    assert r.status_code == 403 and len(denials(ctx, "self_approval")) == 1
    assert hr_admin.get(f"{API}/potential/nominations").json()[0]["status"] == "nominated"


@pytest.mark.parametrize("who", ["manager", "hr", "hr_admin"])
def test_nobody_can_flag_themselves(
    ctx: Ctx, who: str, manager: Any, hr: Any, hr_admin: Any
) -> None:
    client = {"manager": manager, "hr": hr, "hr_admin": hr_admin}[who]
    role = {"manager": "manager", "hr": "hr_specialist", "hr_admin": "hr_admin"}[who]
    r = nominate(ctx, client, ctx.employee_id(role))
    assert r.status_code == 403
    assert len(denials(ctx, "self_nomination")) == 1
    assert client.get(f"{API}/potential/nominations").json() == []


def test_manager_cannot_nominate_outside_the_reporting_line(ctx: Ctx, manager: Any) -> None:
    (stranger,) = strangers(ctx, 1)
    r = nominate(ctx, manager, stranger)
    assert r.status_code == 403
    (denial,) = denials(ctx, "out_of_scope")
    assert denial.target == f"employee:{stranger}"
    assert manager.get(f"{API}/potential/nominations").json() == []


def test_nomination_needs_a_reason_and_an_active_employee(ctx: Ctx, hr: Any, manager: Any) -> None:
    (person, gone) = strangers(ctx, 2)
    for reason in ("short", " " * 30, "x" * 501):
        assert nominate(ctx, hr, person, reason).status_code == 422, reason
    terminate(ctx, gone)
    r = nominate(ctx, hr, gone)
    assert r.status_code == 422 and r.json()["error"]["code"] == "unknown_employee"
    assert nominate(ctx, hr, 99999).status_code == 404
    assert hr.get(f"{API}/potential/nominations").json() == []


def test_one_open_nomination_per_person(ctx: Ctx, hr: Any, hr_admin: Any) -> None:
    (person,) = strangers(ctx, 1)
    first = nominate(ctx, hr, person).json()
    again = nominate(ctx, hr_admin, person)
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_nominated"
    decide(ctx, hr_admin, first["id"], "declined")
    assert nominate(ctx, hr, person).status_code == 201  # a declined one frees the slot


def test_a_decision_needs_a_written_reason_and_happens_once(
    ctx: Ctx, hr: Any, hr_admin: Any
) -> None:
    (person,) = strangers(ctx, 1)
    nid = nominate(ctx, hr, person).json()["id"]
    assert decide(ctx, hr_admin, nid, note="too short").status_code == 422
    assert decide(ctx, hr_admin, nid, note=" " * 20).status_code == 422
    bad = ctx.post(
        hr_admin, f"{API}/potential/nominations/{nid}/decide", {"decision": "maybe", "note": NOTE}
    )
    assert bad.status_code == 422
    assert decide(ctx, hr_admin, nid, "declined").status_code == 200
    again = decide(ctx, hr_admin, nid, "confirmed")
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_decided"
    assert decide(ctx, hr_admin, 99999).status_code == 404


def test_withdrawing_a_nomination(ctx: Ctx, manager: Any, hr: Any) -> None:
    ayla = ctx.employee_id("employee")
    nid = nominate(ctx, manager, ayla).json()["id"]
    r = ctx.post(manager, f"{API}/potential/nominations/{nid}/withdraw")
    assert r.status_code == 200 and r.json()["status"] == "withdrawn"
    assert ctx.post(manager, f"{API}/potential/nominations/{nid}/withdraw").status_code == 409
    assert len(audit(ctx, "potential.withdrawn")) == 1
    # Someone else's nomination: a manager cannot withdraw it, HR can.
    (person,) = strangers(ctx, 1)
    other = nominate(ctx, hr, person).json()["id"]
    assert ctx.post(manager, f"{API}/potential/nominations/{other}/withdraw").status_code == 403
    assert len(denials(ctx, "not_nominator")) == 1
    assert ctx.post(hr, f"{API}/potential/nominations/{other}/withdraw").status_code == 200


def test_hr_can_withdraw_a_confirmed_flag_but_a_manager_cannot(
    ctx: Ctx, manager: Any, hr: Any, hr_admin: Any
) -> None:
    ayla = ctx.employee_id("employee")
    nid = nominate(ctx, manager, ayla).json()["id"]
    decide(ctx, hr_admin, nid)
    assert ctx.post(manager, f"{API}/potential/nominations/{nid}/withdraw").status_code == 409
    assert ctx.post(hr, f"{API}/potential/nominations/{nid}/withdraw").status_code == 200


def test_manager_lists_nominations_of_reports_only(ctx: Ctx, manager: Any, hr: Any) -> None:
    ayla = ctx.employee_id("employee")
    (stranger,) = strangers(ctx, 1)
    nominate(ctx, manager, ayla)
    nominate(ctx, hr, stranger)
    assert [n["employee_id"] for n in manager.get(f"{API}/potential/nominations").json()] == [ayla]
    assert {n["employee_id"] for n in hr.get(f"{API}/potential/nominations").json()} == {
        ayla,
        stranger,
    }
    only = hr.get(f"{API}/potential/nominations", params={"status": "confirmed"}).json()
    assert only == []


def test_the_rule_snapshot_keeps_the_reason_readable_later(ctx: Ctx, manager: Any) -> None:
    ayla = ctx.employee_id("employee")
    facts = _rate(ctx, {ayla: (5, 90.0)})
    nominate(ctx, manager, ayla)
    facts.ratings[ayla] = (1, 10.0)  # the facts change after the nomination
    (seen,) = manager.get(f"{API}/potential/nominations").json()
    crit = {c["key"]: c for c in seen["criteria"]}
    assert crit["rating"]["value"] == "5 of 5" and crit["goals"]["value"] == "90%"
    assert seen["met_count"] == 2


def test_audit_holds_ids_and_codes_but_no_ratings_or_reason_text(
    ctx: Ctx, manager: Any, hr_admin: Any
) -> None:
    ayla = ctx.employee_id("employee")
    _rate(ctx, {ayla: (5, 90.0)})
    nid = nominate(ctx, manager, ayla).json()["id"]
    decide(ctx, hr_admin, nid)
    for event in ("potential.nominated", "potential.decided"):
        (row,) = audit(ctx, event)
        blob = f"{row.target} {row.details}"
        assert REASON not in blob and NOTE not in blob
        assert "rating" not in blob.lower() and "90" not in blob
        assert "reason" not in row.details and "note" not in row.details
    assert audit(ctx, "potential.nominated")[0].details == {"nomination_id": nid}
    assert audit(ctx, "potential.decided")[0].details == {
        "employee_id": ayla,
        "decision": "confirmed",
    }


# --- What an employee never gets ----------------------------------------------------------------

LOCKED_GETS = [
    "/potential/suggestions",
    "/potential/nominations",
    "/succession/positions",
    "/succession/critical",
    "/succession/plans",
    "/succession/plans/1",
]


@pytest.mark.parametrize("path", LOCKED_GETS)
def test_employee_gets_403_on_potential_and_succession(ctx: Ctx, employee: Any, path: str) -> None:
    assert employee.get(f"{API}{path}").status_code == 403


def test_employee_gets_403_on_every_potential_and_succession_write(ctx: Ctx, employee: Any) -> None:
    writes = [
        ("post", "/potential/nominations", {"employee_id": 1, "reason": REASON}),
        ("post", "/potential/nominations/1/decide", {"decision": "confirmed", "note": NOTE}),
        ("post", "/potential/nominations/1/withdraw", None),
        ("put", "/succession/critical/1", {"reason": "Cannot be left empty for long."}),
        ("post", "/succession/plans", {"position_id": 1}),
        ("put", "/succession/plans/1", {}),
        ("put", "/succession/plans/1/successors", {"successors": []}),
    ]
    for method, path, body in writes:
        r = getattr(ctx, "post" if method == "post" else "put")(employee, f"{API}{path}", body)
        assert r.status_code == 403, (method, path)
    r = employee.delete(f"{API}/succession/critical/1", headers=ctx.csrf(employee))
    assert r.status_code == 403


def test_a_manager_has_no_succession_routes(ctx: Ctx, manager: Any) -> None:
    for path in ("/succession/positions", "/succession/critical", "/succession/plans"):
        assert manager.get(f"{API}{path}").status_code == 403
    assert ctx.post(manager, f"{API}/succession/plans", {"position_id": 1}).status_code == 403
    assert manager.get(f"{API}/potential/suggestions").status_code == 200


def test_employees_never_receive_potential_or_succession_data(
    ctx: Ctx, employee: Any, manager: Any, hr_admin: Any
) -> None:
    """Acceptance 4: not from any route, even after Ayla is confirmed and named as successor."""
    from tests.talent.test_career_succession_api import make_plan

    ayla = ctx.employee_id("employee")
    _rate(ctx, {ayla: (5, 95.0)})
    nid = nominate(ctx, manager, ayla).json()["id"]
    assert decide(ctx, hr_admin, nid).status_code == 200
    make_plan(ctx, hr_admin, successors=[ayla])
    _, second = make_path(ctx)
    ctx.put(employee, f"{API}/me/target", {"step_id": second})
    make_requisition(ctx)
    pages = [
        employee.get(f"{API}/paths").text,
        employee.get(f"{API}/me/target").text,
        employee.get(f"{API}/me/readiness").text,
        employee.get(f"{API}/me/applications").text,
        employee.get(f"{API}/openings").text,
        employee.get(f"{LEARNING}/employees/{ayla}/gaps").text,
        employee.get(f"{LEARNING}/employees/{ayla}/recommendations").text,
    ]
    notes = employee.get("/api/v1/notifications")
    pages.append(notes.text)
    blob = "\n".join(pages).lower()
    for word in (
        "nomination",
        "potential",
        "succession",
        "successor",
        "incumbent",
        "high_potential",
    ):
        assert word not in blob, word
    assert REASON not in blob and NOTE.lower() not in blob
    ctx.relay()
    assert "nomination" not in employee.get("/api/v1/notifications").text.lower()


def test_auditor_and_system_admin_have_no_career_access(ctx: Ctx) -> None:
    for role in ("system_admin", "auditor"):
        c = ctx.as_role(role)
        assert c.get(f"{API}/paths").status_code == 403
        assert c.get(f"{API}/openings").status_code == 403
        assert c.get(f"{API}/me/target").status_code == 403
