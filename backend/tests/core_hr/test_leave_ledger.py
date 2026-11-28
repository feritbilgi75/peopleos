"""Leave balances and the ledger behind them (MODULE1_PLAN.md sections 2.1 and 3.3).

The ledger invariant: ``used_days`` equals the days of the negative lines and ``entitled_days``
equals the days of the positive lines, for every balance.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import func, select, update

from app.modules.core_hr.adapters import SqlLeaveLedger
from app.modules.core_hr.attendance.domain import ledger_totals
from app.modules.core_hr.attendance.models import HrAbsence, HrLeaveEntry
from app.modules.core_hr.models import HrEmployee, HrLeaveBalance
from app.modules.core_hr.ports import InsufficientLeave
from tests.conftest import Ctx
from tests.core_hr.test_time_support import (
    API,
    balance,
    denials,
    events,
    set_balance,
    wipe_time,
)


def broken_balances(ctx: Ctx) -> list[tuple[int, str, int]]:
    """Balances whose ledger lines do not add up to the stored totals."""
    with ctx.db() as db:
        lines: dict[tuple[int, str, int], list[Decimal]] = defaultdict(list)
        for e in db.execute(select(HrLeaveEntry)).scalars():
            lines[(e.employee_id, e.leave_type, e.year)].append(e.delta_days)
        bad = []
        for b in db.execute(select(HrLeaveBalance)).scalars():
            key = (b.employee_id, b.leave_type, b.year)
            if ledger_totals(lines[key]) != (b.entitled_days, b.used_days):
                bad.append(key)
        return bad


def lines_of(ctx: Ctx, role: str, leave_type: str, year: int = 2026) -> list[HrLeaveEntry]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(HrLeaveEntry)
                .where(
                    HrLeaveEntry.employee_id == ctx.employee_id(role),
                    HrLeaveEntry.leave_type == leave_type,
                    HrLeaveEntry.year == year,
                )
                .order_by(HrLeaveEntry.id)
            ).scalars()
        )


# --- booking through the port (the Module 4 path) ---------------------------------------


def test_book_writes_ledger_entry_with_workflow_source(ctx: Ctx) -> None:
    set_balance(ctx, "employee", "annual", 14, 4)
    with ctx.db() as db, db.begin():
        result = SqlLeaveLedger(db).book(ctx.employee_id("employee"), "annual", 2026, Decimal(2))
    assert result.used_days == Decimal(6)
    last = lines_of(ctx, "employee", "annual")[-1]
    assert (last.source, last.delta_days) == ("workflow", Decimal(-2))
    assert balance(ctx, "employee", "annual").used_days == Decimal(6)
    assert not broken_balances(ctx)


def test_book_beyond_balance_raises_and_writes_no_line(ctx: Ctx) -> None:
    set_balance(ctx, "employee", "annual", 14, 13)
    before = len(lines_of(ctx, "employee", "annual"))
    with ctx.db() as db, db.begin():
        with pytest.raises(InsufficientLeave):
            SqlLeaveLedger(db).book(ctx.employee_id("employee"), "annual", 2026, Decimal(2))
        with pytest.raises(InsufficientLeave):  # a year without a balance row
            SqlLeaveLedger(db).book(ctx.employee_id("employee"), "annual", 2031, Decimal(1))
    assert len(lines_of(ctx, "employee", "annual")) == before
    assert balance(ctx, "employee", "annual").used_days == Decimal(13)


def test_approved_module4_leave_request_creates_one_workflow_line(ctx: Ctx) -> None:
    set_balance(ctx, "employee", "annual", 14, 4)
    ayla = ctx.as_role("employee")
    payload = {"leave_type": "annual", "start_date": "2026-12-01", "end_date": "2026-12-02"}
    created = ctx.post(
        ayla, "/api/v1/workflows/requests", {"definition_key": "leave_request", "payload": payload}
    )
    assert created.status_code in (200, 201), created.text
    instance_id = created.json()["id"]
    assert len(lines_of(ctx, "employee", "annual")) == 2  # a request alone books nothing

    mert = ctx.as_role("manager")
    inbox = mert.get("/api/v1/workflows/inbox").json()
    task = next(i["task_id"] for i in inbox if i["instance"]["id"] == instance_id)
    done = ctx.post(mert, f"/api/v1/workflows/tasks/{task}/decision", {"action": "approve"})
    assert done.status_code == 200, done.text

    after = lines_of(ctx, "employee", "annual")
    assert len(after) == 3
    assert (after[-1].source, after[-1].delta_days) == ("workflow", Decimal(-2))
    assert balance(ctx, "employee", "annual").used_days == Decimal(6)
    assert not broken_balances(ctx)


# --- the invariant ----------------------------------------------------------------------


def test_ledger_sum_equals_used_days_after_seed(ctx: Ctx) -> None:
    with ctx.db() as db:
        balances = db.execute(select(func.count()).select_from(HrLeaveBalance)).scalar_one()
        opening = db.execute(
            select(func.count())
            .select_from(HrLeaveEntry)
            .where(HrLeaveEntry.reason == "opening balance")
        ).scalar_one()
    assert balances == 40 * 3
    assert opening >= balances  # one grant line per balance, plus a use line when days were used
    assert not broken_balances(ctx)


def test_ledger_invariant_holds_after_every_write_path(ctx: Ctx) -> None:
    wipe_time(ctx, "employee", "manager", absences=True)
    hr = ctx.as_role("hr_admin")
    emp, mert = ctx.employee_id("employee"), ctx.employee_id("manager")
    set_balance(ctx, "employee", "sick", 10, 2)

    # absence (sick) -> negative line
    ok = ctx.post(
        ctx.as_role("hr_specialist"),
        f"{API}/absences",
        {"employee_id": emp, "kind": "sick", "start_date": "2026-11-23", "end_date": "2026-11-24"},
    )
    assert ok.status_code == 201
    assert not broken_balances(ctx)
    # adjustments in both directions
    for delta in ("3", "-1.5"):
        r = ctx.post(
            hr,
            f"{API}/leave/adjustments",
            {
                "employee_id": emp,
                "leave_type": "annual",
                "year": 2026,
                "delta_days": delta,
                "reason": "Carry-over agreed with manager",
            },
        )
        assert r.status_code == 200, r.text
        assert not broken_balances(ctx)
    # a workflow booking
    with ctx.db() as db, db.begin():
        SqlLeaveLedger(db).book(mert, "annual", 2026, Decimal(1))
    assert not broken_balances(ctx)
    # the yearly run
    assert ctx.post(hr, f"{API}/leave/entitlements/run", {"year": 2027}).status_code == 200
    assert not broken_balances(ctx)
    # a refused write must not leave a line behind
    refused = ctx.post(
        hr,
        f"{API}/leave/adjustments",
        {
            "employee_id": emp,
            "leave_type": "personal",
            "year": 2026,
            "delta_days": "-99",
            "reason": "Far too many days",
        },
    )
    assert refused.status_code == 422
    assert not broken_balances(ctx)


# --- adjustments ------------------------------------------------------------------------


def adjust(ctx: Ctx, c, role: str = "employee", **overrides):  # type: ignore[no-untyped-def]
    body = {
        "employee_id": ctx.employee_id(role),
        "leave_type": "annual",
        "year": 2026,
        "delta_days": "2",
        "reason": "Public holiday worked",
    }
    return ctx.post(c, f"{API}/leave/adjustments", {**body, **overrides})


def test_adjustment_requires_reason_and_is_audited(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    for reason in ("", "  ", "ok"):
        r = adjust(ctx, hr, reason=reason)
        assert r.status_code == 422
        assert r.json()["error"]["code"] == "reason_required"
    assert adjust(ctx, hr, reason="x" * 256).status_code == 422
    assert events(ctx, "hr.leave.adjusted") == []

    set_balance(ctx, "employee", "annual", 14, 4)
    r = adjust(ctx, hr, delta_days="2")
    assert r.status_code == 200
    assert Decimal(r.json()["entitled_days"]) == Decimal(16)
    assert Decimal(r.json()["remaining_days"]) == Decimal(12)
    audit = events(ctx, "hr.leave.adjusted")
    assert len(audit) == 1
    assert audit[0].details["leave_type"] == "annual"
    assert "Public holiday" not in str(audit[0].details)  # the free-text reason stays out
    line = lines_of(ctx, "employee", "annual")[-1]
    assert (line.source, line.delta_days, line.reason) == (
        "adjustment",
        Decimal(2),
        "Public holiday worked",
    )


def test_negative_adjustment_consumes_days_within_the_entitlement(ctx: Ctx) -> None:
    set_balance(ctx, "employee", "annual", 14, 4)
    hr = ctx.as_role("hr_specialist")
    assert adjust(ctx, hr, delta_days="-10").status_code == 200  # 4 + 10 = 14 used of 14
    assert balance(ctx, "employee", "annual").used_days == Decimal(14)
    over = adjust(ctx, hr, delta_days="-0.5")
    assert over.status_code == 422
    assert over.json()["error"]["code"] == "balance_range"
    assert balance(ctx, "employee", "annual").used_days == Decimal(14)


def test_adjustment_value_rules(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    for delta, expected in (
        ("0", "zero_adjustment"),
        ("61", "adjustment_too_large"),
        ("0.3", "half_days_only"),
    ):
        r = adjust(ctx, hr, delta_days=delta)
        assert r.status_code == 422, delta
        assert r.json()["error"]["code"] in (expected, "validation_error")
    assert adjust(ctx, hr, leave_type="holiday").status_code == 422
    missing = adjust(ctx, hr, year=2030)
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "balance_not_found"
    assert adjust(ctx, hr, employee_id=999999).status_code == 404


def test_hr_cannot_adjust_own_balance(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    r = adjust(ctx, hr, role="hr_specialist")
    assert r.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "self_change"


def test_only_hr_adjusts_balances(ctx: Ctx) -> None:
    for role in ("employee", "manager"):
        assert adjust(ctx, ctx.as_role(role)).status_code == 403
    assert adjust(ctx, ctx.as_role("hr_admin")).status_code == 200


# --- yearly entitlement -----------------------------------------------------------------


def test_entitlement_run_is_idempotent(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    this_year = ctx.post(hr, f"{API}/leave/entitlements/run", {"year": 2026}).json()
    assert this_year == {"year": 2026, "created": 0, "existing": 120}  # the seed already has them

    first = ctx.post(hr, f"{API}/leave/entitlements/run", {"year": 2027}).json()
    assert first == {"year": 2027, "created": 120, "existing": 0}
    second = ctx.post(hr, f"{API}/leave/entitlements/run", {"year": 2027}).json()
    assert second == {"year": 2027, "created": 0, "existing": 120}
    with ctx.db() as db:
        rows = db.execute(
            select(func.count()).select_from(HrLeaveBalance).where(HrLeaveBalance.year == 2027)
        ).scalar_one()
        lines = db.execute(
            select(func.count())
            .select_from(HrLeaveEntry)
            .where(HrLeaveEntry.year == 2027, HrLeaveEntry.source == "entitlement")
        ).scalar_one()
    assert (rows, lines) == (120, 120)
    assert len(events(ctx, "hr.leave.entitlement_run")) == 3
    assert not broken_balances(ctx)


def test_entitlement_tenure_bands(ctx: Ctx) -> None:
    hires = {
        "employee": date(2024, 6, 1),
        "manager": date(2015, 3, 1),
        "hr_specialist": date(2005, 1, 1),
    }
    ids = {role: ctx.employee_id(role) for role in hires}  # look up before the transaction opens
    with ctx.db() as db, db.begin():
        for role, hired in hires.items():
            db.execute(update(HrEmployee).where(HrEmployee.id == ids[role]).values(hire_date=hired))
    assert (
        ctx.post(
            ctx.as_role("hr_admin"), f"{API}/leave/entitlements/run", {"year": 2027}
        ).status_code
        == 200
    )
    got = {role: balance(ctx, role, "annual", 2027).entitled_days for role in hires}
    assert got == {"employee": Decimal(14), "manager": Decimal(20), "hr_specialist": Decimal(26)}
    assert balance(ctx, "employee", "sick", 2027).entitled_days == Decimal(10)
    assert balance(ctx, "employee", "personal", 2027).entitled_days == Decimal(3)
    assert balance(ctx, "employee", "annual", 2027).used_days == Decimal(0)


def test_entitlement_run_skips_people_who_left_and_fills_late_gaps(ctx: Ctx) -> None:
    leaver = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        db.execute(update(HrEmployee).where(HrEmployee.id == leaver).values(status="terminated"))
    hr = ctx.as_role("hr_admin")
    assert ctx.post(hr, f"{API}/leave/entitlements/run", {"year": 2027}).json()["created"] == 117
    with ctx.db() as db, db.begin():  # a person rejoins: only the missing rows are created
        db.execute(update(HrEmployee).where(HrEmployee.id == leaver).values(status="active"))
    third = ctx.post(hr, f"{API}/leave/entitlements/run", {"year": 2027}).json()
    assert third == {"year": 2027, "created": 3, "existing": 117}


def test_entitlement_run_year_range_and_permission(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_admin")
    assert ctx.post(hr, f"{API}/leave/entitlements/run", {"year": 2025}).status_code == 422
    assert ctx.post(hr, f"{API}/leave/entitlements/run", {"year": 2028}).status_code == 422
    assert (
        ctx.post(
            ctx.as_role("manager"), f"{API}/leave/entitlements/run", {"year": 2027}
        ).status_code
        == 403
    )


# --- reading the ledger -----------------------------------------------------------------


def test_ledger_lists_balances_and_lines_newest_first(ctx: Ctx) -> None:
    set_balance(ctx, "employee", "annual", 14, 4)
    with ctx.db() as db, db.begin():
        SqlLeaveLedger(db).book(ctx.employee_id("employee"), "annual", 2026, Decimal(3))
    ayla = ctx.as_role("employee")
    body = ayla.get(f"{API}/leave/{ctx.employee_id('employee')}/ledger").json()
    assert body["year"] == 2026
    annual = next(b for b in body["balances"] if b["leave_type"] == "annual")
    assert (
        Decimal(annual["entitled_days"]),
        Decimal(annual["used_days"]),
        Decimal(annual["remaining_days"]),
    ) == (
        Decimal(14),
        Decimal(7),
        Decimal(7),
    )
    annual_lines = [e for e in body["entries"] if e["leave_type"] == "annual"]
    assert annual_lines[0]["source"] == "workflow"
    assert [e["source"] for e in annual_lines[1:]] == ["adjustment", "adjustment"]
    assert "created_by_user_id" not in annual_lines[0]
    other_year = ayla.get(
        f"{API}/leave/{ctx.employee_id('employee')}/ledger", params={"year": 2024}
    ).json()
    assert other_year["balances"] == []
    assert other_year["entries"] == []


def test_ledger_access_rules(ctx: Ctx) -> None:
    ayla_id = ctx.employee_id("employee")
    assert (
        ctx.as_role("manager").get(f"{API}/leave/{ayla_id}/ledger").status_code == 200
    )  # a report
    assert ctx.as_role("hr_specialist").get(f"{API}/leave/{ayla_id}/ledger").status_code == 200
    colleague = ctx.as_role("employee").get(f"{API}/leave/{ctx.employee_id('manager')}/ledger")
    assert colleague.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "not_self_team_or_hr"
    not_report = ctx.as_role("manager").get(
        f"{API}/leave/{ctx.employee_id('hr_specialist')}/ledger"
    )
    assert not_report.status_code == 403
    assert ctx.as_role("hr_admin").get(f"{API}/leave/999999/ledger").status_code == 404
    assert ctx.as_role("auditor").get(f"{API}/leave/{ayla_id}/ledger").status_code == 403


def test_directory_leave_balances_keep_their_shape(ctx: Ctx) -> None:
    """Module 4 and the directory read the same balances as before the ledger existed."""
    set_balance(ctx, "employee", "annual", 14, 4)
    rows = (
        ctx.as_role("employee")
        .get(f"/api/v1/directory/employees/{ctx.employee_id('employee')}/leave-balances")
        .json()
    )
    annual = next(r for r in rows if r["leave_type"] == "annual")
    assert set(annual) == {"leave_type", "year", "entitled_days", "used_days", "remaining_days"}
    assert Decimal(annual["remaining_days"]) == Decimal(10)


def test_absence_rows_exist_only_for_recorded_absences(ctx: Ctx) -> None:
    """The ledger line of a sick absence points at its absence row."""
    wipe_time(ctx, "employee", absences=True)
    set_balance(ctx, "employee", "sick", 10, 0)
    r = ctx.post(
        ctx.as_role("hr_specialist"),
        f"{API}/absences",
        {
            "employee_id": ctx.employee_id("employee"),
            "kind": "sick",
            "start_date": "2026-11-23",
            "end_date": "2026-11-23",
        },
    )
    line = lines_of(ctx, "employee", "sick")[-1]
    with ctx.db() as db:
        absence = db.get(HrAbsence, int(line.reference.split(":")[1]))  # type: ignore[union-attr]
    assert absence is not None
    assert absence.id == r.json()["id"]
