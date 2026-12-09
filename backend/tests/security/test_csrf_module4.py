"""CSRF on the Module 4 mutation routes (THREAT_MODEL.md T25).

The threat model said a bad-token test over the mutating routes was missing. This file adds
it for Module 4 (the ``experience`` package: workflows, Copilot, decision support,
engagement) and for ``/notifications/read``, which T25 counts with them.

The routes are found from the live app, not listed by hand, so a new Module 4 mutation
route is covered the day it is added. A signed-in user sends the request with the session
cookie but with no CSRF header, an empty one, a wrong one, or a header while the CSRF cookie
is missing. Every one must get 403 ``csrf_failed``, and no row may change.

``csrf_protect`` is a route-level dependency, so it runs before the permission check and
before the body is read. An empty JSON body is enough to tell: a route with no CSRF guard
would answer 422 or 403 with another code.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models_registry import metadata
from app.modules.experience.api import router as experience_router
from app.platform.identity.deps import csrf_protect
from app.platform.notifications.api import router as notifications_router
from tests.conftest import Ctx

MUTATING = {"POST", "PUT", "PATCH", "DELETE"}
MODULE4_PACKAGE = "app.modules.experience"
EXTRA = {("POST", "/api/v1/notifications/read")}  # T25 counts it with Module 4
# Tables that legitimately change on a refused request (denial log, session bookkeeping).
IGNORED_TABLE_PREFIXES = ("audit_", "identity_session")


def _has_csrf(route: APIRoute) -> bool:
    todo = list(route.dependant.dependencies)
    while todo:
        dep = todo.pop()
        if dep.call is csrf_protect:
            return True
        todo.extend(dep.dependencies)
    return False


def _walk(router: APIRouter) -> Iterator[APIRoute]:
    """Every route of a router, also those of routers included into it."""
    for r in router.routes:
        if isinstance(r, APIRoute):
            yield r
        elif hasattr(r, "original_router"):
            yield from _walk(r.original_router)


def _routes(ctx: Ctx) -> list[tuple[str, str, APIRoute]]:
    """``(method, full path, route)`` of every Module 4 mutation route and ``/notifications/read``.

    FastAPI nests included routers, so ``app.routes`` does not list them flat. The routers
    are walked instead, and each path is checked against the live OpenAPI document so a
    wrong prefix cannot make the list quietly empty."""
    paths = ctx.client.get("/api/openapi.json").json()["paths"]
    out: list[tuple[str, str, APIRoute]] = []
    for router in (experience_router, notifications_router):
        for r in _walk(router):
            for method in sorted(r.methods & MUTATING):
                full = "/api/v1" + r.path
                if r.endpoint.__module__.startswith(MODULE4_PACKAGE) or (method, full) in EXTRA:
                    assert method.lower() in paths.get(full, {}), f"{method} {full} not in OpenAPI"
                    out.append((method, full, r))
    return out


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", "1", path)


def _row_counts(db: Session) -> dict[str, int]:
    return {
        t.name: int(db.scalar(select(func.count()).select_from(t)) or 0)
        for t in metadata.sorted_tables
        if not t.name.startswith(IGNORED_TABLE_PREFIXES)
    }


def test_the_route_walk_finds_the_module4_mutations(ctx: Ctx) -> None:
    found = {(m, p) for m, p, _ in _routes(ctx)}
    # T25 counted 14 Module 4 mutation routes plus /notifications/read.
    assert len(found) >= 15, sorted(found)
    for expected in (
        ("POST", "/api/v1/workflows/requests"),
        ("POST", "/api/v1/workflows/tasks/{task_id}/decision"),
        ("POST", "/api/v1/engagement/surveys/{survey_id}/responses"),
        ("POST", "/api/v1/engagement/recognition"),
        ("POST", "/api/v1/decision/recommendations"),
        ("POST", "/api/v1/decision/recommendations/{rec_id}/review"),
        ("POST", "/api/v1/copilot/ask"),
        ("POST", "/api/v1/notifications/read"),
    ):
        assert expected in found, expected


def test_every_module4_mutation_route_declares_the_csrf_dependency(ctx: Ctx) -> None:
    missing = [f"{m} {p}" for m, p, r in _routes(ctx) if not _has_csrf(r)]
    assert missing == [], f"mutation routes without csrf_protect: {missing}"


@pytest.mark.parametrize(
    "variant", ["no_header", "empty_header", "wrong_header", "header_without_cookie"]
)
def test_bad_or_missing_csrf_token_gets_403_on_every_module4_mutation(
    ctx: Ctx, variant: str
) -> None:
    client = ctx.as_role("hr_admin")
    cookie_name = ctx.settings.csrf_cookie_name
    header_name = ctx.settings.csrf_header_name
    good = client.cookies.get(cookie_name)
    assert good, "sign-in sets the CSRF cookie"
    headers: dict[str, str] = {}
    if variant == "empty_header":
        headers = {header_name: ""}
    elif variant == "wrong_header":
        headers = {header_name: good + "x"}
    elif variant == "header_without_cookie":
        headers = {header_name: good}
        client.cookies.delete(cookie_name)  # the session cookie stays; only the CSRF cookie goes
    with ctx.db() as db:
        before = _row_counts(db)
    failures: list[str] = []
    for method, path, _route in _routes(ctx):
        r = client.request(method, _concrete(path), json={}, headers=headers)
        code = (
            r.json().get("error", {}).get("code")
            if r.headers.get("content-type", "").startswith("application/json")
            else None
        )
        if r.status_code != 403 or code != "csrf_failed":
            failures.append(f"{method} {path} -> {r.status_code} {code}")
    assert failures == [], f"{variant}: {failures}"
    with ctx.db() as db:
        assert _row_counts(db) == before, "a refused request must not change any row"


def test_a_cookie_that_differs_from_the_header_is_refused_even_with_a_valid_token_elsewhere(
    ctx: Ctx,
) -> None:
    """A token from another session must not work: the header has to equal this cookie."""
    other = ctx.as_role("manager")
    victim = ctx.as_role("hr_admin")
    stolen = other.cookies.get(ctx.settings.csrf_cookie_name)
    assert stolen and stolen != victim.cookies.get(ctx.settings.csrf_cookie_name)
    r = victim.post(
        "/api/v1/workflows/requests",
        json={},
        headers={ctx.settings.csrf_header_name: stolen},
    )
    assert r.status_code == 403 and r.json()["error"]["code"] == "csrf_failed"


def test_the_same_requests_pass_the_csrf_check_with_the_right_token(ctx: Ctx) -> None:
    """The control: with the matching token the refusal is gone (the route then validates the
    body, so 4xx other than csrf_failed). This shows the tests above fail on CSRF, not on
    something else."""
    client = ctx.as_role("hr_admin")
    for method, path, _route in _routes(ctx):
        r = client.request(method, _concrete(path), json={}, headers=ctx.csrf(client))
        code = r.json().get("error", {}).get("code") if r.status_code >= 400 else None
        assert code != "csrf_failed", f"{method} {path}"
