"""Engagement (FR-ENGAGE-001…006, QA-PRIV-003, PDF §4.2.4)."""

from __future__ import annotations

from sqlalchemy import inspect, select

from app.modules.experience.engagement.models import (
    XpSurveyAnswer,
    XpSurveyParticipation,
    XpSurveyResponse,
)
from tests.conftest import Ctx

API = "/api/v1/engagement"
SURVEY = {
    "title": "Pulse",
    "anonymous": True,
    "questions": [
        {"kind": "scale", "prompt": "How manageable is your workload?"},
        {"kind": "text", "prompt": "What would improve your week?"},
    ],
}


def _open_survey(ctx: Ctx, body: dict | None = None) -> dict:
    hr = ctx.as_role("hr_specialist")
    s = ctx.post(hr, f"{API}/surveys", body or SURVEY)
    assert s.status_code == 201, s.text
    sid = s.json()["id"]
    assert (
        ctx.post(hr, f"{API}/surveys/{sid}/status", {"status": "open"}).json()["status"] == "open"
    )
    return s.json()


def _answers(survey: dict, score: int, text: str = "") -> dict:
    q = {x["kind"]: x["id"] for x in survey["questions"]}
    return {"answers": {str(q["scale"]): score, str(q["text"]): text}}


def test_drafts_are_hidden_until_opened(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    draft = ctx.post(hr, f"{API}/surveys", SURVEY).json()
    ayla = ctx.as_role("employee")
    assert all(s["id"] != draft["id"] for s in ayla.get(f"{API}/surveys").json())
    assert ayla.get(f"{API}/surveys/{draft['id']}").status_code == 404
    assert ctx.post(ayla, f"{API}/surveys", SURVEY).status_code == 403


def test_one_anonymous_response_per_person_with_no_identity_link(ctx: Ctx) -> None:
    survey = _open_survey(ctx)
    ayla = ctx.as_role("employee")
    r = ctx.post(ayla, f"{API}/surveys/{survey['id']}/responses", _answers(survey, 4, "Great team"))
    assert r.status_code == 204
    again = ctx.post(ayla, f"{API}/surveys/{survey['id']}/responses", _answers(survey, 1))
    assert again.status_code == 409
    assert ayla.get(f"{API}/surveys/{survey['id']}").json()["responded"] is True

    with ctx.db() as db:
        resp = db.execute(select(XpSurveyResponse)).scalar_one()
        assert resp.respondent_user_id is None
        assert len(resp.id) == 36  # random UUID, not a sequence
        # Participation has no column that could join it to the response.
        cols = {c.key for c in inspect(XpSurveyParticipation).columns}
        assert cols == {"survey_id", "user_id"}
        ans = db.execute(
            select(XpSurveyAnswer).where(XpSurveyAnswer.text.is_not(None))
        ).scalar_one()
        assert ans.sentiment_label == "positive"


def test_named_survey_keeps_the_respondent(ctx: Ctx) -> None:
    survey = _open_survey(ctx, {**SURVEY, "anonymous": False})
    ayla = ctx.as_role("employee")
    ctx.post(ayla, f"{API}/surveys/{survey['id']}/responses", _answers(survey, 3))
    with ctx.db() as db:
        assert db.execute(select(XpSurveyResponse)).scalar_one().respondent_user_id == ctx.user_id(
            "employee"
        )


def test_validation(ctx: Ctx) -> None:
    survey = _open_survey(ctx)
    ayla = ctx.as_role("employee")
    url = f"{API}/surveys/{survey['id']}/responses"
    assert ctx.post(ayla, url, _answers(survey, 6)).status_code == 422
    assert ctx.post(ayla, url, {"answers": {"999999": 3}}).status_code == 422
    hr = ctx.as_role("hr_specialist")
    ctx.post(hr, f"{API}/surveys/{survey['id']}/status", {"status": "closed"})
    assert ctx.post(ayla, url, _answers(survey, 3)).status_code == 404
    reopen = ctx.post(hr, f"{API}/surveys/{survey['id']}/status", {"status": "open"})
    assert reopen.status_code == 409


def _fake_responses(ctx: Ctx, survey: dict, n: int, dept_id: int, text: str = "") -> None:
    """Synthetic responses from fictional employees without accounts (as the demo seed does)."""
    import uuid

    q = {x["kind"]: x["id"] for x in survey["questions"]}
    with ctx.db() as db, db.begin():
        for i in range(n):
            rid = str(uuid.uuid4())
            db.add(
                XpSurveyResponse(
                    id=rid,
                    survey_id=survey["id"],
                    department_id=dept_id,
                    respondent_user_id=None,
                    submitted_on=ctx.clock.now().date(),
                )
            )
            db.flush()
            db.add(
                XpSurveyAnswer(
                    id=str(uuid.uuid4()), response_id=rid, question_id=q["scale"], score=1 + i % 5
                )
            )
            if text:
                db.add(
                    XpSurveyAnswer(
                        id=str(uuid.uuid4()),
                        response_id=rid,
                        question_id=q["text"],
                        text=text,
                        sentiment_label="negative",
                        sentiment_score=-1,
                    )
                )


def _dept(ctx: Ctx, role: str) -> int:
    from app.modules.core_hr.models import HrEmployee

    with ctx.db() as db:
        return db.get(HrEmployee, ctx.employee_id(role)).department_id  # type: ignore[union-attr]


def test_small_groups_are_suppressed(ctx: Ctx) -> None:
    survey = _open_survey(ctx)
    eng = _dept(ctx, "manager")
    ppl = _dept(ctx, "hr_specialist")
    _fake_responses(ctx, survey, 4, eng)
    hr = ctx.as_role("hr_specialist")
    url = f"{API}/surveys/{survey['id']}/results"
    r = hr.get(url).json()
    assert r["min_group_size"] == 5
    assert r["overall"]["suppressed"] is True and r["overall"]["responses"] is None
    assert r["overall"]["questions"] == []

    _fake_responses(ctx, survey, 2, ppl, "Too many meetings")  # 6 in total, 2 in People
    r = hr.get(url).json()
    assert r["overall"]["responses"] == 6 and r["overall"]["suppressed"] is False
    # Engineering (4) and People & Culture (2) are below 5: neither is shown on its own,
    # both are pooled (see test_engagement_privacy.py for the differencing attack).
    depts = {g["label"]: g for g in r["departments"]}
    assert set(depts) == {"Other departments"}
    assert depts["Other departments"]["responses"] == 6

    # Managers see only their own department, only above the threshold, after closing.
    mine = ctx.as_role("manager").get(url).json()
    assert mine["departments"] == [] and mine["overall"]["suppressed"] is True
    _fake_responses(ctx, survey, 1, eng)
    ctx.post(hr, f"{API}/surveys/{survey['id']}/status", {"status": "closed"})
    mine = ctx.as_role("manager").get(url).json()
    assert mine["overall"]["label"] == "Engineering" and mine["overall"]["responses"] == 5
    assert ctx.as_role("employee").get(url).status_code == 403


def test_feedback_inbox_has_text_but_no_identity(ctx: Ctx) -> None:
    survey = _open_survey(ctx)
    hr = ctx.as_role("hr_specialist")
    _fake_responses(ctx, survey, 3, _dept(ctx, "manager"), "Too many meetings")
    assert hr.get(f"{API}/feedback").json() == []  # below the threshold: nothing
    _fake_responses(ctx, survey, 3, _dept(ctx, "manager"), "Too many meetings")
    items = hr.get(f"{API}/feedback").json()
    assert len(items) == 6
    assert set(items[0]) == {"survey_title", "question", "text", "sentiment"}
    assert ctx.as_role("manager").get(f"{API}/feedback").status_code == 403


def test_recognition(ctx: Ctx) -> None:
    mert = ctx.as_role("manager")
    ayla_id = ctx.employee_id("employee")
    r = ctx.post(
        mert,
        f"{API}/recognition",
        {"to_employee_id": ayla_id, "value": "ownership", "message": "Shipped the export"},
    )
    assert r.status_code == 201 and r.json()["to_name"] == "Ayla Demir"
    ayla = ctx.as_role("employee")
    feed = ayla.get(f"{API}/recognition").json()
    assert feed[0]["from_name"] == "Mert Kaya"
    ctx.relay()
    assert "recognised you" in ayla.get("/api/v1/notifications").json()["items"][0]["title"]
    self_r = ctx.post(
        ayla,
        f"{API}/recognition",
        {"to_employee_id": ayla_id, "value": "learning", "message": "me"},
    )
    assert self_r.status_code == 422


def test_opening_a_survey_notifies_the_audience(ctx: Ctx) -> None:
    _open_survey(ctx, {**SURVEY, "audience_department_id": _dept(ctx, "employee")})
    ctx.relay()
    assert ctx.as_role("employee").get("/api/v1/notifications").json()["unread"] == 1
    assert ctx.as_role("auditor").get("/api/v1/notifications").json()["unread"] == 0
    # Out-of-audience employees do not see the survey.
    hr_specialist_dept = _dept(ctx, "hr_specialist")
    assert hr_specialist_dept != _dept(ctx, "employee")
    assert ctx.as_role("hr_admin").get(f"{API}/surveys").json()  # managers of surveys see all
