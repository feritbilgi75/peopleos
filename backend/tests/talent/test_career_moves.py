"""Applying an internal hire to the Module 1 employee record (FR-TALENT-205).

HR applies a decided internal hire through the ``JobMoves`` port, once, on or after the start
date. The full flow with the real adapters is in
``tests/integration/test_cross_module_flows.py``; these tests cover the refusals.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, update

from app.modules.core_hr.hris.models import HrJobHistory
from app.modules.core_hr.models import HrEmployee
from app.modules.talent.career.models import TaInternalMove
from app.modules.talent.recruiting.models import TaHireDecision, TaRequisition
from tests.conftest import Ctx
from tests.talent.test_career_helpers import API, RECRUITING, audit, denials, make_requisition

MOVES = f"{API}/internal/moves"


@pytest.fixture(autouse=True)
def clean_slate(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        db.execute(update(TaRequisition).values(visibility="external"))


def _hired(ctx: Ctx, applicant: Any, *, days: int = 0, title: str = "Account Executive") -> int:
    """An internal application by ``applicant``, hired by HR admin, starting in ``days``."""
    req = make_requisition(ctx, title=title)
    app_id = ctx.post(applicant, f"{API}/openings/{req}/apply", {}).json()["id"]
    hr = ctx.as_role("hr_specialist")
    for stage in ("screening", "interview", "offer"):
        r = ctx.post(hr, f"{RECRUITING}/applications/{app_id}/stage", {"stage": stage})
        assert r.status_code == 200, r.text
    start = (ctx.clock.now() + timedelta(days=days)).date().isoformat()
    r = ctx.post(
        ctx.as_role("hr_admin"),
        f"{RECRUITING}/applications/{app_id}/decision",
        {"outcome": "hire", "reason": "Strong interviews.", "start_date": start},
    )
    assert r.status_code == 200, r.text
    return int(app_id)


def _history_rows(ctx: Ctx, employee_id: int) -> int:
    with ctx.db() as db:
        return int(
            db.execute(
                select(func.count())
                .select_from(HrJobHistory)
                .where(HrJobHistory.employee_id == employee_id)
            ).scalar_one()
        )


def _ledger(ctx: Ctx) -> int:
    with ctx.db() as db:
        return int(db.execute(select(func.count()).select_from(TaInternalMove)).scalar_one())


def test_hr_cannot_apply_their_own_move(ctx: Ctx, hr: Any, hr_admin: Any) -> None:
    app_id = _hired(ctx, hr)  # Selin, an HR specialist, moved internally
    (row,) = [m for m in hr.get(MOVES).json() if m["application_id"] == app_id]
    assert row["can_apply"] is False and row["status"] == "due"
    r = ctx.post(hr, f"{MOVES}/{app_id}/apply")
    assert r.status_code == 403
    assert [d.target for d in denials(ctx, "self_move")] == [f"application:{app_id}"]
    assert _ledger(ctx) == 0
    ok = ctx.post(hr_admin, f"{MOVES}/{app_id}/apply")  # another HR person applies it
    assert ok.status_code == 201, ok.text


def test_a_move_is_applied_on_or_after_the_start_date(ctx: Ctx, employee: Any, hr: Any) -> None:
    app_id = _hired(ctx, employee, days=14)
    (row,) = hr.get(MOVES).json()
    assert (row["status"], row["can_apply"]) == ("waiting", False)
    before = _history_rows(ctx, ctx.employee_id("employee"))
    r = ctx.post(hr, f"{MOVES}/{app_id}/apply")
    assert r.status_code == 409 and r.json()["error"]["code"] == "move_not_due"
    assert _history_rows(ctx, ctx.employee_id("employee")) == before
    assert _ledger(ctx) == 0


def test_module_1_rules_still_apply_and_nothing_is_kept_on_refusal(
    ctx: Ctx, employee: Any, hr: Any
) -> None:
    app_id = _hired(ctx, employee)
    with ctx.db() as db, db.begin():  # the person left after the decision
        db.execute(
            update(HrEmployee)
            .where(HrEmployee.id == ctx.employee_id("employee"))
            .values(status="terminated")
        )
    before = _history_rows(ctx, ctx.employee_id("employee"))
    r = ctx.post(hr, f"{MOVES}/{app_id}/apply")
    assert r.status_code == 409 and r.json()["error"]["code"] == "terminated"
    assert _history_rows(ctx, ctx.employee_id("employee")) == before
    assert _ledger(ctx) == 0  # the ledger row rolled back with the refusal
    assert audit(ctx, "internal.move_applied") == []


def test_only_internal_hires_can_be_applied(ctx: Ctx, hr: Any) -> None:
    assert ctx.post(hr, f"{MOVES}/99999/apply").status_code == 404
    with ctx.db() as db:
        external = db.execute(
            select(TaHireDecision.application_id).where(TaHireDecision.outcome == "hire").limit(1)
        ).scalar_one_or_none()
    if external is not None:  # the seed hires external candidates
        r = ctx.post(hr, f"{MOVES}/{external}/apply")
        assert r.status_code == 404 and r.json()["error"]["code"] == "internal_hire_not_found"


@pytest.mark.parametrize("role", ["employee", "manager", "auditor"])
def test_moves_need_career_manage(ctx: Ctx, employee: Any, role: str) -> None:
    app_id = _hired(ctx, employee)
    client = ctx.as_role(role)
    before = len(denials(ctx, "missing_permission"))
    assert client.get(MOVES).status_code == 403
    assert ctx.post(client, f"{MOVES}/{app_id}/apply").status_code == 403
    assert len(denials(ctx, "missing_permission")) == before + 2
    assert _ledger(ctx) == 0
