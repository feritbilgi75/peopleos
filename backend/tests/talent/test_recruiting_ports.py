"""Module 2 recruiting ports (RecruitingFacts, RecruitingPipeline) and the demo seed.

The ports are read models for Module 3. They return ids, dates and counts only. The seed
tests build a second database so they can compare runs without touching the fixture's data.
"""

from __future__ import annotations

import dataclasses
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.db import build_engine, build_session_factory
from app.models_registry import metadata
from app.modules.core_hr.models import HrCompensation, HrEmployee
from app.modules.talent import ports as ta_ports
from app.modules.talent.models import TaEmployeeSkill
from app.modules.talent.recruiting import models as m
from app.modules.talent.recruiting.screening import KeywordTerm, SkillTerm, screen
from app.modules.talent.recruiting.vocabulary import DEFAULT_SYNONYMS
from app.platform.identity.passwords import PasswordHasher
from app.seed import seed
from tests.conftest import Ctx
from tests.talent.test_recruiting_api import (
    API,
    _advance,
    _apply,
    _candidate,
    _decide,
    _move,
    _open_requisition,
)


def _facts(ctx: Ctx) -> Any:
    db = ctx.db()
    return db, ctx.client.app.state.container.ports.recruiting_facts(db)


def _pipeline(ctx: Ctx) -> Any:
    db = ctx.db()
    return db, ctx.client.app.state.container.ports.recruiting_pipeline(db)


# --- Ports ------------------------------------------------------------------------------


def test_pipeline_counts_follow_the_stage_history(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, hr_admin: TestClient
) -> None:
    rid = _open_requisition(ctx, hiring_manager, hr_admin)
    first = _apply(ctx, hr, rid, _candidate(ctx, hr, "Port One", "one@mail.example"))
    _apply(ctx, hr, rid, _candidate(ctx, hr, "Port Two", "two@mail.example"))
    day1 = ctx.clock.now().date()
    ctx.clock.advance(timedelta(days=1))
    ctx.login("hr_specialist", hr)  # the session expired with the clock
    assert _move(ctx, hr, first, "screening").status_code == 200
    day2 = ctx.clock.now().date()

    def counts(as_of: Any) -> dict[str, int]:
        db, facts = _facts(ctx)
        with db:
            rows = facts.pipeline(as_of=as_of)
        return {r.stage: r.count for r in rows if r.requisition_id == rid}

    assert counts(day1) == {"applied": 2}
    assert counts(day2) == {"applied": 1, "screening": 1}
    assert counts(day1 - timedelta(days=1)) == {}  # nobody had applied yet
    db, facts = _facts(ctx)
    with db:
        dept = facts.pipeline(as_of=day2)[0].department_id
        assert all(r.department_id == dept for r in facts.pipeline(as_of=day2, department_id=dept))
        assert facts.pipeline(as_of=day2, department_id=-1) == []


def test_hires_and_open_headcount(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, hr_admin: TestClient
) -> None:
    rid = _open_requisition(ctx, hiring_manager, hr_admin, headcount=2)
    app_id = _apply(ctx, hr, rid, _candidate(ctx, hr, "Port Hire", "hire@mail.example"))
    applied_on = ctx.clock.now().date()
    ctx.clock.advance(timedelta(days=9))
    ctx.login("hr_specialist", hr)  # sessions expire with the clock
    ctx.login("manager", hiring_manager)
    _advance(ctx, hr, app_id, "offer")
    assert _decide(ctx, hiring_manager, app_id).status_code == 200
    decided_on = ctx.clock.now().date()
    db, facts = _facts(ctx)
    with db:
        mine = [
            h for h in facts.hires(since=applied_on, until=decided_on) if h.application_id == app_id
        ]
        assert len(mine) == 1
        hire = mine[0]
        assert (hire.requisition_id, hire.internal, hire.source) == (rid, False, "referral")
        assert (hire.applied_on, hire.decided_on, hire.days_to_hire) == (applied_on, decided_on, 9)
        after = facts.hires(
            since=decided_on + timedelta(days=1), until=decided_on + timedelta(days=5)
        )
        assert app_id not in [h.application_id for h in after]
        open_now = {r: left for r, _d, left in facts.open_requisitions(as_of=decided_on)}
        assert open_now[rid] == 1  # headcount 2, one hired
        before_hire = {r: left for r, _d, left in facts.open_requisitions(as_of=applied_on)}
        assert before_hire[rid] == 2


def test_requisition_pipeline_read_model(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, hr_admin: TestClient
) -> None:
    rid = _open_requisition(ctx, hiring_manager, hr_admin)
    cancelled = _open_requisition(ctx, hiring_manager, hr_admin, title="Cancelled role")
    apps = [
        _apply(ctx, hr, rid, _candidate(ctx, hr, f"R {i}", f"r{i}@mail.example")) for i in range(3)
    ]
    _advance(ctx, hr, apps[0], "offer")
    _advance(ctx, hr, apps[1], "offer")
    assert _decide(ctx, hiring_manager, apps[0]).status_code == 200  # headcount 1: filled
    assert (
        ctx.post(hr, f"{API}/requisitions/{cancelled}/status", {"status": "cancelled"}).status_code
        == 200
    )
    today = ctx.clock.now().date()
    db, port = _pipeline(ctx)
    with db:
        rows = {r.id: r for r in port.requisitions(start=today - timedelta(days=30), end=today)}
        assert (rows[rid].applicants, rows[rid].offers_made, rows[rid].offers_accepted) == (3, 2, 1)
        assert rows[rid].filled_on == today and rows[rid].cancelled_on is None
        assert rows[cancelled].cancelled_on == today and rows[cancelled].filled_on is None
        assert rows[rid].opened_on == today
        # A window after the close date no longer lists them.
        later = today + timedelta(days=5)
        assert rid not in {
            r.id for r in port.requisitions(start=later, end=later + timedelta(days=9))
        }


def test_port_rows_carry_no_personal_data() -> None:
    banned = {
        "name",
        "display_name",
        "email",
        "cv_text",
        "notes",
        "ratings",
        "candidate_id",
        "reason",
    }
    for dto in (ta_ports.HireDTO, ta_ports.StageCountDTO, ta_ports.RequisitionDTO):
        assert not ({f.name for f in dataclasses.fields(dto)} & banned)


# --- Seed -------------------------------------------------------------------------------


def _seed_db(employees: int) -> Any:
    engine = build_engine("sqlite+pysqlite:///:memory:")
    metadata.create_all(engine)
    with build_session_factory(engine)() as db, db.begin():
        seed(db, employees=employees, password="x" * 12, hasher=PasswordHasher(n=2**10), year=2026)
    return engine


def _dump(engine: Any, *models: Any) -> list[list[tuple[Any, ...]]]:
    out = []
    with build_session_factory(engine)() as db:
        for model in models:
            cols = [c for c in model.__table__.columns]
            out.append(
                [
                    tuple(r)
                    for r in db.execute(
                        select(*cols).order_by(*model.__table__.primary_key.columns)
                    )
                ]
            )
    return out


def test_seed_is_deterministic() -> None:
    first, second = _seed_db(40), _seed_db(40)
    models = (m.TaRequisition, m.TaCandidate, m.TaApplication, m.TaApplicationEvent, m.TaInterview,
              m.TaInterviewFeedback, m.TaHireDecision, m.TaScreeningResult)  # fmt: skip
    assert _dump(first, *models) == _dump(second, *models)
    first.dispose()
    second.dispose()


def test_seed_does_not_shift_existing_values(monkeypatch: pytest.MonkeyPatch) -> None:
    with_recruiting = _seed_db(40)
    monkeypatch.setattr("app.modules.talent.seed_m2.seed_recruiting", lambda *a, **k: None)
    without = _seed_db(40)
    existing = (HrEmployee, HrCompensation, TaEmployeeSkill)
    assert _dump(with_recruiting, *existing) == _dump(without, *existing)
    with build_session_factory(without)() as db:
        assert db.execute(select(func.count()).select_from(m.TaRequisition)).scalar_one() == 0
    with_recruiting.dispose()
    without.dispose()


def test_seed_size_follows_the_organisation() -> None:
    small, larger = _seed_db(40), _seed_db(240)
    counts = []
    for engine in (small, larger):
        with build_session_factory(engine)() as db:
            counts.append(
                db.execute(select(func.count()).select_from(m.TaRequisition)).scalar_one()
            )
    assert counts == [12, 24]
    small.dispose()
    larger.dispose()


def test_seed_history_covers_twelve_to_twenty_four_months(ctx: Ctx) -> None:
    today = datetime.now(UTC).date()
    with ctx.db() as db:
        opened = [
            o.date()
            for (o,) in db.execute(
                select(m.TaRequisition.opened_at).where(m.TaRequisition.opened_at.is_not(None))
            )
        ]
        statuses = set(db.execute(select(m.TaRequisition.status)).scalars())
    assert (today - min(opened)).days >= 365
    assert (today - min(opened)).days <= 24 * 31
    assert {"open", "closed"} <= statuses


def test_seed_rows_are_consistent(ctx: Ctx) -> None:
    with ctx.db() as db:
        apps = db.execute(select(m.TaApplication)).scalars().all()
        events: dict[int, list[m.TaApplicationEvent]] = {}
        for e in db.execute(
            select(m.TaApplicationEvent).order_by(m.TaApplicationEvent.id)
        ).scalars():
            events.setdefault(e.application_id, []).append(e)
        decisions = {d.application_id: d for d in db.execute(select(m.TaHireDecision)).scalars()}
        reqs = {r.id: r for r in db.execute(select(m.TaRequisition)).scalars()}
        emails = list(db.execute(select(m.TaCandidate.email)).scalars())
        hires_per_req: dict[int, int] = {}
        for app in apps:
            # Each application has a history that starts with "applied" and ends at its stage.
            history = events[app.id]
            assert history[0].from_stage is None and history[0].to_stage == "applied"
            assert history[-1].to_stage == app.stage
            assert all(a.at.date() <= b.at.date() for a, b in pairwise(history))
            if app.stage == "hired":
                assert decisions[app.id].outcome == "hire" and decisions[app.id].start_date
                hires_per_req[app.requisition_id] = hires_per_req.get(app.requisition_id, 0) + 1
            assert reqs[app.requisition_id].opened_at is not None
        for rid, n in hires_per_req.items():
            assert n <= reqs[rid].headcount
        for r in reqs.values():
            if r.status in ("draft", "pending"):
                assert r.opened_at is None
            if r.status in ("closed", "cancelled"):
                assert r.closed_at is not None and r.closed_at >= r.opened_at  # type: ignore[operator]
        assert emails and all(e.endswith("@candidates.example") for e in emails)
        ratings = db.execute(select(m.TaInterviewFeedback.ratings)).scalars().all()
        assert ratings and all(
            set(r) == {"technical", "communication", "collaboration", "motivation"} for r in ratings
        )


def test_seeded_screening_scores_match_the_real_function(ctx: Ctx) -> None:
    with ctx.db() as db:
        row = db.execute(
            select(m.TaScreeningResult).order_by(m.TaScreeningResult.id).limit(1)
        ).scalar_one()
        app = db.get(m.TaApplication, row.application_id)
        assert app is not None
        skills = (
            db.execute(
                select(m.TaRequisitionSkill).where(
                    m.TaRequisitionSkill.requisition_id == app.requisition_id
                )
            )
            .scalars()
            .all()
        )
        words = (
            db.execute(
                select(m.TaRequisitionKeyword).where(
                    m.TaRequisitionKeyword.requisition_id == app.requisition_id
                )
            )
            .scalars()
            .all()
        )
        from app.modules.talent.models import TaSkill

        names = {s.key: s.name for s in db.execute(select(TaSkill)).scalars()}
    again = screen(
        app.cv_text,
        [
            SkillTerm(
                s.skill_key,
                names[s.skill_key],
                tuple(DEFAULT_SYNONYMS.get(s.skill_key, [])),
                s.weight,
                s.required,
            )
            for s in skills
        ],
        [KeywordTerm(k.term, k.weight) for k in words],
    )
    assert again.score == row.score
    assert sorted(t.label for t in again.terms) == sorted(
        t["label"] for t in row.explanation["terms"]
    )
