"""FR-PLAT-003: role permissions are enforced by the backend, independent of the UI."""

import pytest

from tests.conftest import Ctx


@pytest.mark.parametrize(
    ("role", "path", "status"),
    [
        ("employee", "/api/v1/audit/events", 403),
        ("manager", "/api/v1/audit/events", 403),
        ("hr_admin", "/api/v1/audit/events", 403),
        ("auditor", "/api/v1/audit/events", 200),
        ("auditor", "/api/v1/directory/employees", 403),
        ("system_admin", "/api/v1/directory/employees", 403),
        ("system_admin", "/api/v1/system/metrics", 200),
        ("hr_specialist", "/api/v1/system/metrics", 403),
        ("employee", "/api/v1/directory/employees", 200),
    ],
)
def test_role_permission_matrix(ctx: Ctx, role: str, path: str, status: int) -> None:
    ctx.login(role)
    assert ctx.client.get(path).status_code == status


def test_permission_denial_is_audited(ctx: Ctx) -> None:
    ctx.login("employee")
    assert ctx.client.get("/api/v1/audit/events").status_code == 403
    auditor = ctx.login("auditor", ctx.new_client())
    events = auditor.get("/api/v1/audit/events", params={"event_type": "access.denied"}).json()
    assert events["total"] == 1
    assert events["items"][0]["target"] == "permission:audit:read"
