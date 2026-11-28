"""Module 2 learning and development (PDF 2.2.4): API, policy, Module 4 contract.

Each test starts without seeded enrolments, assessments and certifications, so the
demo data cannot change a result. Employees: Ayla (employee), Mert (her manager), Selin
(HR specialist), Deniz (HR admin). The frozen clock is 24 Nov 2026.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import delete, func, select

from app.modules.experience import reference_data as ref
from app.modules.talent.adapters import SqlSkillsDirectory
from app.modules.talent.career.models import (
    TaCareerPath,
    TaCareerStep,
    TaCareerStepSkill,
    TaCareerTarget,
)
from app.modules.talent.learning.adapters import SqlLearningFacts
from app.modules.talent.learning.models import (
    TaCertificationReminder,
    TaCompetencyAssessment,
    TaEmployeeCertification,
    TaEnrolment,
)
from app.modules.talent.learning.repository import LearningRepository
from app.modules.talent.learning.service import certification_expiry_scan
from app.modules.talent.models import TaEmployeeSkill
from app.platform.audit.models import AuditEventRow
from app.platform.identity.accounts import AccountDirectory
from app.platform.notifications.models import NtfOutboxEvent
from app.platform.notifications.service import EventPublisher
from tests.conftest import Ctx

API = "/api/v1/talent/learning"
M4 = "/api/v1/decision"


@pytest.fixture(autouse=True)
def clean_slate(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        for model in (
            TaCertificationReminder,
            TaEmployeeCertification,
            TaEnrolment,
            TaCompetencyAssessment,
        ):
            db.execute(delete(model))


# --- helpers ----------------------------------------------------------------------------


def set_level(ctx: Ctx, employee_id: int, skill: str, level: int | None) -> None:
    with ctx.db() as db, db.begin():
        db.execute(
            delete(TaEmployeeSkill).where(
                TaEmployeeSkill.employee_id == employee_id, TaEmployeeSkill.skill_key == skill
            )
        )
        if level is not None:
            db.add(TaEmployeeSkill(employee_id=employee_id, skill_key=skill, level=level))


def level_of(ctx: Ctx, employee_id: int, skill: str) -> int | None:
    with ctx.db() as db:
        return SqlSkillsDirectory(db).profile(employee_id).get(skill)


def make_step(
    ctx: Ctx, requirements: list[tuple[str, int, int]], title: str = "Senior analyst"
) -> int:
    """A career path with one step. ``requirements``: (skill, required level, weight)."""
    with ctx.db() as db, db.begin():
        db.add(TaCareerPath(key="analytics", name="Analytics track"))
        step = TaCareerStep(path_key="analytics", position=1, title=title)
        db.add(step)
        db.flush()
        for skill, level, weight in requirements:
            db.add(
                TaCareerStepSkill(
                    step_id=step.id, skill_key=skill, required_level=level, weight=weight
                )
            )
        return step.id


def set_target(ctx: Ctx, employee_id: int, step_id: int) -> None:
    with ctx.db() as db, db.begin():
        db.add(TaCareerTarget(employee_id=employee_id, step_id=step_id, set_at=ctx.clock.now()))


def new_course(ctx: Ctx, hr: Any, key: str, **over: Any) -> dict[str, Any]:
    body = {
        "key": key,
        "title": f"Course {key}",
        "skill_key": "python",
        "target_level": 4,
        "hours": 10,
        **over,
    }
    r = ctx.post(hr, f"{API}/courses", body)
    assert r.status_code == 201, r.text
    return r.json()


def new_cert_type(ctx: Ctx, hr: Any, key: str = "py-cert", **over: Any) -> dict[str, Any]:
    body = {
        "key": key,
        "name": "Python practitioner",
        "skill_key": "python",
        "grants_level": 4,
        "validity_months": 12,
        **over,
    }
    r = ctx.post(hr, f"{API}/certification-types", body)
    assert r.status_code == 201, r.text
    return r.json()


def record_cert(ctx: Ctx, hr: Any, employee_id: int, **over: Any) -> Any:
    today = ctx.clock.now().date()
    body = {
        "employee_id": employee_id,
        "type_key": "py-cert",
        "issued_on": (today - timedelta(days=30)).isoformat(),
        **over,
    }
    return ctx.post(hr, f"{API}/certifications", body)


def audit_rows(ctx: Ctx, event: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(select(AuditEventRow).where(AuditEventRow.event_type == event)).scalars()
        )


def outbox(ctx: Ctx, event_type: str) -> list[dict[str, Any]]:
    with ctx.db() as db:
        rows = db.execute(
            select(NtfOutboxEvent).where(NtfOutboxEvent.event_type == event_type)
        ).scalars()
        return [r.payload for r in rows]


def denied_reasons(ctx: Ctx) -> list[str]:
    return [r.details.get("reason", "") for r in audit_rows(ctx, "access.denied")]


# --- Module 4 contract ----------------------------------------------------------------


def test_skills_directory_contract_unchanged(ctx: Ctx) -> None:
    """Module 4 sees the seeded skills, courses and levels exactly as before."""
    with ctx.db() as db:
        directory = SqlSkillsDirectory(db)
        assert {(s.key, s.name, s.category) for s in directory.skills()} == set(ref.SKILLS)
        courses = directory.courses()
        assert [c.title for c in courses] == sorted(c.title for c in courses)
        assert {(c.key, c.title, c.skill_key, c.target_level, c.hours) for c in courses} == {
            (k, t, s, lvl, h) for k, t, s, lvl, h in ref.COURSES
        }
        ayla = ctx.employee_id("employee")
        stored = {
            r.skill_key: r.level
            for r in db.execute(
                select(TaEmployeeSkill).where(TaEmployeeSkill.employee_id == ayla)
            ).scalars()
        }
        assert directory.profile(ayla) == stored
        assert directory.profiles([ayla, 10**9]) == {ayla: stored}


def test_inactive_course_hidden_from_skills_directory(ctx: Ctx, hr: Any, employee: Any) -> None:
    new_course(ctx, hr, "tmp-201", title="Temporary course")
    with ctx.db() as db:
        assert "tmp-201" in {c.key for c in SqlSkillsDirectory(db).courses()}
    r = ctx.put(
        hr,
        f"{API}/courses/tmp-201",
        {
            "title": "Temporary course",
            "skill_key": "python",
            "target_level": 4,
            "hours": 10,
            "active": False,
        },
    )
    assert r.status_code == 200 and r.json()["active"] is False
    with ctx.db() as db:
        assert "tmp-201" not in {c.key for c in SqlSkillsDirectory(db).courses()}
    assert "tmp-201" not in {c["key"] for c in employee.get(f"{API}/courses").json()}
    assert "tmp-201" in {c["key"] for c in hr.get(f"{API}/courses").json()}


def test_manager_assessment_visible_to_module4_analysis(
    ctx: Ctx, manager: Any, employee: Any
) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 2)
    r = ctx.post(
        manager,
        f"{API}/assessments",
        {
            "employee_id": ayla,
            "skill_key": "python",
            "level": 5,
            "source": "manager",
            "note": "Led the migration.",
        },
    )
    assert r.status_code == 201, r.text
    assert r.json()["current_level"] == 5 and r.json()["changed"] is True
    assert level_of(ctx, ayla, "python") == 5
    mine = {s["skill_key"]: s["level"] for s in employee.get(f"{M4}/me/skills").json()}
    assert mine["python"] == 5  # Module 4 reads the new level in the next request
    assert outbox(ctx, "skill.level_changed")[-1]["data"] == {
        "employee_id": ayla,
        "skill_key": "python",
        "from_level": 2,
        "to_level": 5,
        "source": "manager",
    }


def test_self_assessment_never_changes_current_level(ctx: Ctx, employee: Any) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 2)
    r = ctx.post(
        employee, f"{API}/assessments", {"skill_key": "python", "level": 5, "source": "self"}
    )
    assert r.status_code == 201
    body = r.json()
    assert (body["current_level"], body["self_level"], body["changed"]) == (2, 5, False)
    assert level_of(ctx, ayla, "python") == 2
    row = next(
        s
        for s in employee.get(f"{API}/employees/{ayla}/skills").json()
        if s["skill_key"] == "python"
    )
    assert (row["current_level"], row["self_level"]) == (2, 5)
    assert not outbox(ctx, "skill.level_changed")
    # A self assessment of a skill without a current level creates no current level.
    set_level(ctx, ayla, "sql", None)
    ctx.post(employee, f"{API}/assessments", {"skill_key": "sql", "level": 4, "source": "self"})
    assert level_of(ctx, ayla, "sql") is None


# --- Assessment rules -----------------------------------------------------------------


def test_employee_cannot_assess_peer(ctx: Ctx, employee: Any) -> None:
    mert = ctx.employee_id("manager")
    r = ctx.post(
        employee,
        f"{API}/assessments",
        {"employee_id": mert, "skill_key": "python", "level": 3, "source": "self"},
    )
    assert r.status_code == 403
    r = ctx.post(
        employee,
        f"{API}/assessments",
        {"employee_id": mert, "skill_key": "python", "level": 3, "source": "manager"},
    )
    assert r.status_code == 403
    reasons = denied_reasons(ctx)
    assert "not_self" in reasons and "missing_team_permission" in reasons


def test_manager_assessment_needs_a_report(ctx: Ctx, manager: Any) -> None:
    mert, selin = ctx.employee_id("manager"), ctx.employee_id("hr_specialist")
    body = {"skill_key": "python", "level": 3, "source": "manager"}
    assert ctx.post(manager, f"{API}/assessments", {**body, "employee_id": mert}).status_code == 403
    assert (
        ctx.post(manager, f"{API}/assessments", {**body, "employee_id": selin}).status_code == 403
    )
    assert {"self_manager_assessment", "out_of_scope"} <= set(denied_reasons(ctx))


def test_hr_can_assess_any_employee_but_not_self_as_manager(ctx: Ctx, hr: Any) -> None:
    ayla, selin = ctx.employee_id("employee"), ctx.employee_id("hr_specialist")
    body = {"skill_key": "python", "level": 3, "source": "manager"}
    assert ctx.post(hr, f"{API}/assessments", {**body, "employee_id": ayla}).status_code == 201
    assert ctx.post(hr, f"{API}/assessments", {**body, "employee_id": selin}).status_code == 403


def test_assessment_validation(ctx: Ctx, employee: Any) -> None:
    def post(**over: Any) -> Any:
        return ctx.post(
            employee,
            f"{API}/assessments",
            {"skill_key": "python", "level": 3, "source": "self", **over},
        )

    assert post(level=0).status_code == 422
    assert post(level=6).status_code == 422
    assert post(source="course").status_code == 422
    assert post(note="x" * 501).status_code == 422
    assert post(skill_key="no-such-skill").status_code == 404
    assert post(employee_id=10**9).status_code == 403  # not self


def test_assessment_history_names_the_assessor(ctx: Ctx, manager: Any, employee: Any) -> None:
    ayla = ctx.employee_id("employee")
    ctx.post(
        manager,
        f"{API}/assessments",
        {"employee_id": ayla, "skill_key": "python", "level": 4, "source": "manager"},
    )
    ctx.post(employee, f"{API}/assessments", {"skill_key": "python", "level": 5, "source": "self"})
    rows = employee.get(f"{API}/employees/{ayla}/assessments").json()
    assert [(r["source"], r["assessor_name"]) for r in rows] == [
        ("self", "Ayla Demir"),
        ("manager", "Mert Kaya"),
    ]


def test_peer_cannot_read_skills_404(ctx: Ctx, employee: Any, manager: Any, hr: Any) -> None:
    ayla, selin = ctx.employee_id("employee"), ctx.employee_id("hr_specialist")
    for path in ("skills", "assessments", "gaps", "recommendations"):
        assert employee.get(f"{API}/employees/{selin}/{path}").status_code == 404, path
        assert manager.get(f"{API}/employees/{selin}/{path}").status_code == 404, path
    assert employee.get(f"{API}/enrolments", params={"employee_id": selin}).status_code == 404
    assert "out_of_scope" in denied_reasons(ctx)
    # In scope: own record, the manager line and HR.
    assert employee.get(f"{API}/employees/{ayla}/skills").status_code == 200
    assert manager.get(f"{API}/employees/{ayla}/skills").status_code == 200
    assert hr.get(f"{API}/employees/{ayla}/skills").status_code == 200
    assert hr.get(f"{API}/employees/{10**9}/skills").status_code == 404


# --- Catalogue ---------------------------------------------------------------------------


def test_only_hr_manages_the_catalogue(ctx: Ctx, employee: Any, manager: Any) -> None:
    course = {
        "key": "x-201",
        "title": "Blocked",
        "skill_key": "python",
        "target_level": 3,
        "hours": 4,
    }
    for who in (employee, manager):
        assert ctx.post(who, f"{API}/courses", course).status_code == 403
        assert (
            ctx.put(
                who, f"{API}/courses/py-201", {k: v for k, v in course.items() if k != "key"}
            ).status_code
            == 403
        )
        assert (
            ctx.post(who, f"{API}/programs", {"key": "x-prog", "title": "Blocked"}).status_code
            == 403
        )
        assert (
            ctx.post(
                who, f"{API}/certification-types", {"key": "x-cert", "name": "Blocked"}
            ).status_code
            == 403
        )
        assert (
            ctx.post(
                who,
                f"{API}/certifications",
                {"employee_id": 1, "type_key": "x", "issued_on": "2026-01-01"},
            ).status_code
            == 403
        )
        assert ctx.post(who, f"{API}/certifications/1/revoke").status_code == 403


def test_course_save_validation(ctx: Ctx, hr: Any) -> None:
    ok = {"key": "okay-201", "title": "Okay", "skill_key": "python", "target_level": 3, "hours": 4}
    assert ctx.post(hr, f"{API}/courses", {**ok, "target_level": 9}).status_code == 422
    assert ctx.post(hr, f"{API}/courses", {**ok, "key": "Bad Key!"}).status_code == 422
    assert ctx.post(hr, f"{API}/courses", {**ok, "hours": 0}).status_code == 422
    assert ctx.post(hr, f"{API}/courses", {**ok, "delivery": "telepathy"}).status_code == 422
    r = ctx.post(hr, f"{API}/courses", {**ok, "skill_key": "nope"})
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "skill_key"
    assert ctx.post(hr, f"{API}/courses", ok).status_code == 201
    assert ctx.post(hr, f"{API}/courses", ok).status_code == 409
    update = {k: v for k, v in ok.items() if k != "key"}
    assert ctx.put(hr, f"{API}/courses/missing-201", update).status_code == 404
    r = ctx.put(hr, f"{API}/courses/okay-201", {**update, "title": "Renamed", "capacity": 5})
    assert r.status_code == 200 and (r.json()["title"], r.json()["key"]) == ("Renamed", "okay-201")
    assert len(audit_rows(ctx, "course.saved")) == 2


def test_programs_group_courses_in_order(ctx: Ctx, hr: Any, employee: Any) -> None:
    r = ctx.post(
        hr,
        f"{API}/programs",
        {"key": "starter", "title": "Starter", "course_keys": ["test-201", "py-201"]},
    )
    assert r.status_code == 201, r.text
    assert [c["key"] for c in r.json()["courses"]] == ["test-201", "py-201"]
    assert r.json()["total_hours"] == 26
    bad = {"title": "Starter", "course_keys": ["py-201", "py-201"]}
    assert ctx.put(hr, f"{API}/programs/starter", bad).status_code == 422
    assert (
        ctx.put(hr, f"{API}/programs/starter", {"title": "Sx", "course_keys": ["zzz"]}).status_code
        == 422
    )
    assert ctx.put(hr, f"{API}/programs/none-here", {"title": "Sx"}).status_code == 404
    r = ctx.put(
        hr,
        f"{API}/programs/starter",
        {"title": "Starter", "course_keys": ["py-201"], "active": False},
    )
    assert r.status_code == 200 and [c["key"] for c in r.json()["courses"]] == ["py-201"]
    assert "starter" not in {p["key"] for p in employee.get(f"{API}/programs").json()}
    assert "starter" in {p["key"] for p in hr.get(f"{API}/programs").json()}


def test_catalogue_search_and_skill_filter(ctx: Ctx, employee: Any) -> None:
    by_skill = employee.get(f"{API}/courses", params={"skill_key": "python"}).json()
    assert {c["key"] for c in by_skill} >= {"py-201", "py-301"}
    assert all(c["skill_key"] == "python" and c["skill_name"] == "Python" for c in by_skill)
    found = employee.get(f"{API}/courses", params={"q": "secure"}).json()
    assert [c["key"] for c in found] == ["sec-201"]
    assert employee.get(f"{API}/skills").status_code == 200


def test_catalogue_search_treats_percent_and_underscore_as_text(
    ctx: Ctx, employee: Any, hr: Any
) -> None:
    """``%`` and ``_`` are LIKE wildcards; a search for them must not match every course."""
    new_course(ctx, hr, "pct-101", title="Ship 100% of it")
    new_course(ctx, hr, "snake-101", title="Read snake_case code")
    everything = {c["key"] for c in employee.get(f"{API}/courses").json()}
    assert len(everything) > 2
    pct = employee.get(f"{API}/courses", params={"q": "%"}).json()
    assert [c["key"] for c in pct] == ["pct-101"]
    under = employee.get(f"{API}/courses", params={"q": "_"}).json()
    assert [c["key"] for c in under] == ["snake-101"]
    slash = employee.get(f"{API}/courses", params={"q": "\\"}).json()
    assert slash == []


# --- Enrolments --------------------------------------------------------------------------


def test_enrol_respects_capacity(ctx: Ctx, hr: Any, employee: Any, manager: Any) -> None:
    new_course(ctx, hr, "small-201", capacity=1)
    r = ctx.post(employee, f"{API}/enrolments", {"course_key": "small-201"})
    assert r.status_code == 201, r.text
    row = r.json()["items"][0]
    assert (row["status"], row["course_title"]) == ("enrolled", "Course small-201")
    course = next(c for c in employee.get(f"{API}/courses").json() if c["key"] == "small-201")
    assert (course["enrolled_count"], course["seats_left"], course["my_status"]) == (
        1,
        0,
        "enrolled",
    )
    full = ctx.post(manager, f"{API}/enrolments", {"course_key": "small-201"})
    assert full.status_code == 409 and full.json()["error"]["code"] == "course_full"
    assert ctx.post(employee, f"{API}/enrolments/{row['id']}/withdraw").status_code == 200
    assert ctx.post(manager, f"{API}/enrolments", {"course_key": "small-201"}).status_code == 201
    # HR cannot lower the capacity below the people who hold seats.
    r = ctx.put(
        hr,
        f"{API}/courses/small-201",
        {"title": "x2", "skill_key": "python", "target_level": 4, "hours": 10, "capacity": 1},
    )
    assert r.status_code == 200


def test_capacity_cannot_drop_below_enrolled(
    ctx: Ctx, hr: Any, employee: Any, manager: Any
) -> None:
    new_course(ctx, hr, "mid-201", capacity=3)
    ctx.post(employee, f"{API}/enrolments", {"course_key": "mid-201"})
    ctx.post(manager, f"{API}/enrolments", {"course_key": "mid-201"})
    r = ctx.put(
        hr,
        f"{API}/courses/mid-201",
        {"title": "Mid", "skill_key": "python", "target_level": 4, "hours": 10, "capacity": 1},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "capacity_below_enrolled"


def test_duplicate_open_enrolment_is_409(ctx: Ctx, employee: Any) -> None:
    assert ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"}).status_code == 201
    r = ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "already_enrolled"
    with ctx.db() as db:
        assert db.scalar(select(func.count()).select_from(TaEnrolment)) == 1


def test_enrol_validation_and_missing_records(ctx: Ctx, hr: Any, employee: Any) -> None:
    assert ctx.post(employee, f"{API}/enrolments", {}).status_code == 422
    both = {"course_key": "py-201", "program_key": "eng-foundations"}
    assert ctx.post(employee, f"{API}/enrolments", both).status_code == 422
    assert ctx.post(employee, f"{API}/enrolments", {"course_key": "zzz-999"}).status_code == 404
    assert ctx.post(employee, f"{API}/enrolments", {"program_key": "zzz"}).status_code == 404
    assert (
        ctx.post(
            hr, f"{API}/enrolments", {"course_key": "py-201", "employee_id": 10**9}
        ).status_code
        == 404
    )
    new_course(ctx, hr, "old-201", active=False)
    r = ctx.post(employee, f"{API}/enrolments", {"course_key": "old-201"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "course_inactive"


def test_manager_enrols_reports_only(ctx: Ctx, manager: Any, employee: Any) -> None:
    ayla, selin = ctx.employee_id("employee"), ctx.employee_id("hr_specialist")
    ok = ctx.post(manager, f"{API}/enrolments", {"course_key": "py-201", "employee_id": ayla})
    assert ok.status_code == 201
    assert (
        ctx.post(
            manager, f"{API}/enrolments", {"course_key": "py-201", "employee_id": selin}
        ).status_code
        == 403
    )
    mert = ctx.employee_id("manager")
    assert (
        ctx.post(
            employee, f"{API}/enrolments", {"course_key": "sec-201", "employee_id": mert}
        ).status_code
        == 403
    )
    assert {"out_of_scope"} <= set(denied_reasons(ctx))
    # Ayla is told that her manager enrolled her.
    ctx.relay()
    notes = employee.get("/api/v1/notifications").json()
    assert any(
        "enrolled you" in n["body"] for n in (notes["items"] if isinstance(notes, dict) else notes)
    )


def test_program_enrolment_creates_each_open_course(ctx: Ctx, hr: Any, employee: Any) -> None:
    ctx.post(employee, f"{API}/enrolments", {"course_key": "sec-201"})  # already following one
    r = ctx.post(employee, f"{API}/enrolments", {"program_key": "eng-foundations"})
    assert r.status_code == 201, r.text
    assert {i["course_key"] for i in r.json()["items"]} == {"py-201", "test-201"}
    assert all(i["program_key"] == "eng-foundations" for i in r.json()["items"])
    again = ctx.post(employee, f"{API}/enrolments", {"program_key": "eng-foundations"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_enrolled"
    mine = employee.get(f"{API}/enrolments").json()
    assert len(mine) == 3


def test_program_enrolment_is_all_or_nothing_when_a_course_is_full(
    ctx: Ctx, hr: Any, employee: Any, manager: Any
) -> None:
    with ctx.db() as db, db.begin():
        from app.modules.talent.models import TaCourse

        db.get(TaCourse, "test-201").capacity = 1  # type: ignore[union-attr]
    assert ctx.post(manager, f"{API}/enrolments", {"course_key": "test-201"}).status_code == 201
    r = ctx.post(employee, f"{API}/enrolments", {"program_key": "eng-foundations"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "course_full"
    assert employee.get(f"{API}/enrolments").json() == []  # py-201 was rolled back too


def test_enrolments_list_scope(ctx: Ctx, employee: Any, manager: Any, hr: Any) -> None:
    ayla = ctx.employee_id("employee")
    ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"})
    assert len(employee.get(f"{API}/enrolments").json()) == 1
    assert len(manager.get(f"{API}/enrolments", params={"employee_id": ayla}).json()) == 1
    assert len(hr.get(f"{API}/enrolments", params={"employee_id": ayla}).json()) == 1
    assert manager.get(f"{API}/enrolments").json() == []  # the manager's own list


def test_cannot_complete_own_enrolment(ctx: Ctx, employee: Any, manager: Any, hr: Any) -> None:
    # Ayla has no team permission: the route refuses her before any record is read.
    mine = ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"}).json()["items"][0][
        "id"
    ]
    assert (
        ctx.post(employee, f"{API}/enrolments/{mine}/complete", {"outcome": "pass"}).status_code
        == 403
    )
    # A manager and HR have the permission but may not complete their own.
    for who in (manager, hr):
        own = ctx.post(who, f"{API}/enrolments", {"course_key": "sec-201"}).json()["items"][0]["id"]
        r = ctx.post(who, f"{API}/enrolments/{own}/complete", {"outcome": "pass"})
        assert r.status_code == 403
    assert denied_reasons(ctx).count("self_completion") == 2
    with ctx.db() as db:
        assert db.get(TaEnrolment, mine).status == "enrolled"  # type: ignore[union-attr]


def test_manager_completion_raises_level_and_never_lowers(
    ctx: Ctx, manager: Any, employee: Any
) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 2)  # py-201 targets level 3
    eid = ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"}).json()["items"][0]["id"]
    r = ctx.post(manager, f"{API}/enrolments/{eid}/complete", {"outcome": "pass"})
    assert r.status_code == 200 and (r.json()["status"], r.json()["outcome"]) == (
        "completed",
        "pass",
    )
    assert level_of(ctx, ayla, "python") == 3
    history = employee.get(f"{API}/employees/{ayla}/assessments").json()
    assert (history[0]["source"], history[0]["level"], history[0]["assessor_name"]) == (
        "course",
        3,
        "Mert Kaya",
    )
    assert (
        ctx.post(manager, f"{API}/enrolments/{eid}/complete", {"outcome": "pass"}).status_code
        == 409
    )
    # A second course aimed lower than the current level leaves it alone.
    set_level(ctx, ayla, "python", 5)
    eid2 = ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"}).json()["items"][0][
        "id"
    ]
    ctx.post(manager, f"{API}/enrolments/{eid2}/complete", {"outcome": "pass"})
    assert level_of(ctx, ayla, "python") == 5
    assert len(audit_rows(ctx, "enrolment.completed")) == 2


def test_failed_course_does_not_change_level(ctx: Ctx, manager: Any, employee: Any) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 2)
    eid = ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"}).json()["items"][0]["id"]
    r = ctx.post(manager, f"{API}/enrolments/{eid}/complete", {"outcome": "fail"})
    assert r.status_code == 200 and r.json()["outcome"] == "fail"
    assert level_of(ctx, ayla, "python") == 2
    assert (
        ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"}).status_code == 201
    )  # may retry
    assert (
        ctx.post(manager, f"{API}/enrolments/{eid}/complete", {"outcome": "maybe"}).status_code
        == 422
    )


def test_complete_scope_and_missing(ctx: Ctx, manager: Any, hr: Any) -> None:
    selin = ctx.employee_id("hr_specialist")
    other = ctx.post(hr, f"{API}/enrolments", {"course_key": "py-201"}).json()["items"][0]["id"]
    assert selin  # HR's own enrolment is outside the manager's line
    assert (
        ctx.post(manager, f"{API}/enrolments/{other}/complete", {"outcome": "pass"}).status_code
        == 403
    )
    assert (
        ctx.post(manager, f"{API}/enrolments/999999/complete", {"outcome": "pass"}).status_code
        == 404
    )


def test_withdraw_rules(ctx: Ctx, employee: Any, manager: Any, hr: Any) -> None:
    eid = ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"}).json()["items"][0]["id"]
    other = ctx.post(hr, f"{API}/enrolments", {"course_key": "sec-201"}).json()["items"][0]["id"]
    assert ctx.post(employee, f"{API}/enrolments/{other}/withdraw").status_code == 403
    assert ctx.post(manager, f"{API}/enrolments/{eid}/withdraw").status_code == 200
    assert ctx.post(employee, f"{API}/enrolments/{eid}/withdraw").status_code == 409
    assert ctx.post(employee, f"{API}/enrolments/999999/withdraw").status_code == 404


# --- Gaps and suggestions ------------------------------------------------------------


def test_gap_counts_missing_skill_as_level_zero(ctx: Ctx, employee: Any) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 4)
    set_level(ctx, ayla, "sql", 1)
    set_level(ctx, ayla, "data_analysis", None)
    step = make_step(ctx, [("data_analysis", 4, 3), ("sql", 3, 2), ("python", 3, 1)])
    r = employee.get(f"{API}/employees/{ayla}/gaps", params={"step_id": step})
    assert r.status_code == 200
    body = r.json()
    assert body["needs_target"] is False and body["step"]["title"] == "Senior analyst"
    got = {
        i["skill_key"]: (i["required"], i["current"], i["gap"], i["weight"]) for i in body["items"]
    }
    assert got == {"data_analysis": (4, 0, 4, 3), "sql": (3, 1, 2, 2), "python": (3, 4, 0, 1)}
    assert (body["skills_met"], body["skills_total"]) == (1, 3)
    assert employee.get(f"{API}/employees/{ayla}/gaps", params={"step_id": 9999}).status_code == 404


def test_gaps_use_the_saved_target_and_ask_when_there_is_none(ctx: Ctx, employee: Any) -> None:
    ayla = ctx.employee_id("employee")
    none = employee.get(f"{API}/employees/{ayla}/gaps").json()
    assert (none["needs_target"], none["items"], none["step"]) == (True, [], None)
    step = make_step(ctx, [("sql", 5, 1)])
    set_target(ctx, ayla, step)
    saved = employee.get(f"{API}/employees/{ayla}/gaps").json()
    assert saved["needs_target"] is False and saved["step"]["id"] == step
    assert [s["id"] for s in employee.get(f"{API}/steps").json()] == [step]


def test_recommendations_name_skill_levels_and_course(ctx: Ctx, employee: Any) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 2)
    set_level(ctx, ayla, "sql", 4)
    step = make_step(ctx, [("python", 5, 2), ("sql", 4, 1)])
    body = employee.get(f"{API}/employees/{ayla}/recommendations", params={"step_id": step}).json()
    assert body["needs_target"] is False and "advice" in body["advice"].lower()
    keys = [i["course_key"] for i in body["items"]]
    assert keys == ["py-201", "py-301"]  # same weighted gap (3 x 2): fewer hours first
    assert "closes part of the gap" in body["items"][0]["reason"]  # py-201 aims at level 3
    assert body["items"][1]["reason"] == (
        "Python: you are at level 2, Senior analyst needs 5. This course targets level 5 (24 h)."
    )
    # Enrolling removes the course from the list; the other stays.
    ctx.post(employee, f"{API}/enrolments", {"course_key": "py-301"})
    again = employee.get(f"{API}/employees/{ayla}/recommendations", params={"step_id": step}).json()
    assert [i["course_key"] for i in again["items"]] == ["py-201"]
    # The same input always gives the same answer.
    assert (
        employee.get(f"{API}/employees/{ayla}/recommendations", params={"step_id": step}).json()
        == again
    )


def test_recommendation_request_without_target_step(ctx: Ctx, employee: Any) -> None:
    ayla = ctx.employee_id("employee")
    r = employee.get(f"{API}/employees/{ayla}/recommendations")
    assert r.status_code == 200
    assert (r.json()["needs_target"], r.json()["items"]) == (True, [])


def test_recommendation_adds_renewal_for_expiring_certification(
    ctx: Ctx, hr: Any, employee: Any
) -> None:
    ayla = ctx.employee_id("employee")
    new_cert_type(ctx, hr)
    today = ctx.clock.now().date()
    r = record_cert(
        ctx,
        hr,
        ayla,
        issued_on=(today - timedelta(days=340)).isoformat(),
        expires_on=(today + timedelta(days=25)).isoformat(),
    )
    assert r.status_code == 201
    step = make_step(ctx, [("python", 3, 1)])
    items = employee.get(
        f"{API}/employees/{ayla}/recommendations", params={"step_id": step}
    ).json()["items"]
    renewal = next(i for i in items if i["kind"] == "renewal")
    assert (
        renewal["title"] == "Renew Python practitioner"
        and "expires in 25 days" in renewal["reason"]
    )


# --- Certifications ------------------------------------------------------------------------


def test_certification_record_sets_expiry_status_and_level(
    ctx: Ctx, hr: Any, employee: Any
) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 2)
    new_cert_type(ctx, hr, validity_months=12)
    today = ctx.clock.now().date()
    issued = today - timedelta(days=100)
    r = record_cert(ctx, hr, ayla, issued_on=issued.isoformat())
    assert r.status_code == 201, r.text
    cert = r.json()
    assert cert["expires_on"] == issued.replace(year=issued.year + 1).isoformat()
    assert cert["status"] == "valid" and cert["employee_name"] == "Ayla Demir"
    assert level_of(ctx, ayla, "python") == 4  # the certification grants level 4
    assert outbox(ctx, "certification.earned")[-1]["data"]["certification_id"] == cert["id"]
    mine = employee.get(f"{API}/certifications").json()
    assert [c["id"] for c in mine] == [cert["id"]]
    assert audit_rows(ctx, "certification.recorded")


def test_expired_certification_does_not_grant_level(ctx: Ctx, hr: Any) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 2)
    new_cert_type(ctx, hr)
    today = ctx.clock.now().date()
    r = record_cert(
        ctx,
        hr,
        ayla,
        issued_on=(today - timedelta(days=500)).isoformat(),
        expires_on=(today - timedelta(days=5)).isoformat(),
    )
    assert r.status_code == 201
    assert (r.json()["status"], r.json()["days_left"]) == ("expired", -5)
    assert r.json()["status_text"] == "Expired 5 days ago"
    assert level_of(ctx, ayla, "python") == 2


def test_certification_status_text_on_the_clock_date(ctx: Ctx, hr: Any, employee: Any) -> None:
    ayla = ctx.employee_id("employee")
    new_cert_type(ctx, hr, skill_key=None, grants_level=None)
    today = ctx.clock.now().date()
    for days, expected in ((0, "expiring"), (60, "expiring"), (61, "valid"), (-1, "expired")):
        r = record_cert(
            ctx,
            hr,
            ayla,
            issued_on=(today - timedelta(days=200 + days)).isoformat(),
            expires_on=(today + timedelta(days=days)).isoformat(),
        )
        assert r.json()["status"] == expected, days
    mine = employee.get(f"{API}/certifications", params={"status": "expiring"}).json()
    assert len(mine) == 2
    assert [c["days_left"] for c in mine] == [0, 60]  # soonest expiry first
    assert len(employee.get(f"{API}/certifications", params={"status": "expired"}).json()) == 1
    assert len(employee.get(f"{API}/certifications", params={"status": "valid"}).json()) == 1


def test_certification_validation(ctx: Ctx, hr: Any) -> None:
    ayla = ctx.employee_id("employee")
    new_cert_type(ctx, hr)
    today = ctx.clock.now().date()
    r = record_cert(ctx, hr, ayla, issued_on="2026-06-01", expires_on="2026-05-31")
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "expires_on"
    r = record_cert(ctx, hr, ayla, issued_on=(today + timedelta(days=1)).isoformat())
    assert r.status_code == 422 and r.json()["error"]["details"]["field"] == "issued_on"
    assert record_cert(ctx, hr, ayla, type_key="missing").status_code == 404
    assert record_cert(ctx, hr, 10**9).status_code == 404
    assert record_cert(ctx, hr, ayla, issued_on="2026-06-01").status_code == 201
    dup = record_cert(ctx, hr, ayla, issued_on="2026-06-01")
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "certification_exists"
    assert (
        ctx.post(hr, f"{API}/certification-types", {"key": "py-cert", "name": "Dup"}).status_code
        == 409
    )
    bad_level = {"key": "lvl-only", "name": "Level only", "grants_level": 3}
    assert ctx.post(hr, f"{API}/certification-types", bad_level).status_code == 422
    unknown = {"key": "ghost", "name": "Ghost", "skill_key": "nope"}
    assert ctx.post(hr, f"{API}/certification-types", unknown).status_code == 422


def test_certification_visibility_follows_the_reporting_line(
    ctx: Ctx, hr: Any, employee: Any, manager: Any
) -> None:
    ayla, selin = ctx.employee_id("employee"), ctx.employee_id("hr_specialist")
    new_cert_type(ctx, hr, skill_key=None, grants_level=None)
    record_cert(ctx, hr, ayla, issued_on="2026-05-01")
    record_cert(ctx, hr, selin, issued_on="2026-05-02")
    assert [c["employee_id"] for c in employee.get(f"{API}/certifications").json()] == [ayla]
    assert employee.get(f"{API}/certifications", params={"employee_id": selin}).status_code == 404
    assert employee.get(f"{API}/certifications", params={"scope": "all"}).status_code == 403
    assert employee.get(f"{API}/certifications", params={"scope": "team"}).status_code == 403
    team = manager.get(f"{API}/certifications", params={"scope": "team"}).json()
    assert [c["employee_id"] for c in team] == [ayla]
    assert manager.get(f"{API}/certifications", params={"scope": "all"}).status_code == 403
    assert {
        c["employee_id"] for c in hr.get(f"{API}/certifications", params={"scope": "all"}).json()
    } == {ayla, selin}


def test_revoke_certification(ctx: Ctx, hr: Any, employee: Any) -> None:
    ayla = ctx.employee_id("employee")
    new_cert_type(ctx, hr, skill_key=None, grants_level=None)
    cid = record_cert(ctx, hr, ayla, issued_on="2026-05-01").json()["id"]
    r = ctx.post(hr, f"{API}/certifications/{cid}/revoke")
    assert r.status_code == 200 and r.json()["status"] == "revoked"
    assert ctx.post(hr, f"{API}/certifications/{cid}/revoke").status_code == 409
    assert ctx.post(hr, f"{API}/certifications/999999/revoke").status_code == 404
    assert len(audit_rows(ctx, "certification.revoked")) == 1
    assert (
        employee.get(f"{API}/certifications", params={"status": "revoked"}).json()[0]["id"] == cid
    )


# --- Expiry reminders ----------------------------------------------------------------------


def _scan(ctx: Ctx) -> int:
    with ctx.db() as db, db.begin():
        repo = LearningRepository(db)
        result = certification_expiry_scan(
            repo,
            AccountDirectory(db),
            EventPublisher(db, ctx.clock),
            {"py-cert": "Python practitioner"},
            ctx.clock.now(),
        )
        return result.reminders


def _reminder_count(ctx: Ctx) -> int:
    with ctx.db() as db:
        return int(db.scalar(select(func.count()).select_from(TaCertificationReminder)) or 0)


def test_expiry_scan_sends_each_reminder_once(ctx: Ctx, hr: Any, employee: Any) -> None:
    ayla = ctx.employee_id("employee")
    new_cert_type(ctx, hr, skill_key=None, grants_level=None)
    today = ctx.clock.now().date()
    cid = record_cert(
        ctx, hr, ayla, issued_on="2026-01-01", expires_on=(today + timedelta(days=45)).isoformat()
    ).json()["id"]
    record_cert(  # far in the future: never reminded
        ctx, hr, ayla, issued_on="2026-01-02", expires_on=(today + timedelta(days=300)).isoformat()
    )
    assert _scan(ctx) == 1  # 60-day threshold
    assert _scan(ctx) == 0  # nothing new on a second scan
    assert len(outbox(ctx, "certification.expiring")) == 1
    ctx.clock.advance(timedelta(days=20))  # 25 days left: the 30-day threshold
    assert _scan(ctx) == 1 and _scan(ctx) == 0
    ctx.clock.advance(timedelta(days=25))  # expiry day: the 0-day threshold
    assert _scan(ctx) == 1 and _scan(ctx) == 0
    ctx.clock.advance(timedelta(days=30))  # long expired: nothing more to send
    assert _scan(ctx) == 0
    events = outbox(ctx, "certification.expiring")
    assert [e["data"]["threshold_days"] for e in events] == [60, 30, 0]
    assert all(e["data"]["certification_id"] == cid for e in events)
    assert _reminder_count(ctx) == 3
    ctx.relay()
    fresh = ctx.as_role("employee")  # the clock moved on: the first session has expired
    items = fresh.get("/api/v1/notifications").json()["items"]
    assert sum("certification" in n["body"] for n in items) == 3


def test_second_claim_of_the_same_reminder_is_refused(ctx: Ctx, hr: Any) -> None:
    """The primary key is the exactly-once guard: a late second worker gets False."""
    ayla = ctx.employee_id("employee")
    new_cert_type(ctx, hr, skill_key=None, grants_level=None)
    cid = record_cert(ctx, hr, ayla, issued_on="2026-01-01", expires_on="2027-01-01").json()["id"]
    with ctx.db() as db, db.begin():
        repo = LearningRepository(db)
        assert repo.claim_reminder(cid, 60, ctx.clock.now()) is True
        assert repo.claim_reminder(cid, 60, ctx.clock.now()) is False
        assert repo.claim_reminder(cid, 30, ctx.clock.now()) is True
    assert _reminder_count(ctx) == 2


def test_expiry_scan_records_every_crossed_threshold_but_sends_one_message(
    ctx: Ctx, hr: Any
) -> None:
    ayla = ctx.employee_id("employee")
    new_cert_type(ctx, hr, skill_key=None, grants_level=None)
    today = ctx.clock.now().date()
    record_cert(
        ctx, hr, ayla, issued_on="2026-01-01", expires_on=(today + timedelta(days=10)).isoformat()
    )
    assert _scan(ctx) == 2  # 60 and 30 were both crossed
    assert len(outbox(ctx, "certification.expiring")) == 1
    assert outbox(ctx, "certification.expiring")[0]["data"]["threshold_days"] == 30
    assert _scan(ctx) == 0


def test_revoked_certification_gets_no_reminder(ctx: Ctx, hr: Any) -> None:
    ayla = ctx.employee_id("employee")
    new_cert_type(ctx, hr, skill_key=None, grants_level=None)
    today = ctx.clock.now().date()
    cid = record_cert(
        ctx, hr, ayla, issued_on="2026-01-01", expires_on=(today + timedelta(days=10)).isoformat()
    ).json()["id"]
    ctx.post(hr, f"{API}/certifications/{cid}/revoke")
    assert _scan(ctx) == 0


@pytest.mark.skipif(
    "postgresql" not in __import__("os").environ.get("PEOPLEOS_TEST_DATABASE_URL", ""),
    reason="needs PostgreSQL row locking",
)
def test_two_workers_do_not_duplicate_reminders(ctx: Ctx, hr: Any) -> None:
    from concurrent.futures import ThreadPoolExecutor

    ayla = ctx.employee_id("employee")
    new_cert_type(ctx, hr, skill_key=None, grants_level=None)
    today = ctx.clock.now().date()
    record_cert(
        ctx, hr, ayla, issued_on="2026-01-01", expires_on=(today + timedelta(days=20)).isoformat()
    )
    with ThreadPoolExecutor(max_workers=2) as pool:
        counts = list(pool.map(lambda _: _scan(ctx), range(2)))
    assert sum(counts) == 2  # thresholds 60 and 30, each sent by exactly one worker
    assert _reminder_count(ctx) == 2
    assert len(outbox(ctx, "certification.expiring")) <= 2


# --- Team view ------------------------------------------------------------------------------


def test_team_view_shows_reports_and_shared_gaps(
    ctx: Ctx, manager: Any, employee: Any, hr: Any
) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 1)
    step = make_step(ctx, [("python", 4, 2), ("sql", 3, 1)])
    set_target(ctx, ayla, step)
    ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"})
    r = manager.get(f"{API}/team")
    assert r.status_code == 200, r.text
    members = {m["employee_id"]: m for m in r.json()["members"]}
    assert ayla in members
    me = members[ayla]
    assert me["name"] == "Ayla Demir" and me["open_enrolments"] == 1
    assert me["target_step"] == "Senior analyst" and me["gap_count"] >= 1
    assert "Python" in me["gap_skills"]
    gaps = {g["skill_key"]: g for g in r.json()["gaps"]}
    assert gaps["python"]["total_gap"] == 3 and gaps["python"]["people"] >= 1
    assert employee.get(f"{API}/team").status_code == 403
    assert hr.get(f"{API}/team").status_code == 200  # HR has the team permission too


# --- Evidence: audit, privacy, CSRF -------------------------------------------------------------


def test_audit_details_hold_codes_not_notes(ctx: Ctx, manager: Any) -> None:
    ayla = ctx.employee_id("employee")
    secret = "Very private remark about performance"
    ctx.post(
        manager,
        f"{API}/assessments",
        {
            "employee_id": ayla,
            "skill_key": "python",
            "level": 4,
            "source": "manager",
            "note": secret,
        },
    )
    rows = audit_rows(ctx, "competency.assessed")
    assert len(rows) == 1
    assert rows[0].target == f"employee:{ayla}"
    assert secret not in str(rows[0].details)
    assert rows[0].details["skill"] == "python" and rows[0].details["level"] == 4


def test_writes_need_the_csrf_header(ctx: Ctx, employee: Any) -> None:
    r = employee.post(f"{API}/enrolments", json={"course_key": "py-201"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"
    r = employee.post(
        f"{API}/assessments", json={"skill_key": "python", "level": 3, "source": "self"}
    )
    assert r.status_code == 403


def test_unauthenticated_and_unauthorised_roles_are_refused(ctx: Ctx) -> None:
    assert ctx.new_client().get(f"{API}/courses").status_code == 401
    for role in ("system_admin", "auditor"):
        c = ctx.as_role(role)
        assert c.get(f"{API}/courses").status_code == 403
        assert c.get(f"{API}/team").status_code == 403
    assert "missing_permission" in denied_reasons(ctx)


# --- LearningFacts port (Module 3) ------------------------------------------------------------


def test_learning_facts_port_reports_ids_and_codes(
    ctx: Ctx, hr: Any, employee: Any, manager: Any
) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "python", 2)
    eid = ctx.post(employee, f"{API}/enrolments", {"course_key": "py-201"}).json()["items"][0]["id"]
    ctx.post(manager, f"{API}/enrolments/{eid}/complete", {"outcome": "pass"})
    new_cert_type(ctx, hr, skill_key=None, grants_level=None)
    today = ctx.clock.now().date()
    ok = record_cert(
        ctx, hr, ayla, issued_on="2026-03-01", expires_on=(today + timedelta(days=90)).isoformat()
    ).json()["id"]
    lapsed = record_cert(ctx, hr, ayla, issued_on="2025-01-01", expires_on="2025-12-31").json()[
        "id"
    ]
    revoked = record_cert(
        ctx, hr, ayla, issued_on="2026-04-01", expires_on=(today + timedelta(days=90)).isoformat()
    ).json()["id"]
    ctx.post(hr, f"{API}/certifications/{revoked}/revoke")
    with ctx.db() as db:
        facts = SqlLearningFacts(db)
        rows = facts.enrolments(since=today, until=today)
        assert [
            (r.employee_id, r.course_key, r.skill_key, r.status, r.outcome, r.hours) for r in rows
        ] == [(ayla, "py-201", "python", "completed", "pass", 16)]
        assert rows[0].enrolled_on == today and rows[0].completed_on == today
        assert (
            facts.enrolments(since=today + timedelta(days=1), until=today + timedelta(days=9)) == []
        )
        valid = {(c.employee_id, c.type_key) for c in facts.certifications(as_of=today)}
        assert valid == {(ayla, "py-cert")}
        assert len(facts.certifications(as_of=today)) == 1  # the lapsed and the revoked one are out
        past = facts.certifications(as_of=today.replace(year=2025, month=6, day=1))
        assert len(past) == 1 and past[0].expires_on is not None
        supply = facts.skill_supply()
        stored = db.execute(select(func.count()).select_from(TaEmployeeSkill)).scalar_one()
        assert sum(n for levels in supply.values() for n in levels.values()) == stored
        assert supply["python"][3] >= 1  # Ayla now holds level 3
    assert ok and lapsed


def test_skill_supply_follows_level_changes(ctx: Ctx, manager: Any) -> None:
    ayla = ctx.employee_id("employee")
    set_level(ctx, ayla, "negotiation", 1)
    with ctx.db() as db:
        before = SqlLearningFacts(db).skill_supply().get("negotiation", {})
    ctx.post(
        manager,
        f"{API}/assessments",
        {"employee_id": ayla, "skill_key": "negotiation", "level": 4, "source": "manager"},
    )
    with ctx.db() as db:
        after = SqlLearningFacts(db).skill_supply()["negotiation"]
    assert after.get(1, 0) == before.get(1, 0) - 1 and after.get(4, 0) == before.get(4, 0) + 1
