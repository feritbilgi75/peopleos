"""Anonymity attacks on survey results (QA-PRIV-003, THREAT_MODEL T18).

Each test reproduces an inference an insider could make from the API alone:
differencing across groups (A), differencing over time (B), draft leakage (C), the
audit trail re-identifying a respondent (D), and a per-account query on open (E).
"""

from __future__ import annotations

from collections import Counter

from sqlalchemy import event, select

from app.core.clock import as_utc
from app.modules.core_hr.models import HrDepartment, HrEmployee
from app.platform.audit.models import AuditEventRow
from app.platform.identity.models import UserAccount
from app.platform.notifications.models import NtfOutboxEvent
from tests.conftest import Ctx
from tests.module4.test_engagement_api import (
    API,
    SURVEY,
    _answers,
    _dept,
    _fake_responses,
    _open_survey,
)


def _other_dept(ctx: Ctx, *exclude: int) -> int:
    with ctx.db() as db:
        ids = db.execute(select(HrDepartment.id).order_by(HrDepartment.id)).scalars()
        return next(d for d in ids if d not in exclude)


def _differencing_leaks(results: dict) -> list[str]:
    """What HR can compute as `overall − Σ visible groups`. Any non-empty residual
    smaller than k is a hidden group whose answers have been recovered."""
    k = results["min_group_size"]
    leaks = []
    overall = results["overall"]
    if overall["suppressed"]:
        return leaks
    visible = [g for g in results["departments"] if not g["suppressed"]]
    for g in visible:
        if g["responses"] < k:
            leaks.append(f"{g['label']} shown with {g['responses']} responses")
    residual_n = overall["responses"] - sum(g["responses"] for g in visible)
    if 0 < residual_n < k:
        leaks.append(f"{residual_n} hidden responses recoverable by subtraction")
    for q in overall["questions"]:
        if q["kind"] != "scale":
            continue
        dist = Counter({int(s): n for s, n in q["distribution"].items()})
        for g in visible:
            gq = next(x for x in g["questions"] if x["question_id"] == q["question_id"])
            dist.subtract({int(s): n for s, n in gq["distribution"].items()})
        left = sum(dist.values())
        if 0 < left < k:
            leaks.append(f"scores of {left} hidden respondents: {dict(+dist)}")
    return leaks


# --- A. Differencing across groups ---------------------------------------------------


def test_hr_cannot_recover_a_small_department_by_subtraction(ctx: Ctx) -> None:
    survey = _open_survey(ctx)
    eng = _dept(ctx, "manager")
    ppl = _dept(ctx, "hr_specialist")
    _fake_responses(ctx, survey, 5, eng)  # Engineering: 5 (at the threshold)
    _fake_responses(ctx, survey, 2, ppl)  # People: 2 (must stay hidden)
    r = ctx.as_role("hr_specialist").get(f"{API}/surveys/{survey['id']}/results").json()
    assert r["overall"]["responses"] == 7
    assert _differencing_leaks(r) == []
    # The two people in People & Culture are counted only inside a pooled group.
    labels = {g["label"]: g for g in r["departments"]}
    assert "People & Culture" not in labels
    assert labels["Other departments"]["responses"] == 7


def test_big_departments_stay_visible_and_the_residual_is_pooled(ctx: Ctx) -> None:
    survey = _open_survey(ctx)
    eng = _dept(ctx, "manager")
    ppl = _dept(ctx, "hr_specialist")
    third = _other_dept(ctx, eng, ppl)
    _fake_responses(ctx, survey, 5, eng)
    _fake_responses(ctx, survey, 2, ppl)
    _fake_responses(ctx, survey, 6, third)
    r = ctx.as_role("hr_specialist").get(f"{API}/surveys/{survey['id']}/results").json()
    assert _differencing_leaks(r) == []
    groups = {g["label"]: g["responses"] for g in r["departments"]}
    # The smallest visible department is folded into the pool so it reaches k.
    assert groups["Other departments"] == 7
    assert sorted(groups.values()) == [6, 7]
    assert all(not g["suppressed"] for g in r["departments"])


def test_responses_without_a_department_are_not_recoverable(ctx: Ctx) -> None:
    survey = _open_survey(ctx)
    _fake_responses(ctx, survey, 6, _dept(ctx, "manager"))
    _fake_responses(ctx, survey, 1, None)  # type: ignore[arg-type]
    r = ctx.as_role("hr_specialist").get(f"{API}/surveys/{survey['id']}/results").json()
    assert r["overall"]["responses"] == 7
    assert _differencing_leaks(r) == []


# --- B. Differencing over time --------------------------------------------------------


def test_managers_see_results_only_after_the_survey_closes(ctx: Ctx) -> None:
    survey = _open_survey(ctx)
    eng = _dept(ctx, "manager")
    url = f"{API}/surveys/{survey['id']}/results"
    manager = ctx.as_role("manager")
    _fake_responses(ctx, survey, 5, eng)
    first = manager.get(url).json()["overall"]
    _fake_responses(ctx, survey, 1, eng)
    second = manager.get(url).json()["overall"]
    # Two looks while open must not differ by one person's answers.
    assert first["suppressed"] is True and first["questions"] == []
    assert second["suppressed"] is True and second["questions"] == []

    ctx.post(
        ctx.as_role("hr_specialist"), f"{API}/surveys/{survey['id']}/status", {"status": "closed"}
    )
    final = manager.get(url).json()["overall"]
    assert final["suppressed"] is False and final["responses"] == 6


# --- C. Drafts ------------------------------------------------------------------------


def test_manager_cannot_read_a_draft_through_results(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    draft = ctx.post(hr, f"{API}/surveys", {**SURVEY, "title": "Secret reorg pulse"}).json()
    manager = ctx.as_role("manager")
    assert manager.get(f"{API}/surveys/{draft['id']}").status_code == 404
    r = manager.get(f"{API}/surveys/{draft['id']}/results")
    assert r.status_code == 404
    assert "Secret reorg" not in r.text
    assert hr.get(f"{API}/surveys/{draft['id']}/results").status_code == 200


# --- D. Audit trail -------------------------------------------------------------------


def _responded_events(ctx: Ctx) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow).where(AuditEventRow.event_type == "survey.responded")
            ).scalars()
        )


def test_anonymous_answer_leaves_no_person_and_time_in_the_audit_log(ctx: Ctx) -> None:
    survey = _open_survey(ctx)
    ayla = ctx.as_role("employee")
    r = ctx.post(ayla, f"{API}/surveys/{survey['id']}/responses", _answers(survey, 4))
    assert r.status_code == 204
    assert _responded_events(ctx) == []
    # Double voting is still blocked by the separate participation table.
    again = ctx.post(ayla, f"{API}/surveys/{survey['id']}/responses", _answers(survey, 1))
    assert again.status_code == 409
    # The audit chain stays verifiable.
    assert ctx.as_role("auditor").get("/api/v1/audit/verify").json()["valid"] is True


def test_named_answer_is_still_audited(ctx: Ctx) -> None:
    survey = _open_survey(ctx, {**SURVEY, "anonymous": False})
    ayla = ctx.as_role("employee")
    ctx.post(ayla, f"{API}/surveys/{survey['id']}/responses", _answers(survey, 3))
    events = _responded_events(ctx)
    assert len(events) == 1 and events[0].actor_user_id == ctx.user_id("employee")
    assert as_utc(events[0].occurred_at) == as_utc(ctx.clock.now())


# --- E. Opening a department survey ----------------------------------------------------


def test_opening_a_department_survey_uses_a_constant_number_of_queries(ctx: Ctx) -> None:
    dept = _dept(ctx, "employee")
    with ctx.db() as db, db.begin():
        taken = set(db.execute(select(UserAccount.employee_id)).scalars())
        free = [
            e
            for e in db.execute(select(HrEmployee.id).order_by(HrEmployee.id)).scalars()
            if e not in taken
        ]
        for e in free:
            db.add(
                UserAccount(
                    email=f"extra{e}@example.test",
                    display_name=f"Extra {e}",
                    password_hash="x",
                    role="employee",
                    employee_id=e,
                    is_active=True,
                    created_at=ctx.clock.now(),
                )
            )
    hr = ctx.as_role("hr_specialist")
    s = ctx.post(hr, f"{API}/surveys", {**SURVEY, "audience_department_id": dept}).json()

    statements: list[str] = []
    engine = ctx.client.app.state.container.engine

    def count(_c, _cur, statement, *_a) -> None:  # type: ignore[no-untyped-def]
        statements.append(statement)

    event.listen(engine, "before_cursor_execute", count)
    try:
        r = ctx.post(hr, f"{API}/surveys/{s['id']}/status", {"status": "open"})
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert r.status_code == 200
    hr_lookups = [q for q in statements if "FROM hr_employee" in q]
    assert len(hr_lookups) <= 3, f"{len(hr_lookups)} employee queries for one open"

    # Same audience as before: every active account whose employee is in the department.
    with ctx.db() as db:
        expected = set(
            db.execute(
                select(UserAccount.id)
                .join(HrEmployee, HrEmployee.id == UserAccount.employee_id)
                .where(HrEmployee.department_id == dept, UserAccount.is_active.is_(True))
            ).scalars()
        )
        payload = db.execute(
            select(NtfOutboxEvent.payload).where(NtfOutboxEvent.event_type == "survey.opened")
        ).scalar_one()
    assert len(expected) > 3
    assert set(payload["recipients"]) == expected
