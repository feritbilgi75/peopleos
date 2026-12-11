# ruff: noqa: F811  # fixtures imported from test_forecast_api are used as test arguments
"""FR-FORECAST-009: saving the same forecast twice does not create a second run.

Runs on the port fakes like ``test_forecast_api.py`` (the module name keeps the ``pa_`` tables
empty at the start of each test). The race tests do not need two real connections: a stale
read makes the service believe nothing was saved yet, so only the unique constraint can stop
the second insert. A real thread race runs on PostgreSQL only (SQLite serialises writers).
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select, update

from app.modules.analytics.models import PaForecastRun, PaMetricSnapshot
from app.modules.analytics.planning import service as planning_service
from app.modules.analytics.planning.service import (
    ForecastParams,
    PlanningService,
    PlanningSources,
)
from app.platform.audit.models import AuditEventRow
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal, Role
from tests.analytics.fakes import FakePorts
from tests.analytics.test_forecast_api import API, SAVE, fp, workforce  # noqa: F401
from tests.conftest import EMAILS, PASSWORD, Ctx

BODY: dict[str, Any] = {"target": "headcount", "name": "Plan A", "horizon": 6}


def _runs(ctx: Ctx) -> list[PaForecastRun]:
    with ctx.db() as db:
        return list(db.execute(select(PaForecastRun).order_by(PaForecastRun.id)).scalars())


def _saved_events(ctx: Ctx) -> int:
    with ctx.db() as db:
        return db.execute(
            select(func.count())
            .select_from(AuditEventRow)
            .where(AuditEventRow.event_type == "forecast.saved")
        ).scalar_one()


def test_second_identical_save_returns_the_first_run(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    first = ctx.post(hr, SAVE, BODY)
    assert first.status_code == 201, first.text
    assert first.json()["already_saved"] is False
    second = ctx.post(hr, SAVE, BODY)
    assert second.status_code == 200, second.text
    assert second.json()["already_saved"] is True
    assert second.json()["id"] == first.json()["id"]
    assert len(_runs(ctx)) == 1
    assert _saved_events(ctx) == 1  # the repeat records nothing new


def test_same_content_under_another_name_is_the_same_run(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    first = ctx.post(hr, SAVE, BODY).json()
    other = ctx.post(hr, SAVE, {**BODY, "name": "A new title"})
    assert other.status_code == 200 and other.json()["id"] == first["id"]
    assert other.json()["name"] == "Plan A"  # the run that exists keeps its name
    assert len(_runs(ctx)) == 1


def test_an_omitted_field_and_its_default_are_the_same_request(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    first = ctx.post(hr, SAVE, BODY)
    again = ctx.post(hr, SAVE, {**BODY, "growth_pct": 0, "raise_pct": 0, "raise_month": 1})
    assert first.status_code == 201 and again.status_code == 200
    assert again.json()["id"] == first.json()["id"]


def test_another_user_saving_the_same_forecast_gets_the_same_run(ctx: Ctx, fp: FakePorts) -> None:
    first = ctx.post(ctx.as_role("hr_admin"), SAVE, BODY).json()
    again = ctx.post(ctx.as_role("hr_specialist"), SAVE, BODY)
    assert again.status_code == 200 and again.json()["id"] == first["id"]
    assert len(_runs(ctx)) == 1


@pytest.mark.parametrize(
    "change",
    [
        {"horizon": 7},
        {"growth_pct": 3},
        {"raise_pct": 2},
        {"method": "holt"},
        {"target": "fte"},
    ],
)
def test_a_different_parameter_makes_a_second_run(
    ctx: Ctx, fp: FakePorts, change: dict[str, Any]
) -> None:
    hr = ctx.as_role("hr_admin")
    assert ctx.post(hr, SAVE, {**BODY, "method": "moving_average"}).status_code == 201
    second = ctx.post(hr, SAVE, {**BODY, "method": "moving_average", **change})
    assert second.status_code == 201, second.text
    assert second.json()["already_saved"] is False
    assert len(_runs(ctx)) == 2


def test_a_different_department_makes_a_second_run(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    assert ctx.post(hr, SAVE, BODY).status_code == 201
    r = ctx.post(hr, SAVE, {**BODY, "department_id": 1})
    assert r.status_code == 201, r.text
    assert len(_runs(ctx)) == 2


def test_new_data_makes_a_second_run(ctx: Ctx, fp: FakePorts) -> None:
    """The history is part of the content: a changed month is not the same forecast."""
    hr = ctx.as_role("hr_admin")
    first = ctx.post(hr, SAVE, BODY).json()
    assert ctx.post(hr, f"{API}/snapshots", {"month": "2026-10"}).status_code == 200
    with ctx.db() as db, db.begin():
        db.execute(
            update(PaMetricSnapshot)
            .where(
                PaMetricSnapshot.department_id.is_(None),
                PaMetricSnapshot.metric_key == "headcount",
            )
            .values(value=Decimal("999"))
        )
    second = ctx.post(hr, SAVE, BODY)
    assert second.status_code == 201, second.text
    assert second.json()["id"] != first["id"]


# --- Idempotency-Key ----------------------------------------------------------------------------


def _keyed(ctx: Ctx, client: TestClient, key: str, body: dict[str, Any]) -> Any:
    return ctx.post(client, SAVE, body, headers={"Idempotency-Key": key})


def test_same_key_and_request_replays_the_run(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    first = _keyed(ctx, hr, "key-0000001", BODY)
    assert first.status_code == 201, first.text
    again = _keyed(ctx, hr, "key-0000001", BODY)
    assert again.status_code == 200 and again.json()["id"] == first.json()["id"]
    assert again.json()["already_saved"] is True
    assert len(_runs(ctx)) == 1


def test_same_key_with_another_request_is_422(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    assert _keyed(ctx, hr, "key-0000002", BODY).status_code == 201
    for other in ({**BODY, "horizon": 9}, {**BODY, "name": "Another"}):
        r = _keyed(ctx, hr, "key-0000002", other)
        assert r.status_code == 422, r.text
        assert r.json()["error"]["code"] == "idempotency_key_reused"
    assert len(_runs(ctx)) == 1


def test_the_same_key_of_another_user_is_a_different_key(ctx: Ctx, fp: FakePorts) -> None:
    a = _keyed(ctx, ctx.as_role("hr_admin"), "key-0000003", BODY)
    b = _keyed(ctx, ctx.as_role("hr_specialist"), "key-0000003", {**BODY, "horizon": 8})
    assert a.status_code == 201 and b.status_code == 201
    assert len(_runs(ctx)) == 2


def test_a_key_that_is_too_short_is_refused(ctx: Ctx, fp: FakePorts) -> None:
    assert _keyed(ctx, ctx.as_role("hr_admin"), "short", BODY).status_code == 422


# --- Races --------------------------------------------------------------------------------------


def _service(ctx: Ctx, db: Any) -> tuple[PlanningService, Principal]:
    svc = PlanningService(
        db,
        PlanningSources.from_ports(ctx.client.app.state.container.ports, db),
        AuditService(db, ctx.clock),
        ctx.clock,
        RequestMeta(),
        5,
    )
    p = Principal(ctx.user_id("hr_admin"), "x@example.test", "x", Role.HR_ADMIN, None, 1)
    return svc, p


PARAMS = ForecastParams("headcount", None, 6, "auto", 0.0, 0.0, 1)


def _stale_once(svc: PlanningService, name: str) -> None:
    """Make the first lookup of ``name`` answer "nothing there", as a request that read before
    the winner committed would. Later lookups see the truth."""
    real = getattr(svc._forecasts, name)
    calls = {"n": 0}

    def lookup(*args: Any) -> Any:
        calls["n"] += 1
        return None if calls["n"] == 1 else real(*args)

    setattr(svc._forecasts, name, lookup)


def test_racing_save_leaves_one_row_and_returns_the_winner(ctx: Ctx, fp: FakePorts) -> None:
    won = ctx.post(ctx.as_role("hr_admin"), SAVE, BODY).json()
    with ctx.db() as db:
        svc, p = _service(ctx, db)
        _stale_once(svc, "by_content_hash")  # the content check saw nothing: the index decides
        loser = svc.save_forecast(p, "Plan A", PARAMS)
        db.commit()
    assert loser.already_saved is True and loser.id == won["id"]
    assert len(_runs(ctx)) == 1


def test_racing_save_with_a_key_returns_the_winner(ctx: Ctx, fp: FakePorts) -> None:
    hr = ctx.as_role("hr_admin")
    won = _keyed(ctx, hr, "key-0000004", BODY).json()
    with ctx.db() as db:
        svc, p = _service(ctx, db)
        _stale_once(svc, "by_idempotency_key")
        loser = svc.save_forecast(p, "Plan A", PARAMS, "key-0000004")
        db.commit()
    assert loser.already_saved is True and loser.id == won["id"]
    assert len(_runs(ctx)) == 1


def test_racing_save_with_a_key_and_another_request_is_422(ctx: Ctx, fp: FakePorts) -> None:
    _keyed(ctx, ctx.as_role("hr_admin"), "key-0000005", BODY)
    with ctx.db() as db:
        svc, p = _service(ctx, db)
        _stale_once(svc, "by_idempotency_key")
        other = ForecastParams("fte", None, 6, "auto", 0.0, 0.0, 1)  # different content, same key
        with pytest.raises(planning_service.IdempotencyKeyReused):
            svc.save_forecast(p, "Plan B", other, "key-0000005")
        db.rollback()
    assert len(_runs(ctx)) == 1


def test_the_database_refuses_a_second_row_with_the_same_content(ctx: Ctx, fp: FakePorts) -> None:
    """The constraint itself, with every lookup blinded: ``try_add`` gives up, it does not raise."""
    ctx.post(ctx.as_role("hr_admin"), SAVE, BODY)
    with ctx.db() as db:
        svc, p = _service(ctx, db)
        row = _runs(ctx)[0]
        again = svc._forecasts.try_add(
            name="copy",
            target=row.target,
            department_id=row.department_id,
            method=row.method,
            params=row.params,
            horizon=row.horizon,
            mape=row.mape,
            points=row.points,
            data_label=row.data_label,
            created_at=row.created_at,
            created_by_user_id=p.user_id,
            content_hash=row.content_hash,
        )
        assert again is None
        db.commit()
    assert len(_runs(ctx)) == 1


def test_a_new_run_stays_inside_the_request_transaction(ctx: Ctx, fp: FakePorts) -> None:
    """The savepoint must not commit early (pysqlite starts its transaction late)."""
    with ctx.db() as db:
        svc, p = _service(ctx, db)
        assert svc.save_forecast(p, "Plan A", PARAMS).already_saved is False
        db.rollback()
    assert _runs(ctx) == []


@pytest.mark.skipif(
    not os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "").startswith("postgresql"),
    reason="requires PostgreSQL",
)
def test_parallel_saves_leave_one_row(ctx: Ctx, fp: FakePorts) -> None:
    clients = []
    for _ in range(6):
        c = TestClient(ctx.client.app)
        c.post("/api/v1/auth/login", json={"email": EMAILS["hr_admin"], "password": PASSWORD})
        clients.append(c)

    def save(c: TestClient) -> int:
        return ctx.post(c, SAVE, BODY).status_code

    with ThreadPoolExecutor(max_workers=6) as pool:
        codes = sorted(pool.map(save, clients))
    assert codes == [200] * 5 + [201]
    assert len(_runs(ctx)) == 1
