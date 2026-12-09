"""Time, timesheets, absences and flexible work over HTTP (MODULE1_PLAN.md section 3.3)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import func, select

from app.modules.core_hr.attendance.models import HrAbsence, HrFlexArrangement, HrTimesheet
from tests.conftest import Ctx
from tests.core_hr.test_time_support import (
    API,
    PAST_WEEK,
    WEEK,
    add_entry,
    balance,
    denials,
    events,
    fill_week,
    set_balance,
    set_clock,
    week_of,
    wipe_time,
)

PAST_MONDAY = date(2026, 11, 9)  # first day of PAST_WEEK


def code(response) -> str:  # type: ignore[no-untyped-def]
    return response.json()["error"]["code"]


def submitted_week(ctx: Ctx, role: str, monday: date = PAST_MONDAY, week: str = PAST_WEEK) -> dict:
    """Fill and submit a 47-hour week for ``role``. Returns the submitted week view."""
    c = ctx.as_role(role)
    fill_week(ctx, c, monday)
    sheet_id = week_of(c, ctx.employee_id(role), week)["timesheet_id"]
    r = ctx.post(c, f"{API}/time/timesheets/{sheet_id}/submit")
    assert r.status_code == 200, r.text
    return r.json()


# --- clock and entries ------------------------------------------------------------------


def test_double_clock_in_returns_409(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    c = ctx.as_role("employee")
    first = ctx.post(c, f"{API}/time/clock-in")
    assert first.status_code == 200
    assert first.json()["is_open"] is True
    second = ctx.post(c, f"{API}/time/clock-in")
    assert second.status_code == 409
    assert code(second) == "already_clocked_in"


def test_clock_out_without_clock_in_returns_409(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    r = ctx.post(ctx.as_role("employee"), f"{API}/time/clock-out")
    assert r.status_code == 409
    assert code(r) == "not_clocked_in"


def test_clock_in_and_out_record_minutes_with_break(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    c = ctx.as_role("employee")
    ctx.post(c, f"{API}/time/clock-in")
    ctx.clock.advance(timedelta(hours=8, minutes=30))
    c = ctx.as_role("employee")  # the first session ended while the clock moved on
    out = ctx.post(c, f"{API}/time/clock-out")
    assert out.status_code == 200
    assert out.json()["minutes"] == 480  # 510 minutes minus the 30-minute break
    week = week_of(c, ctx.employee_id("employee"))
    assert week["status"] == "draft"
    assert week["total_minutes"] == 480
    assert week["open_entry"] is None
    assert week["can_edit"] is True


def test_open_entry_is_shown_on_the_week_view(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    c = ctx.as_role("employee")
    ctx.post(c, f"{API}/time/clock-in")
    week = week_of(c, ctx.employee_id("employee"))
    assert week["open_entry"]["is_open"] is True
    assert week["total_minutes"] == 0


def test_cannot_submit_while_clocked_in(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    c = ctx.as_role("employee")
    add_entry(ctx, c, "2026-11-23", "09:00", "12:00")
    ctx.post(c, f"{API}/time/clock-in")
    sheet_id = week_of(c, ctx.employee_id("employee"))["timesheet_id"]
    r = ctx.post(c, f"{API}/time/timesheets/{sheet_id}/submit")
    assert r.status_code == 409
    assert code(r) == "open_entry"


def test_entry_in_locked_week_rejected(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    submitted_week(ctx, "employee")
    c = ctx.as_role("employee")
    added = add_entry(ctx, c, "2026-11-13", "17:00", "18:00")
    assert added.status_code == 409
    assert code(added) == "week_locked"
    entry_id = week_of(c, ctx.employee_id("employee"), PAST_WEEK)["days"][0]["entries"][0]["id"]
    assert c.delete(f"{API}/time/entries/{entry_id}", headers=ctx.csrf(c)).status_code == 409


def test_clock_in_in_a_submitted_week_is_rejected(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    c = ctx.as_role("employee")
    add_entry(ctx, c, "2026-11-23", "09:00", "12:00")
    sheet_id = week_of(c, ctx.employee_id("employee"))["timesheet_id"]
    assert ctx.post(c, f"{API}/time/timesheets/{sheet_id}/submit").status_code == 200
    r = ctx.post(c, f"{API}/time/clock-in")
    assert r.status_code == 409
    assert code(r) == "week_locked"


def test_manual_entry_validation(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    c = ctx.as_role("employee")
    future = add_entry(ctx, c, "2026-11-25", "09:00", "12:00")
    assert future.status_code == 422
    assert code(future) == "future_entry"
    backwards = add_entry(ctx, c, "2026-11-23", "12:00", "09:00")
    assert backwards.status_code == 422
    assert code(backwards) == "invalid_span"
    assert add_entry(ctx, c, "2026-11-23", "09:00", "12:00").status_code == 201
    overlap = add_entry(ctx, c, "2026-11-23", "11:00", "13:00")
    assert overlap.status_code == 422
    assert code(overlap) == "entries_overlap"


def test_day_over_16_hours_returns_422(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    c = ctx.as_role("employee")
    assert add_entry(ctx, c, "2026-11-23", "00:00", "06:00").status_code == 201  # 360
    assert add_entry(ctx, c, "2026-11-23", "06:00", "12:00").status_code == 201  # 360
    assert add_entry(ctx, c, "2026-11-23", "12:00", "15:00").status_code == 201  # 180: 900
    r = add_entry(ctx, c, "2026-11-23", "15:00", "18:00")  # 180 more: 1,080 > 960
    assert r.status_code == 422
    assert code(r) == "day_too_long"


def test_deleting_an_entry_updates_the_totals(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    c = ctx.as_role("employee")
    added = add_entry(ctx, c, "2026-11-23", "09:00", "12:00").json()
    assert week_of(c, ctx.employee_id("employee"))["total_minutes"] == 180
    assert c.delete(f"{API}/time/entries/{added['id']}", headers=ctx.csrf(c)).status_code == 204
    assert week_of(c, ctx.employee_id("employee"))["total_minutes"] == 0


def test_cannot_delete_a_colleagues_entry(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    entry = add_entry(ctx, ctx.as_role("employee"), "2026-11-23", "09:00", "12:00").json()
    mert = ctx.as_role("manager")
    r = mert.delete(f"{API}/time/entries/{entry['id']}", headers=ctx.csrf(mert))
    assert r.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "not_owner"


# --- submit and decide ------------------------------------------------------------------


def test_manager_approves_report_timesheet(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla = ctx.as_role("employee")
    fill_week(ctx, ayla, PAST_MONDAY)
    ayla_id = ctx.employee_id("employee")
    draft = week_of(ayla, ayla_id, PAST_WEEK)
    assert draft["total_minutes"] == 47 * 60
    assert draft["overtime_minutes"] == 120
    assert draft["status"] == "draft"

    sheet_id = draft["timesheet_id"]
    submitted = ctx.post(ayla, f"{API}/time/timesheets/{sheet_id}/submit")
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "submitted"
    assert submitted.json()["can_edit"] is False

    mert = ctx.as_role("manager")
    waiting = week_of(mert, ayla_id, PAST_WEEK)
    assert waiting["can_decide"] is True
    decided = ctx.post(mert, f"{API}/time/timesheets/{sheet_id}/decide", {"decision": "approve"})
    assert decided.status_code == 200
    assert decided.json()["status"] == "approved"
    # Acceptance: a 47-hour week shows 120 overtime minutes after approval.
    assert week_of(ayla, ayla_id, PAST_WEEK)["overtime_minutes"] == 120
    assert len(events(ctx, "hr.timesheet.submitted")) == 1
    assert len(events(ctx, "hr.timesheet.approved")) == 1


def test_rejected_timesheet_can_be_corrected_and_resubmitted(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    submitted = submitted_week(ctx, "employee")
    sheet_id = submitted["timesheet_id"]
    mert = ctx.as_role("manager")
    no_note = ctx.post(mert, f"{API}/time/timesheets/{sheet_id}/decide", {"decision": "reject"})
    assert no_note.status_code == 422
    assert code(no_note) == "note_required"
    rejected = ctx.post(
        mert,
        f"{API}/time/timesheets/{sheet_id}/decide",
        {"decision": "reject", "note": "Friday hours look wrong"},
    )
    assert rejected.json()["status"] == "rejected"
    assert rejected.json()["decision_note"] == "Friday hours look wrong"
    assert len(events(ctx, "hr.timesheet.rejected")) == 1

    ayla = ctx.as_role("employee")
    assert add_entry(ctx, ayla, "2026-11-14", "10:00", "12:00").status_code == 201  # Saturday
    again = ctx.post(ayla, f"{API}/time/timesheets/{sheet_id}/submit")
    assert again.status_code == 200
    assert again.json()["status"] == "submitted"
    assert again.json()["decision_note"] is None


def test_manager_cannot_decide_own_timesheet(ctx: Ctx) -> None:
    wipe_time(ctx, "manager")
    sheet = submitted_week(ctx, "manager")
    mert = ctx.as_role("manager")
    r = ctx.post(
        mert, f"{API}/time/timesheets/{sheet['timesheet_id']}/decide", {"decision": "approve"}
    )
    assert r.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "self_decision"
    # HR may decide it.
    hr = ctx.as_role("hr_specialist")
    ok = ctx.post(
        hr, f"{API}/time/timesheets/{sheet['timesheet_id']}/decide", {"decision": "approve"}
    )
    assert ok.status_code == 200


def test_manager_cannot_decide_a_non_reports_timesheet(ctx: Ctx) -> None:
    wipe_time(ctx, "hr_specialist")
    sheet = submitted_week(ctx, "hr_specialist")
    mert = ctx.as_role("manager")
    r = ctx.post(
        mert, f"{API}/time/timesheets/{sheet['timesheet_id']}/decide", {"decision": "approve"}
    )
    assert r.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "not_in_scope"


def test_employee_cannot_decide_a_timesheet(ctx: Ctx) -> None:
    wipe_time(ctx, "manager")
    sheet = submitted_week(ctx, "manager")
    r = ctx.post(
        ctx.as_role("employee"),
        f"{API}/time/timesheets/{sheet['timesheet_id']}/decide",
        {"decision": "approve"},
    )
    assert r.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "missing_permission"


def test_only_a_submitted_timesheet_can_be_decided(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla = ctx.as_role("employee")
    fill_week(ctx, ayla, PAST_MONDAY)
    sheet_id = week_of(ayla, ctx.employee_id("employee"), PAST_WEEK)["timesheet_id"]
    r = ctx.post(
        ctx.as_role("manager"), f"{API}/time/timesheets/{sheet_id}/decide", {"decision": "approve"}
    )
    assert r.status_code == 409
    assert code(r) == "not_submitted"


def test_only_the_owner_can_submit(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla = ctx.as_role("employee")
    fill_week(ctx, ayla, PAST_MONDAY)
    sheet_id = week_of(ayla, ctx.employee_id("employee"), PAST_WEEK)["timesheet_id"]
    r = ctx.post(ctx.as_role("manager"), f"{API}/time/timesheets/{sheet_id}/submit")
    assert r.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "not_owner"
    assert week_of(ayla, ctx.employee_id("employee"), PAST_WEEK)["status"] == "draft"


def test_empty_week_cannot_be_submitted(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    c = ctx.as_role("employee")
    entry = add_entry(ctx, c, "2026-11-23", "09:00", "12:00").json()
    c.delete(f"{API}/time/entries/{entry['id']}", headers=ctx.csrf(c))
    sheet_id = week_of(c, ctx.employee_id("employee"))["timesheet_id"]
    r = ctx.post(c, f"{API}/time/timesheets/{sheet_id}/submit")
    assert r.status_code == 422
    assert code(r) == "empty_week"


def test_overtime_annual_cap_rejected_on_submit(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    emp = ctx.employee_id("employee")
    now = datetime(2026, 3, 20, tzinfo=UTC)
    with ctx.db() as db, db.begin():
        for week, minutes in ((10, 8000), (11, 8100)):
            db.add(
                HrTimesheet(
                    employee_id=emp,
                    iso_year=2026,
                    iso_week=week,
                    status="approved",
                    total_minutes=2700 + minutes,
                    overtime_minutes=minutes,
                    submitted_at=now,
                    decided_at=now,
                )
            )
    ayla = ctx.as_role("employee")
    fill_week(ctx, ayla, PAST_MONDAY)  # 120 overtime minutes: 16,100 + 120 > 16,200
    sheet_id = week_of(ayla, emp, PAST_WEEK)["timesheet_id"]
    refused = ctx.post(ayla, f"{API}/time/timesheets/{sheet_id}/submit")
    assert refused.status_code == 422
    assert code(refused) == "overtime_cap"
    assert week_of(ayla, emp, PAST_WEEK)["status"] == "draft"

    with ctx.db() as db, db.begin():  # 16,080 + 120 is exactly the cap, which is allowed
        sheet = db.execute(
            select(HrTimesheet).where(HrTimesheet.employee_id == emp, HrTimesheet.iso_week == 11)
        ).scalar_one()
        sheet.overtime_minutes = 8080
    assert ctx.post(ayla, f"{API}/time/timesheets/{sheet_id}/submit").status_code == 200


# --- who can read time ------------------------------------------------------------------


def test_employee_cannot_read_colleague_timesheet(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    r = ayla.get(f"{API}/time/timesheets/{ctx.employee_id('manager')}", params={"week": WEEK})
    assert r.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "not_self_team_or_hr"


def test_manager_reads_reports_but_not_other_teams(ctx: Ctx) -> None:
    mert = ctx.as_role("manager")
    assert mert.get(f"{API}/time/timesheets/{ctx.employee_id('employee')}").status_code == 200
    r = mert.get(f"{API}/time/timesheets/{ctx.employee_id('hr_specialist')}")
    assert r.status_code == 403


def test_hr_reads_any_timesheet(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    assert hr.get(f"{API}/time/timesheets/{ctx.employee_id('employee')}").status_code == 200
    assert hr.get(f"{API}/time/timesheets/999999").status_code == 404


def test_week_parameter_is_validated(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    emp = ctx.employee_id("employee")
    assert ayla.get(f"{API}/time/timesheets/{emp}", params={"week": "2026-48"}).status_code == 422
    bad = ayla.get(f"{API}/time/timesheets/{emp}", params={"week": "2026-W60"})
    assert bad.status_code == 422
    assert code(bad) == "invalid_week"
    assert ayla.get(f"{API}/time/timesheets/{emp}").json()["week"] == WEEK  # default: this week


def test_system_roles_have_no_time_access(ctx: Ctx) -> None:
    for role in ("system_admin", "auditor"):
        c = ctx.as_role(role)
        assert ctx.post(c, f"{API}/time/clock-in").status_code == 403
        assert c.get(f"{API}/time/team").status_code == 403


def test_writes_need_the_csrf_header(ctx: Ctx) -> None:
    c = ctx.as_role("employee")
    assert c.post(f"{API}/time/clock-in").status_code == 403


# --- team week --------------------------------------------------------------------------


def test_team_week_lists_reports_with_status(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    submitted_week(ctx, "employee")
    mert = ctx.as_role("manager")
    team = mert.get(f"{API}/time/team", params={"week": PAST_WEEK}).json()
    rows = {r["employee_id"]: r for r in team["rows"]}
    ayla = rows[ctx.employee_id("employee")]
    assert ayla["status"] == "submitted"
    assert ayla["overtime_minutes"] == 120
    assert ayla["can_decide"] is True
    assert ctx.employee_id("manager") not in rows  # a manager does not see themself
    assert ctx.employee_id("hr_specialist") not in rows


def test_team_week_for_hr_needs_a_department(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    missing = hr.get(f"{API}/time/team", params={"week": WEEK})
    assert missing.status_code == 422
    assert code(missing) == "department_required"
    dept = next(
        d["id"] for d in hr.get("/api/v1/directory/departments").json() if d["code"] == "ENG"
    )
    rows = hr.get(f"{API}/time/team", params={"week": WEEK, "department_id": dept}).json()["rows"]
    assert ctx.employee_id("employee") in {r["employee_id"] for r in rows}


def test_employee_cannot_open_the_team_week(ctx: Ctx) -> None:
    r = ctx.as_role("employee").get(f"{API}/time/team")
    assert r.status_code == 403


# --- absences ---------------------------------------------------------------------------


def record(ctx: Ctx, c, role: str, kind: str, start: str, end: str, note: str | None = None):  # type: ignore[no-untyped-def]
    return ctx.post(
        c,
        f"{API}/absences",
        {
            "employee_id": ctx.employee_id(role),
            "kind": kind,
            "start_date": start,
            "end_date": end,
            "note": note,
        },
    )


def test_sick_absence_books_sick_balance(ctx: Ctx) -> None:
    wipe_time(ctx, "employee", absences=True)
    set_balance(ctx, "employee", "sick", 10, 1)
    hr = ctx.as_role("hr_specialist")
    r = record(ctx, hr, "employee", "sick", "2026-11-23", "2026-11-24", "flu")
    assert r.status_code == 201
    assert Decimal(r.json()["days"]) == 2
    assert balance(ctx, "employee", "sick").used_days == Decimal(3)
    ledger = ctx.as_role("employee").get(f"{API}/leave/{ctx.employee_id('employee')}/ledger").json()
    line = ledger["entries"][0]
    assert (line["source"], Decimal(line["delta_days"]), line["leave_type"]) == (
        "absence",
        Decimal(-2),
        "sick",
    )
    assert line["reference"] == f"absence:{r.json()['id']}"
    assert len(events(ctx, "hr.absence.recorded")) == 1


def test_sick_absence_beyond_balance_returns_409(ctx: Ctx) -> None:
    wipe_time(ctx, "employee", absences=True)
    set_balance(ctx, "employee", "sick", 10, 9)
    r = record(ctx, ctx.as_role("hr_specialist"), "employee", "sick", "2026-11-23", "2026-11-25")
    assert r.status_code == 409
    assert code(r) == "insufficient_balance"
    assert balance(ctx, "employee", "sick").used_days == Decimal(9)
    with ctx.db() as db:  # nothing was kept: the absence row rolled back with the booking
        count = db.execute(
            select(func.count())
            .select_from(HrAbsence)
            .where(HrAbsence.employee_id == ctx.employee_id("employee"))
        ).scalar_one()
    assert count == 0


def test_sick_absence_across_new_year_splits_by_year(ctx: Ctx) -> None:
    wipe_time(ctx, "employee", absences=True)
    set_balance(ctx, "employee", "sick", 10, 0)
    hr = ctx.as_role("hr_specialist")
    # 2027 has no balance yet, so the second half cannot be booked.
    blocked = record(ctx, hr, "employee", "sick", "2026-12-30", "2027-01-04")
    assert blocked.status_code == 409
    assert ctx.post(hr, f"{API}/leave/entitlements/run", {"year": 2027}).status_code == 200
    ok = record(ctx, hr, "employee", "sick", "2026-12-30", "2027-01-04")
    assert ok.status_code == 201
    assert Decimal(ok.json()["days"]) == 4  # Wed, Thu, Fri... 30 Dec, 31 Dec, 1 Jan, 4 Jan
    assert balance(ctx, "employee", "sick", 2026).used_days == Decimal(2)
    assert balance(ctx, "employee", "sick", 2027).used_days == Decimal(2)


def test_unpaid_and_unexcused_absence_leave_balances_alone(ctx: Ctx) -> None:
    wipe_time(ctx, "employee", absences=True)
    before = {t: balance(ctx, "employee", t).used_days for t in ("annual", "sick", "personal")}
    hr = ctx.as_role("hr_specialist")
    assert record(ctx, hr, "employee", "unpaid", "2026-11-02", "2026-11-03").status_code == 201
    assert record(ctx, hr, "employee", "unexcused", "2026-11-04", "2026-11-04").status_code == 201
    after = {t: balance(ctx, "employee", t).used_days for t in ("annual", "sick", "personal")}
    assert after == before


def test_absence_validation(ctx: Ctx) -> None:
    wipe_time(ctx, "employee", absences=True)
    hr = ctx.as_role("hr_specialist")
    weekend = record(ctx, hr, "employee", "unpaid", "2026-11-28", "2026-11-29")
    assert weekend.status_code == 422
    assert code(weekend) == "no_working_days"
    backwards = record(ctx, hr, "employee", "unpaid", "2026-11-05", "2026-11-04")
    assert backwards.status_code == 422
    assert record(ctx, hr, "employee", "unpaid", "2026-11-03", "2026-11-05").status_code == 201
    overlap = record(ctx, hr, "employee", "unexcused", "2026-11-05", "2026-11-06")
    assert overlap.status_code == 409
    assert code(overlap) == "absence_overlap"
    bad_kind = ctx.post(
        hr,
        f"{API}/absences",
        {
            "employee_id": ctx.employee_id("employee"),
            "kind": "holiday",
            "start_date": "2026-11-03",
            "end_date": "2026-11-03",
        },
    )
    assert bad_kind.status_code == 422
    unknown = ctx.post(
        hr,
        f"{API}/absences",
        {
            "employee_id": 999999,
            "kind": "sick",
            "start_date": "2026-11-03",
            "end_date": "2026-11-03",
        },
    )
    assert unknown.status_code == 404


def test_hr_cannot_record_own_absence_and_managers_cannot_record(ctx: Ctx) -> None:
    hr = ctx.as_role("hr_specialist")
    own = record(ctx, hr, "hr_specialist", "sick", "2026-11-23", "2026-11-23")
    assert own.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "self_change"
    mert = ctx.as_role("manager")
    assert record(ctx, mert, "employee", "sick", "2026-11-23", "2026-11-23").status_code == 403


def test_manager_sees_absence_without_kind(ctx: Ctx) -> None:
    wipe_time(ctx, "employee", absences=True)
    set_balance(ctx, "employee", "sick", 10, 0)
    record(
        ctx, ctx.as_role("hr_specialist"), "employee", "sick", "2026-11-23", "2026-11-23", "private"
    )
    ayla_id = ctx.employee_id("employee")

    def first(client):  # type: ignore[no-untyped-def]
        return client.get(f"{API}/absences", params={"employee_id": ayla_id}).json()["items"][0]

    seen_by_manager = first(ctx.as_role("manager"))
    assert seen_by_manager["kind"] == "absent"
    assert seen_by_manager["note"] is None
    assert first(ctx.as_role("employee"))["kind"] == "sick"
    assert first(ctx.as_role("employee"))["note"] == "private"
    assert first(ctx.as_role("hr_admin"))["kind"] == "sick"


def test_absence_list_scope(ctx: Ctx) -> None:
    ayla = ctx.as_role("employee")
    own = ayla.get(f"{API}/absences").json()
    assert {i["employee_id"] for i in own["items"]} <= {ctx.employee_id("employee")}
    denied = ayla.get(f"{API}/absences", params={"employee_id": ctx.employee_id("manager")})
    assert denied.status_code == 403
    other_team = ctx.as_role("manager").get(
        f"{API}/absences", params={"employee_id": ctx.employee_id("hr_specialist")}
    )
    assert other_team.status_code == 403
    everyone = ctx.as_role("hr_admin").get(f"{API}/absences", params={"limit": 5}).json()
    assert everyone["total"] > 5
    assert len(everyone["items"]) == 5


# --- flexible work ----------------------------------------------------------------------


def flex(ctx: Ctx, c, **overrides):  # type: ignore[no-untyped-def]
    body = {"kind": "remote_days", "weekdays": ["MON", "FRI"], "start_date": "2026-12-01"}
    return ctx.post(c, f"{API}/flex", {**body, **overrides})


def test_flex_request_decided_by_manager_only(ctx: Ctx) -> None:
    wipe_time(ctx, "employee", "hr_specialist", "manager")
    ayla = ctx.as_role("employee")
    created = flex(ctx, ayla)
    assert created.status_code == 201
    flex_id = created.json()["id"]
    assert created.json()["status"] == "requested"
    assert created.json()["weekdays"] == ["MON", "FRI"]

    assert (
        ctx.post(ayla, f"{API}/flex/{flex_id}/decide", {"decision": "approve"}).status_code == 403
    )
    assert denials(ctx)[-1].details["reason"] == "missing_permission"

    # A manager of another team may not decide it, but the line manager may.
    selin = ctx.as_role("hr_specialist")
    selin_request = flex(
        ctx, selin, kind="compressed_week", weekdays=["MON", "TUE", "WED", "THU"], weekly_hours=40
    )
    refused = ctx.post(
        ctx.as_role("manager"),
        f"{API}/flex/{selin_request.json()['id']}/decide",
        {"decision": "approve"},
    )
    assert refused.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "not_in_scope"

    mert = ctx.as_role("manager")
    decided = ctx.post(mert, f"{API}/flex/{flex_id}/decide", {"decision": "approve", "note": "ok"})
    assert decided.status_code == 200
    assert decided.json()["status"] == "approved"
    again = ctx.post(mert, f"{API}/flex/{flex_id}/decide", {"decision": "reject"})
    assert again.status_code == 409
    assert code(again) == "not_requested"
    assert len(events(ctx, "hr.flex.requested")) == 2
    assert len(events(ctx, "hr.flex.decided")) == 1


def test_manager_cannot_decide_own_flex_request(ctx: Ctx) -> None:
    wipe_time(ctx, "manager")
    mert = ctx.as_role("manager")
    flex_id = flex(ctx, mert).json()["id"]
    r = ctx.post(mert, f"{API}/flex/{flex_id}/decide", {"decision": "approve"})
    assert r.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "self_decision"
    hr = ctx.as_role("hr_admin")  # HR may decide it
    assert ctx.post(hr, f"{API}/flex/{flex_id}/decide", {"decision": "reject"}).status_code == 200


def test_flex_validation_and_overlap(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla = ctx.as_role("employee")
    no_days = flex(ctx, ayla, weekdays=[])
    assert no_days.status_code == 422
    assert code(no_days) == "weekdays_required"
    assert code(flex(ctx, ayla, start_date="2026-11-01")) == "start_in_past"
    assert code(flex(ctx, ayla, kind="reduced_hours", weekdays=[])) == "hours_required"
    assert flex(ctx, ayla, kind="nonsense").status_code == 422
    assert flex(ctx, ayla).status_code == 201
    overlap = flex(ctx, ayla, weekdays=["WED"])
    assert overlap.status_code == 409
    assert code(overlap) == "flex_overlap"


def test_flex_visibility(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla = ctx.as_role("employee")
    flex(ctx, ayla)
    ayla_id = ctx.employee_id("employee")
    assert len(ayla.get(f"{API}/flex").json()) == 1
    assert (
        ayla.get(f"{API}/flex", params={"employee_id": ctx.employee_id("manager")}).status_code
        == 403
    )
    assert ayla.get(f"{API}/flex", params={"scope": "team"}).status_code == 403
    mert = ctx.as_role("manager")
    assert len(mert.get(f"{API}/flex", params={"employee_id": ayla_id}).json()) == 1
    waiting = mert.get(f"{API}/flex", params={"scope": "team", "status": "requested"}).json()
    mine = next(f for f in waiting if f["employee_id"] == ayla_id)
    assert mine["can_decide"] is True
    assert all(f["employee_id"] != ctx.employee_id("manager") for f in waiting)
    team_rows = mert.get(f"{API}/time/team").json()["rows"]
    assert {r["employee_id"]: r["pending_flex"] for r in team_rows}[ayla_id] == 1


def test_approved_arrangement_past_its_end_date_shows_as_ended(ctx: Ctx) -> None:
    wipe_time(ctx, "employee")
    ayla_id = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        db.add(
            HrFlexArrangement(
                employee_id=ayla_id,
                kind="remote_days",
                weekdays="MON",
                start_date=date(2026, 1, 5),
                end_date=date(2026, 6, 30),
                status="approved",
                requested_at=datetime(2026, 1, 1, tzinfo=UTC),
            )
        )
    items = ctx.as_role("employee").get(f"{API}/flex").json()
    assert items[0]["status"] == "ended"


def approved_flex(ctx: Ctx, role: str = "employee", **overrides) -> int:  # type: ignore[no-untyped-def]
    """Request an arrangement as ``role`` and have HR approve it. Returns its id."""
    wipe_time(ctx, role)
    flex_id = flex(ctx, ctx.as_role(role), **overrides).json()["id"]
    decided = ctx.post(
        ctx.as_role("hr_admin"), f"{API}/flex/{flex_id}/decide", {"decision": "approve"}
    )
    assert decided.status_code == 200, decided.text
    return flex_id


def test_employee_ends_own_approved_arrangement_today(ctx: Ctx) -> None:
    set_clock(ctx, 2026, 12, 10)
    flex_id = approved_flex(ctx, start_date="2026-12-10", end_date="2027-03-31")
    ayla = ctx.as_role("employee")
    assert ayla.get(f"{API}/flex").json()[0]["can_end"] is True
    ended = ctx.post(ayla, f"{API}/flex/{flex_id}/end")
    assert ended.status_code == 200, ended.text
    assert ended.json()["status"] == "ended"
    assert ended.json()["end_date"] == "2026-12-10"  # today, never an earlier day
    assert ended.json()["can_end"] is False
    assert events(ctx, "hr.flex.decided")[-1].details["decision"] == "end"


def test_line_manager_and_hr_may_end_a_reports_arrangement(ctx: Ctx) -> None:
    set_clock(ctx, 2026, 12, 10)
    first = approved_flex(ctx, start_date="2026-12-10")
    by_manager = ctx.post(ctx.as_role("manager"), f"{API}/flex/{first}/end")
    assert by_manager.status_code == 200
    assert by_manager.json()["status"] == "ended"
    second = approved_flex(ctx, start_date="2026-12-10")
    by_hr = ctx.post(ctx.as_role("hr_admin"), f"{API}/flex/{second}/end")
    assert by_hr.status_code == 200
    assert by_hr.json()["status"] == "ended"


def test_others_cannot_end_an_arrangement_and_the_denial_is_audited(ctx: Ctx) -> None:
    set_clock(ctx, 2026, 12, 10)
    selin_flex = approved_flex(ctx, "hr_specialist", start_date="2026-12-10")
    before = len(denials(ctx))
    # Mert manages Ayla, not Selin.
    not_the_line = ctx.post(ctx.as_role("manager"), f"{API}/flex/{selin_flex}/end")
    assert not_the_line.status_code == 403
    assert denials(ctx)[-1].details["reason"] == "not_in_scope"
    # A colleague with no reports and no HR rights is refused too.
    mert_flex = approved_flex(ctx, "manager", start_date="2026-12-10")
    colleague = ctx.post(ctx.as_role("employee"), f"{API}/flex/{mert_flex}/end")
    assert colleague.status_code == 403
    assert len(denials(ctx)) == before + 2
    with ctx.db() as db:
        assert db.get(HrFlexArrangement, selin_flex).status == "approved"  # type: ignore[union-attr]
        assert db.get(HrFlexArrangement, mert_flex).status == "approved"  # type: ignore[union-attr]


def test_ending_twice_returns_409(ctx: Ctx) -> None:
    set_clock(ctx, 2026, 12, 10)
    flex_id = approved_flex(ctx, start_date="2026-12-10")
    ayla = ctx.as_role("employee")
    assert ctx.post(ayla, f"{API}/flex/{flex_id}/end").status_code == 200
    again = ctx.post(ayla, f"{API}/flex/{flex_id}/end")
    assert again.status_code == 409
    assert code(again) == "already_ended"


def test_arrangement_that_ended_in_the_past_cannot_be_ended_again(ctx: Ctx) -> None:
    """Ending is never back-dated: a passed end date stays and the call is a 409."""
    wipe_time(ctx, "employee")
    ayla_id = ctx.employee_id("employee")
    with ctx.db() as db, db.begin():
        row = HrFlexArrangement(
            employee_id=ayla_id,
            kind="remote_days",
            weekdays="MON",
            start_date=date(2026, 1, 5),
            end_date=date(2026, 6, 30),
            status="approved",
            requested_at=datetime(2026, 1, 1, tzinfo=UTC),
        )
        db.add(row)
        db.flush()
        flex_id = row.id
    r = ctx.post(ctx.as_role("employee"), f"{API}/flex/{flex_id}/end")
    assert r.status_code == 409
    assert code(r) == "already_ended"
    with ctx.db() as db:
        assert db.get(HrFlexArrangement, flex_id).end_date == date(2026, 6, 30)  # type: ignore[union-attr]


def test_only_an_approved_arrangement_can_be_ended(ctx: Ctx) -> None:
    set_clock(ctx, 2026, 12, 10)
    wipe_time(ctx, "employee")
    ayla = ctx.as_role("employee")
    flex_id = flex(ctx, ayla, start_date="2026-12-10").json()["id"]
    r = ctx.post(ayla, f"{API}/flex/{flex_id}/end")
    assert r.status_code == 409
    assert code(r) == "not_approved"
    assert ctx.post(ayla, f"{API}/flex/999999/end").status_code == 404


def test_ending_an_arrangement_that_has_not_started_keeps_its_start_day(ctx: Ctx) -> None:
    set_clock(ctx, 2026, 12, 10)
    flex_id = approved_flex(ctx, start_date="2026-12-21")
    ended = ctx.post(ctx.as_role("employee"), f"{API}/flex/{flex_id}/end")
    assert ended.status_code == 200
    assert ended.json()["end_date"] == "2026-12-21"  # not before it starts
    # After ending, the same dates can be requested again.
    assert flex(ctx, ctx.as_role("employee"), start_date="2026-12-21").status_code == 201


def test_clock_entry_keeps_its_work_date_across_midnight(ctx: Ctx) -> None:
    """A clock entry keeps the work date of its clock-in, even when the week ends before out."""
    wipe_time(ctx, "employee")
    set_clock(ctx, 2026, 11, 29, 20, 0)  # Sunday evening, last day of W48
    c = ctx.as_role("employee")
    ctx.post(c, f"{API}/time/clock-in")
    ctx.clock.advance(timedelta(hours=5))  # Monday 01:00, next ISO week
    c = ctx.as_role("employee")
    out = ctx.post(c, f"{API}/time/clock-out")
    assert out.status_code == 200
    assert out.json()["work_date"] == "2026-11-29"
    assert week_of(c, ctx.employee_id("employee"), "2026-W48")["total_minutes"] == 300
    assert week_of(c, ctx.employee_id("employee"), "2026-W49")["total_minutes"] == 0
