"""Recruitment and workforce allocation recommendations (FR-DECISION-007/008, PDF §4.2.3).

Both run on the real adapters wired in ``app/container.py``: Module 2's stored CV screening
for recruitment, Module 3's skill targets and supply for allocation.
"""

from __future__ import annotations

import dataclasses
from collections import Counter
from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update

from app.modules.analytics.models import PaSkillTarget
from app.modules.core_hr.models import HrEmployee
from app.modules.experience.decision import scoring
from app.modules.experience.decision.scoring import PROTECTED_ATTRIBUTES
from app.modules.talent.models import TaEmployeeSkill
from app.modules.talent.ports import ScreenedApplicationDTO, ScreeningTermDTO
from app.modules.talent.recruiting.models import TaApplication, TaRequisition
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx

API = "/api/v1/decision"
ATS = "/api/v1/talent/recruiting"
CV = "Senior engineer. Python and Postgres services, mentoring a team of four."
PAY_WORDS = ("salary", "pay", "wage", "cost", "compensation", "bonus")


# --- Helpers ----------------------------------------------------------------------------


def _denials(ctx: Ctx, reason: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        rows = db.execute(
            select(AuditEventRow).where(AuditEventRow.event_type == "access.denied")
        ).scalars()
        return [e for e in rows if (e.details or {}).get("reason") == reason]


def _events(ctx: Ctx) -> set[str]:
    with ctx.db() as db:
        return {e.event_type for e in db.execute(select(AuditEventRow)).scalars()}


def _requisition(ctx: Ctx, manager: TestClient, admin: TestClient) -> int:
    mgr = ctx.employee_id("manager")
    with ctx.db() as db:
        dept = db.execute(select(HrEmployee.department_id).where(HrEmployee.id == mgr)).scalar_one()
    body = {
        "title": "Senior backend engineer",
        "department_id": dept,
        "hiring_manager_employee_id": mgr,
        "headcount": 1,
        "visibility": "external",
        "skills": [
            {"skill_key": "python", "min_level": 4, "weight": 4, "required": True},
            {"skill_key": "sql", "min_level": 3, "weight": 2, "required": False},
        ],
        "keywords": [{"term": "kubernetes", "weight": 2}],
    }
    r = ctx.post(manager, f"{ATS}/requisitions", body)
    assert r.status_code == 201, r.text
    req_id = r.json()["id"]
    assert ctx.post(manager, f"{ATS}/requisitions/{req_id}/submit").status_code == 200
    assert ctx.post(admin, f"{ATS}/requisitions/{req_id}/approve").status_code == 200
    return int(req_id)


def _apply(
    ctx: Ctx, hr: TestClient, req_id: int, name: str, email: str, source: str, cv: str
) -> int:
    c = ctx.post(hr, f"{ATS}/candidates", {"display_name": name, "email": email, "source": source})
    assert c.status_code == 201, c.text
    a = ctx.post(
        hr,
        f"{ATS}/applications",
        {"candidate_id": c.json()["id"], "requisition_id": req_id, "cv_text": cv},
    )
    assert a.status_code == 201, a.text
    return int(a.json()["id"])


def _screen(ctx: Ctx, hr: TestClient, app_id: int) -> float:
    r = ctx.post(hr, f"{ATS}/applications/{app_id}/screen")
    assert r.status_code == 200, r.text
    return float(r.json()["score"])


def _keys(obj: Any) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in _keys(v)}
    if isinstance(obj, list):
        return {k for v in obj for k in _keys(v)}
    return set()


# --- Recruitment (FR-DECISION-007) ------------------------------------------------------


def _recruitment_setup(ctx: Ctx) -> tuple[int, list[int], TestClient, TestClient]:
    manager, hr = ctx.as_role("manager"), ctx.as_role("hr_specialist")
    req = _requisition(ctx, manager, ctx.as_role("hr_admin"))
    # Same CV, different name, e-mail and source: the identity must not move the score.
    a = _apply(ctx, hr, req, "Nora Brandt", "nora.brandt@mail.example", "referral", CV)
    b = _apply(ctx, hr, req, "Omar Haddad", "omar.haddad@mail.example", "agency", CV)
    c = _apply(
        ctx, hr, req, "Lena Fischer", "lena.f@mail.example", "job_board", "Experienced in SQL."
    )
    d = _apply(ctx, hr, req, "Kai Moreno", "kai.m@mail.example", "other", CV)  # not screened
    assert _screen(ctx, hr, a) == _screen(ctx, hr, b) == 75.0
    assert _screen(ctx, hr, c) == 25.0
    return req, [a, b, c, d], manager, hr


def test_shortlist_ranks_by_module2_screening_with_reasons(ctx: Ctx) -> None:
    req, (a, b, c, d), manager, hr = _recruitment_setup(ctx)
    r = hr.get(f"{API}/requisitions/{req}/shortlist")
    assert r.status_code == 200, r.text
    body = r.json()
    ranked = body["ranked"]
    assert [x["application_id"] for x in ranked] == [a, b, c, d]
    assert [x["rank"] for x in ranked] == [1, 2, 3, 4]
    assert [x["score"] for x in ranked] == [75.0, 75.0, 25.0, None]
    assert ranked[0]["matched"][0] == "Python" and "kubernetes" in ranked[0]["unmatched"]
    assert ranked[2]["missing_required"] == ["Python"]
    assert any("Missing required: Python" in s for s in ranked[2]["reasons"])
    assert ranked[3]["reasons"][0].startswith("Not screened yet")
    assert all(x["reasons"] for x in ranked)
    assert any("suggestion only" in s.lower() for s in body["reasons"])
    # No identity crosses the port: no names, e-mails or sources in the answer.
    text = r.text.lower()
    for word in ("nora", "omar", "lena", "kai", "mail.example", "referral", "agency"):
        assert word not in text
    assert req in {x["id"] for x in hr.get(f"{API}/requisitions").json()}
    # The hiring manager sees the shortlist of their own requisition.
    assert manager.get(f"{API}/requisitions/{req}/shortlist").status_code == 200


def test_protected_or_identity_fields_cannot_change_the_rank() -> None:
    fields = {f.name for f in dataclasses.fields(ScreenedApplicationDTO)}
    fields |= {f.name for f in dataclasses.fields(ScreeningTermDTO)}
    assert not fields & (PROTECTED_ATTRIBUTES | {"name", "display_name", "email", "source"})
    terms = (ScreeningTermDTO("skill", "Python", 4, True, True),)
    same = [
        ScreenedApplicationDTO(7, "applied", 60.0, "kw-1", terms, ()),
        ScreenedApplicationDTO(3, "screening", 60.0, "kw-1", terms, ()),
    ]
    ranked = scoring.rank_applications(same)
    assert [r.application_id for r in ranked] == [3, 7]  # tie: older application first
    assert ranked[0].score == ranked[1].score


def test_recruitment_needs_scope_and_permission(ctx: Ctx) -> None:
    req, _, manager, _ = _recruitment_setup(ctx)
    assert ctx.as_role("employee").get(f"{API}/requisitions").status_code == 403
    assert ctx.as_role("employee").get(f"{API}/requisitions/{req}/shortlist").status_code == 403
    with ctx.db() as db, db.begin():
        db.execute(
            update(TaRequisition)
            .where(TaRequisition.id == req)
            .values(hiring_manager_employee_id=ctx.employee_id("hr_admin"))
        )
    denied = manager.get(f"{API}/requisitions/{req}/shortlist")
    assert denied.status_code == 403
    assert any(e.target == f"requisition:{req}:shortlist" for e in _denials(ctx, "out_of_scope"))
    assert req not in {x["id"] for x in manager.get(f"{API}/requisitions").json()}
    assert (
        ctx.as_role("hr_specialist").get(f"{API}/requisitions/999999/shortlist").status_code == 404
    )


def test_recruitment_recommendation_needs_a_second_person(ctx: Ctx) -> None:
    req, apps, manager, hr = _recruitment_setup(ctx)
    rec = ctx.post(
        manager, f"{API}/staffing-recommendations", {"kind": "recruitment", "requisition_id": req}
    )
    assert rec.status_code == 201, rec.text
    body = rec.json()
    assert body["kind"] == "recruitment" and body["status"] == "proposed"
    assert body["recruitment"]["ranked"][0]["application_id"] == apps[0]
    assert body["reasons"] and body["allocation"] is None
    rid = body["id"]
    # The proposer cannot review it: 403 and a committed access.denied event.
    own = ctx.post(manager, f"{API}/staffing-recommendations/{rid}/review", {"decision": "accept"})
    assert own.status_code == 403
    assert any(e.target == f"recommendation:staffing:{rid}" for e in _denials(ctx, "self_review"))
    assert manager.get(f"{API}/staffing-recommendations").json()[0]["status"] == "proposed"
    ok = ctx.post(
        hr, f"{API}/staffing-recommendations/{rid}/review", {"decision": "accept", "note": "Call"}
    )
    assert ok.status_code == 200 and ok.json()["status"] == "accepted"
    assert ok.json()["reviewed_by"] != ok.json()["created_by"]
    # Accepting moved nobody: every application is still where it was.
    with ctx.db() as db:
        stages = db.execute(select(TaApplication.stage).where(TaApplication.id.in_(apps))).scalars()
        assert set(stages) == {"applied"}
    assert {"recommendation.created", "recommendation.reviewed"} <= _events(ctx)
    assert ctx.as_role("employee").get(f"{API}/staffing-recommendations").status_code == 403


# --- Workforce allocation (FR-DECISION-008) ---------------------------------------------


def _allocation_setup(ctx: Ctx) -> tuple[int, int, int, str, int]:
    """Receiving team R short of a skill, donor team D with spare people, and a team S
    shrunk under k people that also has a target (it must stay hidden)."""
    with ctx.db() as db, db.begin():
        db.execute(delete(PaSkillTarget))
        emps = db.execute(select(HrEmployee.id, HrEmployee.department_id)).all()
        sizes = Counter(d for _, d in emps)
        big = [d for d, n in sizes.most_common() if n >= 5]
        assert len(big) >= 3, sizes
        r_dept, d_dept, s_dept = big[0], big[1], big[2]
        skills = db.execute(select(TaEmployeeSkill)).scalars().all()
        dept_of = dict(emps)
        best: tuple[int, str, int] | None = None
        for key in sorted({s.skill_key for s in skills}):
            for level in (2, 3):
                held = [s for s in skills if s.skill_key == key and s.level >= level]
                in_d = sum(1 for s in held if dept_of.get(s.employee_id) == d_dept)
                in_r = sum(1 for s in held if dept_of.get(s.employee_id) == r_dept)
                if in_d >= 1 and in_r < sizes[r_dept] and (best is None or in_d > best[2]):
                    best = (level, key, in_d)
        assert best is not None
        level, key, _ = best
        now = ctx.clock.now()
        for dept in (r_dept, s_dept):
            db.add(
                PaSkillTarget(
                    department_id=dept,
                    skill_key=key,
                    target_level=level,
                    target_share=Decimal("100"),
                    updated_at=now,
                    updated_by_user_id=1,
                )
            )
        # Shrink S to two people (moved into D), so it falls under k = 5.
        s_people = sorted(e for e, d in emps if d == s_dept)
        db.execute(
            update(HrEmployee).where(HrEmployee.id.in_(s_people[2:])).values(department_id=d_dept)
        )
    return r_dept, d_dept, s_dept, key, level


def test_allocation_turns_a_module3_gap_into_an_explained_suggestion(ctx: Ctx) -> None:
    r_dept, d_dept, s_dept, key, level = _allocation_setup(ctx)
    hr = ctx.as_role("hr_specialist")
    res = hr.get(f"{API}/allocation")
    assert res.status_code == 200, res.text
    options = res.json()
    mine = [o for o in options if o["department_id"] == r_dept and o["skill_key"] == key]
    assert len(mine) == 1
    o = mine[0]
    assert o["people_short"] > 0 and o["target_level"] == level
    assert o["mode"] in ("temporary", "permanent")
    assert d_dept in {d["department_id"] for d in o["donors"]}
    assert all(d["spare"] > 0 for d in o["donors"])
    assert o["reasons"] and any("suggestion only" in s.lower() for s in o["reasons"])
    # Small-group suppression: S has a target but fewer than k people, so it is never shown.
    assert o["min_group_size"] == 5 and o["hidden_departments"] >= 1
    assert all(x["department_id"] != s_dept for x in options)
    assert all(d["department_id"] != s_dept for x in options for d in x["donors"])


def test_allocation_carries_no_pay_and_no_person(ctx: Ctx) -> None:
    _allocation_setup(ctx)
    options = ctx.as_role("hr_admin").get(f"{API}/allocation").json()
    assert options
    keys = _keys(options)
    assert not [k for k in keys if any(w in k.lower() for w in PAY_WORDS)], keys
    assert not keys & {"employee_id", "employee_name", "first_name", "last_name", "work_email"}


def test_allocation_needs_company_scope_and_a_second_reviewer(ctx: Ctx) -> None:
    r_dept, _, _, key, _ = _allocation_setup(ctx)
    manager = ctx.as_role("manager")
    assert manager.get(f"{API}/allocation").status_code == 403
    assert any(e.target == "decision:allocation" for e in _denials(ctx, "out_of_scope"))
    assert ctx.as_role("employee").get(f"{API}/allocation").status_code == 403

    hr = ctx.as_role("hr_specialist")
    none = ctx.post(
        hr,
        f"{API}/staffing-recommendations",
        {"kind": "allocation", "department_id": r_dept, "skill_key": "no_such_skill"},
    )
    assert none.status_code == 404
    rec = ctx.post(
        hr,
        f"{API}/staffing-recommendations",
        {"kind": "allocation", "department_id": r_dept, "skill_key": key},
    )
    assert rec.status_code == 201, rec.text
    body = rec.json()
    assert body["kind"] == "allocation" and body["allocation"]["skill_key"] == key
    assert not [k for k in _keys(body) if any(w in k.lower() for w in PAY_WORDS)]
    rid = body["id"]
    own = ctx.post(hr, f"{API}/staffing-recommendations/{rid}/review", {"decision": "accept"})
    assert own.status_code == 403
    assert any(e.target == f"recommendation:staffing:{rid}" for e in _denials(ctx, "self_review"))
    out = ctx.post(manager, f"{API}/staffing-recommendations/{rid}/review", {"decision": "accept"})
    assert out.status_code == 403
    admin = ctx.as_role("hr_admin")
    no_note = ctx.post(
        admin, f"{API}/staffing-recommendations/{rid}/review", {"decision": "dismiss"}
    )
    assert no_note.status_code == 422
    done = ctx.post(
        admin,
        f"{API}/staffing-recommendations/{rid}/review",
        {"decision": "dismiss", "note": "Team D is mid-release."},
    )
    assert done.json()["status"] == "dismissed"
    listed = admin.get(f"{API}/staffing-recommendations", params={"kind": "allocation"}).json()
    assert [x["id"] for x in listed] == [rid]
    assert rid not in {x["id"] for x in manager.get(f"{API}/staffing-recommendations").json()}
