"""Decision support (FR-DECISION-001…005, PDF §4.2.3)."""

from __future__ import annotations

from sqlalchemy import select

from app.main import create_app
from app.modules.experience.decision.scoring import PROTECTED_ATTRIBUTES
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

API = "/api/v1/decision"
ROLE = "senior_software_engineer"


def test_employee_sees_own_skills_and_self_analysis(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    skills = ayla.get(f"{API}/me/skills").json()
    assert skills and all(1 <= s["level"] <= 5 for s in skills)
    a = ayla.get(f"{API}/me/analysis", params={"role_key": ROLE}).json()
    assert a["employee_name"] == "Ayla Demir"
    assert round(sum(c["points"] for c in a["breakdown"]), 1) == a["score"]
    assert round(sum(c["max_points"] for c in a["breakdown"]), 1) == 100.0
    gaps = {c["skill_key"] for c in a["breakdown"] if c["gap"] > 0}
    assert {c["skill_key"] for c in a["courses"]} <= gaps  # every course cites a gap
    # Employees cannot analyse anyone else.
    other = ctx.employee_id("manager")
    assert (
        ayla.get(f"{API}/employees/{other}/analysis", params={"role_key": ROLE}).status_code == 403
    )


def test_manager_scope_is_the_reporting_line(ctx: Ctx) -> None:
    mert = ctx.as_role("manager")
    report = ctx.employee_id("employee")
    stranger = ctx.employee_id("hr_specialist")
    assert (
        mert.get(f"{API}/employees/{report}/analysis", params={"role_key": ROLE}).status_code == 200
    )
    denied = mert.get(f"{API}/employees/{stranger}/analysis", params={"role_key": ROLE})
    assert denied.status_code == 403
    with ctx.db() as db:
        ev = (
            db.execute(select(AuditEventRow).where(AuditEventRow.event_type == "access.denied"))
            .scalars()
            .all()
        )
        assert any(e.details.get("reason") == "out_of_scope" for e in ev)
    matches = mert.get(f"{API}/roles/{ROLE}/matches").json()
    assert {m["employee_id"] for m in matches} <= set(_team(ctx))
    scores = [m["score"] for m in matches]
    assert scores == sorted(scores, reverse=True)


def _team(ctx: Ctx) -> list[int]:
    from app.modules.core_hr.adapters import SqlCoreHRDirectory

    with ctx.db() as db:
        return list(SqlCoreHRDirectory(db).reports_of(ctx.employee_id("manager")))


def test_hr_matches_across_the_company(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    matches = hr.get(f"{API}/roles/{ROLE}/matches", params={"limit": 5}).json()
    assert len(matches) == 5
    assert all("explanation" in m and m["explanation"].startswith("Score") for m in matches)


def test_recommendations_need_human_review(ctx: Ctx) -> None:
    mert = ctx.as_role("manager")
    ayla_id = ctx.employee_id("employee")
    rec = ctx.post(
        mert,
        f"{API}/recommendations",
        {"employee_id": ayla_id, "role_key": ROLE, "kind": "development"},
    )
    assert rec.status_code == 201 and rec.json()["status"] == "proposed"
    rid = rec.json()["id"]
    # Dismissing needs a reason.
    hr = ctx.as_role("hr_specialist")
    no_reason = ctx.post(hr, f"{API}/recommendations/{rid}/review", {"decision": "dismiss"})
    assert no_reason.status_code == 422
    # A different, authorised person reviews: the proposer cannot (see test below).
    ok = ctx.post(
        hr, f"{API}/recommendations/{rid}/review", {"decision": "accept", "note": "Plan Q1"}
    )
    assert ok.json()["status"] == "accepted"
    assert ok.json()["reviewed_by"] != ok.json()["created_by"] == "Mert Kaya"
    twice = ctx.post(
        hr, f"{API}/recommendations/{rid}/review", {"decision": "dismiss", "note": "x"}
    )
    assert twice.status_code == 409
    # Out-of-scope reviewers are denied; employees lack the permission.
    hr_admin_rec = ctx.post(
        ctx.as_role("hr_admin"),
        f"{API}/recommendations",
        {"employee_id": ctx.employee_id("hr_specialist"), "role_key": ROLE, "kind": "role_match"},
    ).json()
    assert (
        ctx.post(
            mert, f"{API}/recommendations/{hr_admin_rec['id']}/review", {"decision": "accept"}
        ).status_code
        == 403
    )
    assert ctx.as_role("employee").get(f"{API}/recommendations").status_code == 403
    listed = {r["id"] for r in mert.get(f"{API}/recommendations").json()}
    assert rid in listed and hr_admin_rec["id"] not in listed
    with ctx.db() as db:
        types = {e.event_type for e in db.execute(select(AuditEventRow)).scalars()}
    assert {"recommendation.created", "recommendation.reviewed"} <= types


def test_role_profiles_are_configurable_by_hr_admin_only(ctx: Ctx) -> None:
    body = {
        "key": "data_engineer",
        "title": "Data engineer",
        "skills": [
            {"skill_key": "sql", "level": 4, "weight": 5},
            {"skill_key": "python", "level": 3, "weight": 3},
        ],
    }
    assert ctx.put(ctx.as_role("hr_specialist"), f"{API}/roles", body).status_code == 403
    admin = ctx.as_role("hr_admin")
    assert ctx.put(admin, f"{API}/roles", body).status_code == 200
    unknown = {**body, "skills": [{"skill_key": "astrology", "level": 3, "weight": 1}]}
    assert ctx.put(admin, f"{API}/roles", unknown).status_code == 422
    assert "data_engineer" in {r["key"] for r in admin.get(f"{API}/roles").json()}


def test_no_protected_attribute_in_any_decision_input_schema(ctx: Ctx) -> None:
    spec = create_app(ctx.settings).openapi()
    schemas = spec["components"]["schemas"]
    inputs = ["RoleIn", "RoleSkill", "ProposeIn", "ReviewIn"]
    for name in inputs:
        props = set(schemas[name]["properties"])
        assert not props & PROTECTED_ATTRIBUTES, name
    for path, ops in spec["paths"].items():
        if path.startswith("/api/v1/decision"):
            for op in ops.values():
                params = {p["name"] for p in op.get("parameters", [])}
                assert not params & PROTECTED_ATTRIBUTES, path


def _propose(ctx: Ctx, proposer: str, subject: str) -> dict:
    r = ctx.post(
        ctx.as_role(proposer),
        f"{API}/recommendations",
        {"employee_id": ctx.employee_id(subject), "role_key": ROLE, "kind": "development"},
    )
    assert r.status_code == 201, r.text
    return r.json()


def test_proposer_cannot_review_their_own_recommendation(ctx: Ctx) -> None:
    """Human oversight must be a second person (FR-DECISION-004)."""
    mert = ctx.as_role("manager")
    rid = _propose(ctx, "manager", "employee")["id"]
    for decision in ({"decision": "accept"}, {"decision": "dismiss", "note": "no"}):
        r = ctx.post(mert, f"{API}/recommendations/{rid}/review", decision)
        assert r.status_code == 403
    with ctx.db() as db:
        denied = [
            e
            for e in db.execute(
                select(AuditEventRow).where(AuditEventRow.event_type == "access.denied")
            ).scalars()
            if e.details.get("reason") == "self_review"
        ]
    assert len(denied) == 2  # committed even though the request raised
    still = {r["id"]: r for r in mert.get(f"{API}/recommendations").json()}
    assert still[rid]["status"] == "proposed" and still[rid]["reviewed_by"] is None
    # Someone else with authority still can.
    ok = ctx.post(
        ctx.as_role("hr_admin"), f"{API}/recommendations/{rid}/review", {"decision": "accept"}
    )
    assert ok.status_code == 200 and ok.json()["status"] == "accepted"


def test_hr_proposer_cannot_review_own_recommendation_either(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    rid = _propose(ctx, "hr_specialist", "employee")["id"]
    assert (
        ctx.post(hr, f"{API}/recommendations/{rid}/review", {"decision": "accept"}).status_code
        == 403
    )
