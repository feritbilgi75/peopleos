"""FR-PLAT-005: honest module catalogue."""

from tests.conftest import Ctx


def test_catalogue_lists_four_modules_with_honest_status(ctx: Ctx) -> None:
    ctx.login("employee")
    body = ctx.client.get("/api/v1/modules").json()
    modules = {m["number"]: m for m in body["modules"]}
    assert sorted(modules) == [1, 2, 3, 4]
    # All four modules are built; no leftover "designed only" or "fixture" wording.
    assert {m["status"] for m in modules.values()} == {"implemented"}
    feature_counts = {n: len(m["features"]) for n, m in modules.items()}
    assert feature_counts == {1: 5, 2: 5, 3: 5, 4: 4}
    # Two Module 4 features are only partly built (FR-WORKFLOW-012/013, FR-DECISION-007/008):
    # the catalogue says so and names what is missing. Every other feature is implemented.
    partial = {
        f["key"]: f for m in modules.values() for f in m["features"] if f["status"] == "partial"
    }
    assert sorted(partial) == ["decision-support", "workflows"]
    assert "FR-WORKFLOW-012" in partial["workflows"]["note"]
    assert "FR-WORKFLOW-013" in partial["workflows"]["note"]
    assert "FR-DECISION-007" in partial["decision-support"]["note"]
    assert "FR-DECISION-008" in partial["decision-support"]["note"]
    for m in modules.values():
        for f in m["features"]:
            assert f["status"] in {"implemented", "partial"}
            assert (f["status"] == "partial") == bool(f["note"])
    assert {f["status"] for f in body["platform"]} == {"implemented"}
    notice = body["scope_notice"].lower()
    assert "marketing automation" in notice and "rc-001" in notice
    # The updated handout (1 Dec 2026) asks for the whole HRM; the notice must say so and must
    # not claim that the old reading (Module 4 only) is still the scope.
    assert "implement the whole hrm" in notice
    assert "clarified to mean" not in notice and "confirmed" not in notice
    assert not {"awaiting", "architecture", "not built", "fixture"} & set(notice.split())
    assert "designed but not built" not in notice


ROUTE_PREFIX = {
    "hris": "/api/v1/hr/employees",
    "org": "/api/v1/hr/org",
    "time": "/api/v1/hr/time",
    "payroll": "/api/v1/hr/payroll",
    "ess": "/api/v1/hr/me",
    "ats": "/api/v1/talent/recruiting",
    "onboarding": "/api/v1/talent/lifecycle",
    "performance": "/api/v1/talent/performance",
    "learning": "/api/v1/talent/learning",
    "succession": "/api/v1/talent/career",
    "dashboard": "/api/v1/analytics/indicators",
    "planning": "/api/v1/analytics/forecasts",
    "attrition": "/api/v1/analytics/attrition",
    "skills": "/api/v1/analytics/skills",
    "scenarios": "/api/v1/analytics/scenarios",
    "copilot": "/api/v1/copilot",
    "workflows": "/api/v1/workflows",
    "decision-support": "/api/v1/decision",
    "engagement": "/api/v1/engagement",
}


def test_every_implemented_feature_has_routes_in_the_api(ctx: Ctx) -> None:
    """The catalogue may say "implemented" only when the feature's router has routes."""
    paths = set(ctx.client.app.openapi()["paths"])
    ctx.login("employee")
    features = [
        f["key"] for m in ctx.client.get("/api/v1/modules").json()["modules"] for f in m["features"]
    ]
    assert sorted(features) == sorted(ROUTE_PREFIX), "map every catalogue feature to its routes"
    missing = [k for k in features if not any(p.startswith(ROUTE_PREFIX[k]) for p in paths)]
    assert not missing, f"catalogue says implemented but the API has no routes for: {missing}"


def test_catalogue_requires_auth(ctx: Ctx) -> None:
    assert ctx.client.get("/api/v1/modules").status_code == 401
