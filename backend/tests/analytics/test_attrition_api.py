"""Attrition API (FR-ANALYTICS-303, MODULE3_PLAN.md section 3.3) against the port fakes.

The container's ports are swapped for the in-memory fakes in ``tests/analytics/fakes.py``,
so the tests run on a known workforce. The company is ``ClearSignalWorkforce``: synthetic,
with a planted exit rule. Logins and audit rows use the normal seeded database.
"""

from __future__ import annotations

import logging
import math
import random
from collections.abc import Iterator
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError

from app.core.clock import FrozenClock
from app.modules.analytics.attrition import service as attrition_service
from app.modules.analytics.attrition.features import FEATURES
from app.modules.analytics.attrition.ml import AUC_FLOOR
from app.modules.analytics.attrition.repository import AttritionRepository
from app.modules.analytics.attrition.seed import seed_attrition
from app.modules.analytics.attrition.service import AttritionService, Sources
from app.modules.analytics.models import PaModelRun, PaRiskReview, PaRiskScore
from app.modules.analytics.support import AuditedDenial
from app.modules.core_hr.ports import EmploymentSpellDTO
from app.platform.audit.models import AuditEventRow
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal, Role
from tests.analytics.fakes import TINY_DEPARTMENT, TODAY, FakePorts
from tests.analytics.test_attrition_data import clear_workforce
from tests.conftest import Ctx

API = "/api/v1/analytics/attrition"
SCORE_EVENTS = (
    "attrition.model_trained",
    "attrition.model_activated",
    "attrition.scores_listed",
    "attrition.score_viewed",
    "attrition.review_recorded",
    "analytics.risk_viewed",
)


@pytest.fixture
def fp(ctx: Ctx) -> Iterator[FakePorts]:
    fakes = FakePorts(clear_workforce())
    container = ctx.client.app.state.container
    original = container.ports
    container.ports = fakes.ports()
    yield fakes
    container.ports = original


def _train(ctx: Ctx, c: TestClient) -> dict[str, Any]:
    r = ctx.post(c, f"{API}/models")
    assert r.status_code == 201, r.text
    return r.json()


def _active(ctx: Ctx) -> tuple[TestClient, dict[str, Any]]:
    admin = ctx.as_role("hr_admin")
    run = _train(ctx, admin)
    r = ctx.post(admin, f"{API}/models/{run['id']}/activate")
    assert r.status_code == 200, r.text
    return admin, r.json()


def _events(ctx: Ctx, event_type: str) -> list[AuditEventRow]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(AuditEventRow).where(AuditEventRow.event_type == event_type)
            ).scalars()
        )


def _scores(ctx: Ctx) -> list[PaRiskScore]:
    with ctx.db() as db:
        return list(db.execute(select(PaRiskScore)).scalars())


def _set_auc(ctx: Ctx, run_id: int, auc: float) -> None:
    with ctx.db() as db, db.begin():
        run = db.get(PaModelRun, run_id)
        assert run is not None
        run.metrics = {**run.metrics, "auc": auc}


# --- Training and the model run -----------------------------------------------------------


def test_model_run_is_labelled_synthetic(ctx: Ctx, fp: FakePorts) -> None:
    run = _train(ctx, ctx.as_role("hr_admin"))
    assert run["status"] == "candidate" and run["data_label"] == "synthetic"
    assert run["algorithm"] == "logistic_regression_gd"
    assert "synthetic" in run["notice"].lower()
    assert run["n_train"] > 0 and run["n_test"] > 0
    m = run["metrics"]
    for key in ("accuracy", "precision", "recall", "f1", "auc", "base_rate", "calibration"):
        assert key in m
    assert m["rows"] == run["n_test"] and m["positives"] > 0
    assert [c["feature"] for c in run["coefficients"]] == list(FEATURES)
    for c in run["coefficients"]:
        assert c["odds_ratio_per_sd"] == pytest.approx(math.exp(c["coefficient"]), rel=1e-3)
    card = run["model_card"]
    assert card["data_label"] == "synthetic" and "age and birth date" in card["excluded_data"]
    with ctx.db() as db:
        row = db.get(PaModelRun, run["id"])
        assert row is not None and row.data_label == "synthetic" and row.n_train == run["n_train"]
    trained = _events(ctx, "attrition.model_trained")
    assert len(trained) == 1 and set(trained[0].details) == {"model_run_id", "n_train", "n_test"}


def test_training_on_the_240_person_company_reports_auc_and_row_counts(
    ctx: Ctx, fp: FakePorts
) -> None:
    """Acceptance: training finishes and test AUC is shown with row counts."""
    admin = ctx.as_role("hr_admin")
    run = _train(ctx, admin)
    assert run["metrics"]["auc"] >= AUC_FLOOR
    assert run["n_train"] + run["n_test"] > 1000  # 5 snapshots of about 240 people
    listed = admin.get(f"{API}/models").json()
    assert [r["id"] for r in listed] == [run["id"]]


def test_training_with_too_few_leavers_is_422(ctx: Ctx, fp: FakePorts) -> None:
    real = fp.employment_history.spells

    def no_voluntary(*, start: date, end: date) -> list[EmploymentSpellDTO]:
        return [
            s
            if s.termination_type != "voluntary"
            else EmploymentSpellDTO(
                s.employee_id,
                s.department_id,
                s.manager_id,
                s.hire_date,
                None,
                None,
                s.fte,
                s.pay_grade,
            )
            for s in real(start=start, end=end)
        ]

    fp.employment_history.spells = no_voluntary  # type: ignore[method-assign]
    r = ctx.post(ctx.as_role("hr_admin"), f"{API}/models")
    assert r.status_code == 422 and r.json()["error"]["code"] == "not_enough_leavers"


def test_concurrent_training_returns_409(ctx: Ctx, fp: FakePorts) -> None:
    admin = ctx.as_role("hr_admin")
    assert attrition_service._TRAINING.acquire(blocking=False)  # another training runs
    try:
        r = ctx.post(admin, f"{API}/models")
    finally:
        attrition_service._TRAINING.release()
    assert r.status_code == 409 and r.json()["error"]["code"] == "training_in_progress"
    assert _train(ctx, admin)["status"] == "candidate"  # free again afterwards


# --- Activation ---------------------------------------------------------------------------


def test_activation_refused_below_auc_floor(ctx: Ctx, fp: FakePorts) -> None:
    admin = ctx.as_role("hr_admin")
    run = _train(ctx, admin)
    _set_auc(ctx, run["id"], 0.59)
    r = ctx.post(admin, f"{API}/models/{run['id']}/activate")
    assert r.status_code == 409 and r.json()["error"]["code"] == "auc_below_floor"
    assert admin.get(f"{API}/scores").status_code == 409  # still no active model
    _set_auc(ctx, run["id"], 0.60)
    assert ctx.post(admin, f"{API}/models/{run['id']}/activate").status_code == 200


def test_activation_scores_everyone_employed_today_and_retires_old_run(
    ctx: Ctx, fp: FakePorts
) -> None:
    admin, first = _active(ctx)
    employed = len(fp.wf.employed_on(TODAY))
    assert first["scored"] == employed and first["model"]["status"] == "active"
    second = _train(ctx, admin)
    r = ctx.post(admin, f"{API}/models/{second['id']}/activate")
    assert r.status_code == 200
    status = {m["id"]: m["status"] for m in admin.get(f"{API}/models").json()}
    assert status == {first["model"]["id"]: "retired", second["id"]: "active"}
    events = _events(ctx, "attrition.model_activated")
    assert len(events) == 2 and set(events[0].details) == {"model_run_id", "scored"}


def test_deactivate_leaves_no_active_model(ctx: Ctx, fp: FakePorts) -> None:
    admin, act = _active(ctx)
    run_id = act["model"]["id"]
    r = ctx.post(admin, f"{API}/models/{run_id}/deactivate")
    assert r.status_code == 200 and r.json()["status"] == "retired"
    assert admin.get(f"{API}/scores").json()["error"]["code"] == "no_active_model"
    assert ctx.post(admin, f"{API}/models/{run_id}/activate").status_code == 200


def test_unknown_model_is_404(ctx: Ctx, fp: FakePorts) -> None:
    admin = ctx.as_role("hr_admin")
    assert ctx.post(admin, f"{API}/models/999/activate").status_code == 404
    assert admin.get(f"{API}/models/999").status_code == 404


def test_database_allows_only_one_active_run(ctx: Ctx, fp: FakePorts) -> None:
    admin = ctx.as_role("hr_admin")
    a, b = _train(ctx, admin), _train(ctx, admin)
    with ctx.db() as db:
        db.execute(update(PaModelRun).where(PaModelRun.id == a["id"]).values(status="active"))
        with pytest.raises(IntegrityError):
            db.execute(update(PaModelRun).where(PaModelRun.id == b["id"]).values(status="active"))
        db.rollback()


def test_racing_activation_cannot_make_two_models_active(ctx: Ctx, fp: FakePorts) -> None:
    """Two requests both saw "no active model". The index stops the second; 409."""
    admin, act = _active(ctx)
    other = _train(ctx, admin)
    meta = RequestMeta()
    with ctx.db() as db:
        svc = AttritionService(
            db,
            Sources.from_ports(ctx.client.app.state.container.ports, db),
            AuditService(db, ctx.clock),
            ctx.clock,
            meta,
            5,
        )
        svc._repo.active_run = lambda: None  # type: ignore[method-assign]  # stale read
        p = Principal(ctx.user_id("hr_admin"), "x@example.test", "x", Role.HR_ADMIN, None, 1)
        with pytest.raises(attrition_service.Conflict) as err:
            svc.activate(p, other["id"])
        assert err.value.code == "activation_conflict"
        db.rollback()
    with ctx.db() as db:
        active = db.execute(
            select(func.count()).select_from(PaModelRun).where(PaModelRun.status == "active")
        ).scalar_one()
        assert active == 1
        assert AttritionRepository(db).active_run().id == act["model"]["id"]  # type: ignore[union-attr]


# --- Authorization ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "role", ["employee", "manager", "hr_specialist", "system_admin", "auditor"]
)
def test_individual_scores_need_attrition_read(ctx: Ctx, fp: FakePorts, role: str) -> None:
    _admin, _act = _active(ctx)
    eid = _scores(ctx)[0].employee_id
    c = ctx.as_role(role)
    before = len(_events(ctx, "access.denied"))
    assert c.get(f"{API}/scores").status_code == 403
    assert c.get(f"{API}/scores/{eid}").status_code == 403
    review = {"decision": "agree", "note": "A supportive check-in is planned."}
    assert ctx.post(c, f"{API}/scores/{eid}/reviews", review).status_code == 403
    denied = _events(ctx, "access.denied")[before:]
    assert len(denied) == 3  # committed before the 403
    assert {d.target for d in denied} == {"permission:attrition:read"}
    for d in denied:
        assert d.details == {"reason": "missing_permission"}


def test_hr_admin_reads_individual_scores(ctx: Ctx, fp: FakePorts) -> None:
    admin, _act = _active(ctx)
    r = admin.get(f"{API}/scores")
    assert r.status_code == 200
    body = r.json()
    assert body["total"] == len(fp.wf.employed_on(TODAY)) and len(body["items"]) == 50
    assert "synthetic" in body["notice"].lower() and "decision support" in body["human_decision"]
    first = body["items"][0]
    assert first["name"].startswith("Synthetic") and first["band"] in ("low", "medium", "high")
    probs = [i["probability"] for i in body["items"]]
    assert probs == sorted(probs, reverse=True)


@pytest.mark.parametrize("role", ["employee", "manager", "hr_specialist"])
def test_model_management_needs_manage_permission(ctx: Ctx, fp: FakePorts, role: str) -> None:
    c = ctx.as_role(role)
    assert ctx.post(c, f"{API}/models").status_code == 403
    assert c.get(f"{API}/models").status_code == 403
    assert {d.target for d in _events(ctx, "access.denied")} == {
        "permission:attrition:model:manage"
    }


def test_service_checks_permission_behind_the_route(ctx: Ctx, fp: FakePorts) -> None:
    """Defence in depth: the service denies even when a route forgot ``require``."""
    _active(ctx)
    with ctx.db() as db:
        svc = AttritionService(
            db,
            Sources.from_ports(ctx.client.app.state.container.ports, db),
            AuditService(db, ctx.clock),
            ctx.clock,
            RequestMeta(),
            5,
        )
        hr = Principal(
            ctx.user_id("hr_specialist"), "s@example.test", "s", Role.HR_SPECIALIST, None, 1
        )
        manager = Principal(ctx.user_id("manager"), "m@example.test", "m", Role.MANAGER, None, 1)
        for p in (hr, manager):
            with pytest.raises(AuditedDenial):
                svc.list_scores(p, department_id=None, band=None, limit=10, offset=0)
            with pytest.raises(AuditedDenial):
                svc.score_detail(p, 1)
            with pytest.raises(AuditedDenial):
                svc.add_review(p, 1, "agree", "A long enough note.")
            with pytest.raises(AuditedDenial):
                svc.train(p)
        with pytest.raises(AuditedDenial):
            svc.summary(manager)
        db.rollback()


# --- Department summary -------------------------------------------------------------------


def test_department_summary_suppresses_small_groups(ctx: Ctx, fp: FakePorts) -> None:
    _active(ctx)
    hr = ctx.as_role("hr_specialist")
    r = hr.get(f"{API}/summary?by=department")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["min_group_size"] == 5 and "synthetic" in body["notice"].lower()
    cells = {c["department_id"]: c for c in body["cells"]}
    tiny = cells[TINY_DEPARTMENT]
    assert tiny["suppressed"] and tiny["mean_risk"] is None and tiny["n"] is None
    hidden = [c for c in body["cells"] if c["suppressed"]]
    assert len(hidden) >= 2  # complementary suppression: the total is shown
    assert sum(fp_count(fp, c["department_id"]) for c in hidden) >= 5
    for c in body["cells"]:
        if not c["suppressed"]:
            assert c["n"] >= 5 and 0 <= c["mean_risk"] <= 1 and 0 <= c["high_risk_share"] <= 1
    total = body["total"]
    assert not total["suppressed"] and total["n"] == len(fp.wf.employed_on(TODAY))
    assert "employee_id" not in r.text
    viewed = _events(ctx, "analytics.risk_viewed")
    assert len(viewed) == 1 and set(viewed[0].details) == {"by", "model_run_id"}


def fp_count(fp: FakePorts, department_id: int) -> int:
    return sum(1 for p in fp.wf.employed_on(TODAY) if p.department_id == department_id)


@pytest.mark.parametrize("role", ["employee", "manager"])
def test_department_summary_needs_read_all(ctx: Ctx, fp: FakePorts, role: str) -> None:
    _active(ctx)
    assert ctx.as_role(role).get(f"{API}/summary").status_code == 403
    assert _events(ctx, "access.denied")[-1].target == "permission:analytics:read:all"


def test_no_active_model_returns_409(ctx: Ctx, fp: FakePorts) -> None:
    admin = ctx.as_role("hr_admin")
    for path in ("summary", "scores", "scores/1"):
        r = admin.get(f"{API}/{path}")
        assert r.status_code == 409 and r.json()["error"]["code"] == "no_active_model"


# --- Detail, review, audit and logs -------------------------------------------------------


def test_score_detail_explains_and_needs_a_human(ctx: Ctx, fp: FakePorts) -> None:
    admin, _act = _active(ctx)
    scores = sorted(_scores(ctx), key=lambda s: s.probability)
    high = scores[-1]
    low = scores[0]
    assert high.band == "high" and low.band == "low"
    body = admin.get(f"{API}/scores/{high.employee_id}").json()
    assert body["probability"] == round(high.probability, 4) and body["band"] == "high"
    assert len(body["factors"]) == 3
    contributions = [abs(f["contribution"]) for f in body["factors"]]
    assert contributions == sorted(contributions, reverse=True)
    assert all(f["text"].startswith(f["label"]) for f in body["factors"])
    assert body["suggested_action"].startswith("A possible supportive step, for a human")
    assert "never triggers an action" in body["human_decision"]
    assert "Do not treat anyone differently" in body["fairness_note"]
    assert body["reviews"] == []
    low_body = admin.get(f"{API}/scores/{low.employee_id}").json()
    assert low_body["suggested_action"] is None
    assert admin.get(f"{API}/scores/999999").status_code == 404


def test_stored_contributions_explain_the_probability(ctx: Ctx, fp: FakePorts) -> None:
    _admin, act = _active(ctx)
    intercept = None
    with ctx.db() as db:
        run = db.get(PaModelRun, act["model"]["id"])
        assert run is not None
        intercept = run.intercept
    for s in _scores(ctx)[:25]:
        total = sum(c["contribution"] for c in s.contributions)
        assert total == pytest.approx(
            math.log(s.probability / (1 - s.probability)) - intercept, abs=1e-4
        )


def test_scores_filter_by_band_and_department_with_paging(ctx: Ctx, fp: FakePorts) -> None:
    admin, _act = _active(ctx)
    high = admin.get(f"{API}/scores?band=high&limit=200").json()
    assert high["total"] == sum(1 for s in _scores(ctx) if s.band == "high")
    assert all(i["band"] == "high" for i in high["items"])
    eng = admin.get(f"{API}/scores?department_id=1&limit=10&offset=10").json()
    assert eng["offset"] == 10 and len(eng["items"]) == 10
    assert all(i["department_id"] == 1 for i in eng["items"])
    assert admin.get(f"{API}/scores?band=extreme").status_code == 422
    assert admin.get(f"{API}/scores?limit=500").status_code == 422


def test_review_requires_decision_and_note(ctx: Ctx, fp: FakePorts) -> None:
    admin, _act = _active(ctx)
    eid = _scores(ctx)[0].employee_id
    url = f"{API}/scores/{eid}/reviews"
    bad = [
        {"note": "A long enough note."},
        {"decision": "fire", "note": "A long enough note."},
        {"decision": "agree"},
        {"decision": "agree", "note": "too short"},
        {"decision": "agree", "note": "x" * 1001},
        {"decision": "agree", "note": "          " + "   "},
    ]
    for body in bad:
        assert ctx.post(admin, url, body).status_code == 422, body
    note = "Agreed. Plan a supportive check-in about workload."
    r = ctx.post(admin, url, {"decision": "agree", "note": note})
    assert r.status_code == 201 and r.json()["decision"] == "agree"
    detail = admin.get(f"{API}/scores/{eid}").json()
    assert [rv["note"] for rv in detail["reviews"]] == [note]
    assert (
        ctx.post(
            admin, f"{API}/scores/999999/reviews", {"decision": "agree", "note": note}
        ).status_code
        == 404
    )
    with ctx.db() as db:
        assert db.execute(select(func.count()).select_from(PaRiskReview)).scalar_one() == 1


def test_score_views_are_audited_without_values(ctx: Ctx, fp: FakePorts) -> None:
    admin, _act = _active(ctx)
    s = _scores(ctx)[0]
    admin.get(f"{API}/scores?band=high")
    admin.get(f"{API}/scores/{s.employee_id}")
    note = "Unique review marker 8812 for the audit test."
    ctx.post(admin, f"{API}/scores/{s.employee_id}/reviews", {"decision": "disagree", "note": note})
    ctx.as_role("hr_specialist").get(f"{API}/summary")

    listed = _events(ctx, "attrition.scores_listed")
    assert len(listed) == 1
    assert set(listed[0].details) == {"department_id", "band", "count", "model_run_id"}
    viewed = _events(ctx, "attrition.score_viewed")
    assert len(viewed) == 1 and viewed[0].details["employee_id"] == s.employee_id
    assert viewed[0].target == f"attrition:score:{s.employee_id}"
    reviewed = _events(ctx, "attrition.review_recorded")
    assert len(reviewed) == 1 and set(reviewed[0].details) == {
        "employee_id",
        "decision",
        "review_id",
    }
    secrets = {str(round(x.probability, 4)) for x in _scores(ctx)} | {"8812", "probability"}
    for event in SCORE_EVENTS:
        for row in _events(ctx, event):
            text = f"{row.details} {row.target}"
            assert not any(secret in text for secret in secrets), (event, text)


def test_logs_hold_no_scores_or_feature_values(
    ctx: Ctx, fp: FakePorts, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.DEBUG):
        admin, _act = _active(ctx)
        items = admin.get(f"{API}/scores?limit=200").json()["items"]
        for item in items[:5]:
            admin.get(f"{API}/scores/{item['employee_id']}")
        ctx.post(
            admin,
            f"{API}/scores/{items[0]['employee_id']}/reviews",
            {"decision": "agree", "note": "Log marker 5521 for this test."},
        )
    probabilities = {f"{i['probability']:.4f}"[2:] for i in items if i["probability"] > 0.001}
    pay = fp.payroll_aggregates.pay_features(
        as_of=TODAY, employee_ids=[i["employee_id"] for i in items[:5]]
    )
    compa = {str(f.compa_ratio) for f in pay.values()}
    assert compa  # feature values of the people viewed above
    text = caplog.text
    assert "5521" not in text
    assert not any(p in text for p in probabilities)
    assert not any(c in text for c in compa)


# --- Seed ---------------------------------------------------------------------------------


def test_seed_trains_and_activates_on_the_fake_company(ctx: Ctx, fp: FakePorts) -> None:
    container = ctx.client.app.state.container
    with ctx.db() as db, db.begin():
        run_id = seed_attrition(db, random.Random(4143), container.ports)
    assert run_id is not None
    with ctx.db() as db:
        run = db.get(PaModelRun, run_id)
        assert run is not None and run.status == "active" and run.data_label == "synthetic"
        assert len(AttritionRepository(db).scores(run_id)) == len(fp.wf.employed_on(TODAY))
    with ctx.db() as db, db.begin():
        assert seed_attrition(db, random.Random(4143), container.ports) is None  # once only


def test_seed_does_nothing_without_enough_leavers(ctx: Ctx) -> None:
    # The real adapters on the small test seed: fewer than 50 leavers, so NotEnoughData.
    with ctx.db() as db, db.begin():
        assert seed_attrition(db, random.Random(4143), ctx.client.app.state.container.ports) is None
        assert AttritionRepository(db).runs() == []


def test_frozen_clock_is_the_fakes_today(ctx: Ctx) -> None:
    assert isinstance(ctx.clock, FrozenClock) and ctx.clock.now().date() == TODAY
