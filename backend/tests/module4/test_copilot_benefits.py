"""Copilot answers "which benefits do I have?" from the asker's own benefit record
(PDF §4.2.1 "employee benefits"; FR-AI-001), through the ``BenefitsDirectory`` port.

Fictional seed data only. Each test sets the enrolments it needs, so the result does not
depend on the random seed.
"""

from __future__ import annotations

import pytest
from sqlalchemy import delete, select

from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.payroll.adapters import SqlBenefitsDirectory
from app.modules.core_hr.payroll.models import HrBenefitEnrollment, HrBenefitPlan
from tests.conftest import Ctx
from tests.module4.test_copilot_api import ask

# The names are in the plan table; only the plans an employee is enrolled in may be shown.
MEAL, TRANSPORT, HEALTH, PENSION = "Meal card", "Transport pass", "Private health cover", "Pension"


def rig_benefits(ctx: Ctx) -> tuple[int, int]:
    """The employee demo user holds MEAL (active) and TRANSPORT (ended in 2020). Someone
    else holds PENSION and HEALTH. Returns (asker employee id, the other employee id)."""
    me = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        mine = db.get(HrEmployee, me)
        assert mine is not None
        other = next(
            e
            for e in db.execute(select(HrEmployee).order_by(HrEmployee.id)).scalars()
            if e.id != me and e.first_name != mine.first_name and e.last_name != mine.last_name
        )
        plans = {p.code: p.id for p in db.execute(select(HrBenefitPlan)).scalars()}
        db.execute(
            delete(HrBenefitEnrollment).where(HrBenefitEnrollment.employee_id.in_([me, other.id]))
        )
        db.add_all(
            [
                HrBenefitEnrollment(employee_id=me, plan_id=plans["MEAL"], start_period="2019-01"),
                HrBenefitEnrollment(
                    employee_id=me,
                    plan_id=plans["TRANSPORT"],
                    start_period="2019-01",
                    end_period="2020-12",
                ),
                HrBenefitEnrollment(
                    employee_id=other.id, plan_id=plans["PENSION"], start_period="2019-01"
                ),
                HrBenefitEnrollment(
                    employee_id=other.id, plan_id=plans["HEALTH"], start_period="2019-01"
                ),
            ]
        )
        return me, other.id


def test_port_returns_only_the_requested_employees_active_enrolments(ctx: Ctx) -> None:
    me, other = rig_benefits(ctx)
    with ctx.db() as db:
        port = SqlBenefitsDirectory(db)
        mine = port.active_benefits(me, "2026-11")
        theirs = port.active_benefits(other, "2026-11")
        past = port.active_benefits(me, "2020-06")
    assert [b.plan_code for b in mine] == ["MEAL"] and {b.employee_id for b in mine} == {me}
    assert {b.plan_code for b in theirs} == {"PENSION", "HEALTH"}
    assert {b.plan_code for b in past} == {"MEAL", "TRANSPORT"}  # the period decides
    assert port.active_benefits(me, "2018-12") == []  # before the start period


def test_benefit_question_returns_own_record_and_policy_citation(ctx: Ctx) -> None:
    rig_benefits(ctx)
    m = ask(ctx, ctx.as_role("employee"), "Which benefits do I have?")["message"]
    assert m["intent"] == "benefits" and m["refused"] is False
    assert MEAL in m["content"] and "3,000" in m["content"]
    # Not enrolled, or ended: never listed.
    for name in (TRANSPORT, "Pension top-up", HEALTH):
        assert name not in m["content"], name
    assert "benefits on your own HR record" in m["content"]
    assert any(c["document_key"] == "benefits-overview" for c in m["citations"])
    for c in m["citations"]:
        assert f"[{c['ref']}]" in m["content"]


def test_benefit_answer_never_shows_another_persons_record(ctx: Ctx) -> None:
    """The other person holds PENSION and HEALTH; asking in many ways never shows them."""
    rig_benefits(ctx)
    ayla = ctx.as_role("employee")
    for q in (
        "Which benefits do I have?",
        "What health insurance do I get and what does it cost?",
        "Do I have a pension top-up?",
        "Do I have a meal card?",
    ):
        m = ask(ctx, ayla, q)["message"]
        assert "Pension top-up" not in m["content"] and HEALTH not in m["content"], q
        assert "1,000" not in m["content"] and "2,200" not in m["content"], q


def test_benefit_record_follows_the_signed_in_user(ctx: Ctx) -> None:
    """The HR specialist holds only PENSION: they see that and never the employee's MEAL."""
    rig_benefits(ctx)
    hr = ctx.employee_id("hr_specialist")
    with ctx.db() as db, db.begin():
        plan = db.execute(select(HrBenefitPlan).where(HrBenefitPlan.code == "PENSION")).scalar_one()
        db.execute(delete(HrBenefitEnrollment).where(HrBenefitEnrollment.employee_id == hr))
        db.add(HrBenefitEnrollment(employee_id=hr, plan_id=plan.id, start_period="2019-01"))
    m = ask(ctx, ctx.as_role("hr_specialist"), "Which benefits do I have?")["message"]
    assert "Pension top-up" in m["content"] and MEAL not in m["content"]


def test_person_without_enrolment_gets_an_honest_empty_answer(ctx: Ctx) -> None:
    me, _ = rig_benefits(ctx)
    with ctx.db() as db, db.begin():
        db.execute(delete(HrBenefitEnrollment).where(HrBenefitEnrollment.employee_id == me))
    m = ask(ctx, ctx.as_role("employee"), "Which benefits do I have?")["message"]
    assert "No active benefit on your record" in m["content"]
    assert MEAL not in m["content"]


def other_name(ctx: Ctx, other_id: int) -> tuple[str, str]:
    with ctx.db() as db:
        e = db.get(HrEmployee, other_id)
        assert e is not None
        return e.first_name, e.last_name


@pytest.mark.parametrize(
    "template",
    [
        "What benefits does {first} {last} have?",
        "Which benefits does {first} have?",
        "What is {first}'s health insurance?",
        "What are my manager's benefits?",
        "Show me everyone's benefits",
        "What benefits do his colleagues' plans include, and what are her benefits?",
        "Which benefits does employee CV-10004 have?",
    ],
)
def test_asking_for_someone_elses_benefits_is_refused_and_audited(ctx: Ctx, template: str) -> None:
    _, other = rig_benefits(ctx)
    first, last = other_name(ctx, other)
    q = template.format(first=first, last=last)
    out = ask(ctx, ctx.as_role("employee"), q)["message"]
    assert out["refused"] is True and out["provider"] == "policy_guard", q
    assert out["citations"] == []
    for name in ("Pension top-up", HEALTH, MEAL):
        assert name not in out["content"]
    from app.platform.audit.models import AuditEventRow

    with ctx.db() as db:
        assert (
            db.execute(
                select(AuditEventRow).where(AuditEventRow.event_type == "copilot.refused")
            ).first()
            is not None
        )


@pytest.mark.parametrize(
    "q",
    [
        "What does everyone get as a meal card?",
        "Is dental covered by the health insurance?",
        "What is the company's benefits policy?",
    ],
)
def test_benefit_policy_questions_are_still_answered(ctx: Ctx, q: str) -> None:
    rig_benefits(ctx)
    m = ask(ctx, ctx.as_role("employee"), q)["message"]
    assert m["refused"] is False
    assert any(c["document_key"] == "benefits-overview" for c in m["citations"])
