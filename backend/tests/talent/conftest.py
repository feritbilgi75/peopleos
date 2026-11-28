"""Shared fixtures for the Module 2 (talent) tests.

``ctx`` comes from ``tests/conftest.py`` (isolated database, frozen clock, seeded
fictional organisation). Each fixture below is a separate client already signed in
as one demo account, so a test can use several people at once. Roles are the fixed
platform roles; the hiring manager is a manager.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tests.conftest import Ctx


@pytest.fixture
def hr(ctx: Ctx) -> TestClient:
    """HR specialist (Selin Aydın)."""
    return ctx.as_role("hr_specialist")


@pytest.fixture
def hr_admin(ctx: Ctx) -> TestClient:
    """Head of People Operations (Deniz Arslan)."""
    return ctx.as_role("hr_admin")


@pytest.fixture
def hiring_manager(ctx: Ctx) -> TestClient:
    """Engineering manager (Mert Kaya): raises requisitions and decides hires."""
    return ctx.as_role("manager")


@pytest.fixture
def manager(ctx: Ctx) -> TestClient:
    """Engineering manager (Mert Kaya) acting as the line manager of the demo employee."""
    return ctx.as_role("manager")


@pytest.fixture
def employee(ctx: Ctx) -> TestClient:
    """Software engineer (Ayla Demir), a direct report of the manager."""
    return ctx.as_role("employee")
