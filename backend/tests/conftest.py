"""Shared fixtures. Each test gets an isolated database, a frozen clock and a seeded
fictional organisation (QA-TEST-001).

By default tests use in-memory SQLite. Set PEOPLEOS_TEST_DATABASE_URL to a PostgreSQL
URL to run the same suite against PostgreSQL (CI does this).
"""

from __future__ import annotations

import os
from collections.abc import Iterator
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import FrozenClock
from app.core.config import Settings
from app.main import create_app
from app.models_registry import metadata
from app.modules.core_hr.models import HrEmployee
from app.platform.identity.passwords import PasswordHasher
from app.seed import DEMO_ACCOUNTS, seed

PASSWORD = "Correct-Horse-411"
EMAILS = {d.role.value: d.email for d in DEMO_ACCOUNTS}


@dataclass
class Ctx:
    client: TestClient
    clock: FrozenClock
    settings: Settings

    def db(self) -> Session:
        return self.client.app.state.container.session_factory()

    def employee_id(self, role: str) -> int:
        with self.db() as db:
            return db.execute(
                select(HrEmployee.id).where(HrEmployee.work_email == EMAILS[role])
            ).scalar_one()

    def login(self, role: str, client: TestClient | None = None) -> TestClient:
        c = client or self.client
        r = c.post("/api/v1/auth/login", json={"email": EMAILS[role], "password": PASSWORD})
        assert r.status_code == 200, r.text
        return c

    def csrf(self, client: TestClient | None = None) -> dict[str, str]:
        c = client or self.client
        return {self.settings.csrf_header_name: c.cookies.get(self.settings.csrf_cookie_name)}

    def new_client(self) -> TestClient:
        return TestClient(self.client.app)

    def as_role(self, role: str) -> TestClient:
        """A fresh client signed in as ``role`` (several users in one test)."""
        return self.login(role, self.new_client())

    def post(self, c: TestClient, path: str, json: object = None, **kw: object):  # type: ignore[no-untyped-def]
        headers = {**self.csrf(c), **kw.pop("headers", {})}  # type: ignore[dict-item]
        return c.post(path, json=json, headers=headers, **kw)  # type: ignore[arg-type]

    def put(self, c: TestClient, path: str, json: object = None):  # type: ignore[no-untyped-def]
        return c.put(path, json=json, headers=self.csrf(c))

    def relay(self) -> int:
        """Deliver pending outbox events, as the worker process would."""
        from app.platform.notifications.relay import OutboxRelay

        return OutboxRelay(self.client.app.state.container.session_factory, self.clock).run_once()

    def user_id(self, role: str) -> int:
        from app.platform.identity.models import UserAccount

        with self.db() as db:
            return db.execute(
                select(UserAccount.id).where(UserAccount.email == EMAILS[role])
            ).scalar_one()


def _settings() -> Settings:
    url = os.environ.get("PEOPLEOS_TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
    return Settings(
        environment="test", database_url=url, scrypt_n=2**10, log_json=True, log_level="WARNING"
    )


@pytest.fixture
def ctx() -> Iterator[Ctx]:
    settings = _settings()
    clock = FrozenClock()
    app = create_app(settings, clock)
    engine = app.state.container.engine
    metadata.drop_all(engine)
    metadata.create_all(engine)
    with app.state.container.session_factory() as db, db.begin():
        seed(
            db,
            employees=40,
            password=PASSWORD,
            hasher=PasswordHasher(n=2**10),
            year=clock.now().year,
        )
    with TestClient(app) as client:
        yield Ctx(client, clock, settings)
    metadata.drop_all(engine)
    engine.dispose()
