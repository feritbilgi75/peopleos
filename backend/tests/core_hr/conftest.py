"""Shared fixtures for Module 1 (Core HR) tests.

They build on ``ctx`` from ``tests/conftest.py`` (isolated database, frozen clock, seeded
fictional organisation). Each fixture returns a fresh client signed in as one demo role, so a
test can use several roles at once. Use ``ctx.post``/``ctx.put`` for CSRF-protected writes.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Ctx


@pytest.fixture
def hr_admin(ctx: Ctx) -> TestClient:
    return ctx.as_role("hr_admin")


@pytest.fixture
def hr_specialist(ctx: Ctx) -> TestClient:
    return ctx.as_role("hr_specialist")


@pytest.fixture
def manager(ctx: Ctx) -> TestClient:
    return ctx.as_role("manager")


@pytest.fixture
def employee(ctx: Ctx) -> TestClient:
    return ctx.as_role("employee")
