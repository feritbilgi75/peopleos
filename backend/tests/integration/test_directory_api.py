"""FR-PLAT-006 / QA-PRIV-001 / QA-PERF-002: directory over the synthetic Core HR adapter."""

from tests.conftest import Ctx

RESTRICTED = {"birth_date", "phone", "home_city", "hire_date", "employment_type", "employee_number"}


def test_search_paginates_and_labels_synthetic_data(ctx: Ctx) -> None:
    ctx.login("employee")
    page = ctx.client.get("/api/v1/directory/employees", params={"limit": 5}).json()
    assert len(page["items"]) == 5 and page["total"] >= 40
    assert "Fictional" in page["data_notice"]
    nxt = ctx.client.get("/api/v1/directory/employees", params={"limit": 5, "offset": 5}).json()
    assert {e["id"] for e in page["items"]}.isdisjoint({e["id"] for e in nxt["items"]})
    # List rows never carry restricted fields, whoever asks.
    assert RESTRICTED.isdisjoint(page["items"][0])


def test_search_filters_by_name_and_escapes_wildcards(ctx: Ctx) -> None:
    ctx.login("employee")
    hits = ctx.client.get("/api/v1/directory/employees", params={"q": "mert kaya"}).json()
    assert [e["last_name"] for e in hits["items"]] == ["Kaya"]
    assert ctx.client.get("/api/v1/directory/employees", params={"q": "%"}).json()["total"] == 0


def test_page_size_capped(ctx: Ctx) -> None:
    ctx.login("employee")
    assert ctx.client.get("/api/v1/directory/employees", params={"limit": 101}).status_code == 422
    assert ctx.client.get("/api/v1/directory/employees", params={"limit": 0}).status_code == 422


def test_field_level_minimisation(ctx: Ctx) -> None:
    ctx.login("employee")
    peer = ctx.employee_id("hr_specialist")
    me = ctx.employee_id("employee")
    peer_view = ctx.client.get(f"/api/v1/directory/employees/{peer}").json()
    own_view = ctx.client.get(f"/api/v1/directory/employees/{me}").json()
    assert peer_view["view"] == "basic" and RESTRICTED.isdisjoint(peer_view)
    assert own_view["view"] == "full" and set(own_view) >= RESTRICTED


def test_manager_sees_full_profile_of_report_only(ctx: Ctx) -> None:
    ctx.login("manager")
    report = ctx.client.get(f"/api/v1/directory/employees/{ctx.employee_id('employee')}").json()
    stranger = ctx.client.get(f"/api/v1/directory/employees/{ctx.employee_id('hr_admin')}").json()
    assert report["relationship"] == "report" and report["view"] == "full"
    assert stranger["view"] == "basic"


def test_leave_balances_self_team_hr(ctx: Ctx) -> None:
    ayla = ctx.employee_id("employee")
    ctx.login("employee")
    own = ctx.client.get(f"/api/v1/directory/employees/{ayla}/leave-balances").json()
    assert {b["leave_type"] for b in own} == {"annual", "sick", "personal"}
    annual = next(b for b in own if b["leave_type"] == "annual")
    assert float(annual["remaining_days"]) == float(annual["entitled_days"]) - float(
        annual["used_days"]
    )
    manager = ctx.login("manager", ctx.new_client())
    assert manager.get(f"/api/v1/directory/employees/{ayla}/leave-balances").status_code == 200
    other = ctx.employee_id("hr_admin")
    assert manager.get(f"/api/v1/directory/employees/{other}/leave-balances").status_code == 403


def test_unknown_employee_is_404(ctx: Ctx) -> None:
    ctx.login("hr_admin")
    assert ctx.client.get("/api/v1/directory/employees/999999").status_code == 404
    assert ctx.client.get("/api/v1/directory/employees/0").status_code == 422


def test_departments(ctx: Ctx) -> None:
    ctx.login("employee")
    assert len(ctx.client.get("/api/v1/directory/departments").json()) == 8
