"""FR-PLAT-005: honest module catalogue."""

from tests.conftest import Ctx


def test_catalogue_lists_four_modules_with_honest_status(ctx: Ctx) -> None:
    ctx.login("employee")
    body = ctx.client.get("/api/v1/modules").json()
    modules = {m["number"]: m for m in body["modules"]}
    assert sorted(modules) == [1, 2, 3, 4]
    # RC-001 resolved: Module 4 is the implemented module, the others are designed only.
    assert modules[4]["status"] == "implemented"
    assert all(f["status"] == "implemented" for f in modules[4]["features"])
    assert {m["status"] for n, m in modules.items() if n != 4} == {"architecture_only"}
    # No feature of an unimplemented module claims to be implemented.
    for n, m in modules.items():
        if n != 4:
            assert all(f["status"] != "implemented" for f in m["features"])
    assert "Marketing Automation" in body["scope_notice"] and "RC-001" in body["scope_notice"]


def test_catalogue_requires_auth(ctx: Ctx) -> None:
    assert ctx.client.get("/api/v1/modules").status_code == 401
