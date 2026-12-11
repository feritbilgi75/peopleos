"""Access provisioning for joiners and leavers (PDF §2.2.2): recorded mode and signed webhook.

A local HTTP server on 127.0.0.1 stands in for the outside access system. It checks nothing
itself; the tests read what it received (headers, body) and choose its answers.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings
from app.modules.talent.lifecycle import api as lifecycle_api
from app.modules.talent.lifecycle.adapters import (
    RecordedProvisioner,
    WebhookProvisioner,
    build_access_provisioner,
)
from app.modules.talent.lifecycle.models import TaAccessGrant, TaAccessRequest
from app.modules.talent.lifecycle.repository import LifecycleRepository
from app.modules.talent.lifecycle.service import CONFIRMED_NOTE, LifecycleService
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.notifications.models import NtfOutboxEvent
from app.platform.notifications.service import EventPublisher
from tests.conftest import Ctx
from tests.talent.test_lifecycle_api import (
    API,
    _active_case,
    _audit,
    _cid,
    _get,
    _in_days,
    _today,
)

SECRET = "test-only-shared-secret-0123456789abcdef"
PAYLOAD_KEYS = {
    "event",
    "idempotency_key",
    "employee_id",
    "system",
    "case_id",
    "effective_date",
    "requested_at",
}


# --- A local stand-in for the access system --------------------------------------------


@dataclass
class Hit:
    path: str
    headers: dict[str, str]
    body: bytes


@dataclass
class FakeAccessSystem:
    """Answers with the next code from ``codes`` (the last one repeats)."""

    codes: list[int] = field(default_factory=lambda: [200])
    hits: list[Hit] = field(default_factory=list)
    location: str | None = None
    url: str = ""

    def answer(self) -> int:
        return self.codes.pop(0) if len(self.codes) > 1 else self.codes[0]


def _serve(system: FakeAccessSystem) -> tuple[ThreadingHTTPServer, threading.Thread]:
    class Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length)
            headers = {k.lower(): v for k, v in self.headers.items()}
            system.hits.append(Hit(self.path, headers, body))
            code = system.answer()
            self.send_response(code)
            if 300 <= code < 400 and system.location:
                self.send_header("Location", system.location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *args: Any) -> None:  # keep test output quiet
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    system.url = f"http://127.0.0.1:{server.server_address[1]}/hooks/access"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread


@pytest.fixture
def access_system() -> Iterator[FakeAccessSystem]:
    system = FakeAccessSystem()
    server, thread = _serve(system)
    yield system
    server.shutdown()
    thread.join(timeout=5)


@pytest.fixture
def webhook(
    ctx: Ctx, access_system: FakeAccessSystem, monkeypatch: pytest.MonkeyPatch
) -> FakeAccessSystem:
    """Switch the API to the webhook provisioner, pointed at the local server."""
    monkeypatch.setattr(
        lifecycle_api,
        "build_access_provisioner",
        lambda _settings, clock: WebhookProvisioner(access_system.url, SECRET, clock, timeout=3),
    )
    return access_system


def _service(ctx: Ctx, db: Any, system: FakeAccessSystem, max_attempts: int = 5) -> Any:
    """The service as the worker builds it."""
    c = ctx.client.app.state.container
    return LifecycleService(
        LifecycleRepository(db),
        c.ports.core_hr(db),
        c.ports.employee_lifecycle(db),
        AccountDirectory(db),
        EventPublisher(db, ctx.clock),
        AuditService(db, ctx.clock),
        ctx.clock,
        RequestMeta(request_id="worker"),
        provisioner=WebhookProvisioner(system.url, SECRET, ctx.clock, timeout=3),
        max_attempts=max_attempts,
    )


def _worker_run(ctx: Ctx, system: FakeAccessSystem, max_attempts: int = 5) -> int:
    with ctx.db() as db, db.begin():
        return int(_service(ctx, db, system, max_attempts).deliver_due())


def _access_tasks(view: dict[str, Any], category: str = "access_grant") -> list[dict[str, Any]]:
    return [t for t in view["tasks"] if t["category"] == category]


def _requests(ctx: Ctx, case_id: int) -> list[TaAccessRequest]:
    with ctx.db() as db:
        return list(
            db.execute(
                select(TaAccessRequest)
                .where(TaAccessRequest.case_id == case_id)
                .order_by(TaAccessRequest.id)
            ).scalars()
        )


def _onboarding(ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int) -> dict[str, Any]:
    return _active_case(ctx, hr, hr_admin, ayla, kind="onboarding", when=_today(ctx))


def _expected_signature(hit: Hit) -> str:
    ts = hit.headers["x-peopleos-timestamp"]
    mac = hmac.new(SECRET.encode(), ts.encode() + b"." + hit.body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


@pytest.fixture
def ayla(ctx: Ctx) -> int:
    return ctx.employee_id("employee")


# --- Configuration: the URL comes from the operator only ---------------------------------


def _webhook_settings(**over: Any) -> Settings:
    base: dict[str, Any] = {
        "environment": "test",
        "database_url": "sqlite+pysqlite:///:memory:",
        "access_provisioner": "webhook",
        "access_webhook_url": "https://access.corvane.example/hooks",
        "access_webhook_secret": SECRET,
    }
    return Settings(**{**base, **over})


def test_recorded_is_the_default_and_calls_nothing() -> None:
    settings = Settings(environment="test", database_url="sqlite+pysqlite:///:memory:")
    assert settings.access_provisioner == "recorded"
    assert isinstance(build_access_provisioner(settings, _Clock()), RecordedProvisioner)


@pytest.mark.parametrize(
    "url",
    [
        "http://access.corvane.example/hooks",  # plain http to a remote host
        "file:///etc/passwd",
        "ftp://127.0.0.1/x",
        "https://user:pw@access.corvane.example/hooks",  # credentials in the URL
        "/relative/path",
        "",
    ],
)
def test_webhook_url_must_be_https_or_local(url: str) -> None:
    with pytest.raises(ValidationError):
        _webhook_settings(access_webhook_url=url)


def test_webhook_needs_a_long_secret_and_local_http_only_outside_production() -> None:
    with pytest.raises(ValidationError):
        _webhook_settings(access_webhook_secret="short")
    with pytest.raises(ValidationError):
        _webhook_settings(access_webhook_secret=None)
    assert _webhook_settings(access_webhook_url="http://127.0.0.1:9000/hooks")
    with pytest.raises(ValidationError, match="https"):
        _webhook_settings(
            environment="production",
            cookie_secure=True,
            database_url="postgresql+psycopg://u@db/x",
            access_webhook_url="http://localhost:9000/hooks",
        )
    ok = _webhook_settings()
    assert SECRET not in repr(ok) and SECRET not in str(ok.model_dump())
    prov = build_access_provisioner(ok, _Clock())
    assert isinstance(prov, WebhookProvisioner) and SECRET not in repr(prov)


class _Clock:
    def now(self) -> Any:
        from datetime import UTC, datetime

        return datetime(2026, 12, 11, 9, 0, tzinfo=UTC)


# --- Recorded mode keeps today's behaviour -----------------------------------------------


def test_recorded_mode_marks_requests_recorded_and_leaves_tasks_to_people(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int, access_system: FakeAccessSystem
) -> None:
    view = _onboarding(ctx, hr, hr_admin, ayla)
    grants = _access_tasks(view)
    assert grants
    for t in grants:
        req = t["access_request"]
        assert req["mode"] == "recorded" and req["status"] == "recorded"
        assert req["can_retry"] is False and req["attempts"] == 0
        assert t["status"] == "open"
    assert access_system.hits == []  # nothing left PeopleOS
    assert {r.status for r in _requests(ctx, _cid(view))} == {"recorded"}


# --- Webhook mode ------------------------------------------------------------------------


def test_webhook_grant_is_signed_minimal_and_closes_the_task(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int, webhook: FakeAccessSystem
) -> None:
    view = _onboarding(ctx, hr, hr_admin, ayla)
    grants = _access_tasks(view)
    assert grants and len(webhook.hits) == len(grants)
    keys = set()
    for hit in webhook.hits:
        assert hit.path == "/hooks/access"
        assert hit.headers["content-type"] == "application/json"
        assert hit.headers["x-peopleos-event"] == "access.grant"
        assert hmac.compare_digest(hit.headers["x-peopleos-signature"], _expected_signature(hit))
        body = json.loads(hit.body)
        assert set(body) == PAYLOAD_KEYS  # ids and codes only
        assert body["employee_id"] == ayla and body["event"] == "access.grant"
        assert body["idempotency_key"] == hit.headers["idempotency-key"]
        keys.add(body["idempotency_key"])
        assert b"Ayla" not in hit.body and b"@" not in hit.body  # no name, no e-mail
    assert len(keys) == len(grants)
    for t in grants:
        assert t["status"] == "done" and t["note"] == CONFIRMED_NOTE
        assert t["access_request"]["status"] == "provisioned"
        assert t["access_request"]["can_retry"] is False
    with ctx.db() as db:
        rows = db.execute(
            select(TaAccessGrant.status).where(TaAccessGrant.case_id == _cid(view))
        ).scalars()
        assert set(rows) == {"active"}
    assert [e.details["via"] for e in _audit(ctx, "access.granted")] == ["webhook"] * len(grants)


def test_tampered_body_does_not_match_the_signature(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int, webhook: FakeAccessSystem
) -> None:
    _onboarding(ctx, hr, hr_admin, ayla)
    hit = webhook.hits[0]
    forged = Hit(hit.path, hit.headers, hit.body.replace(b'"access.grant"', b'"access.revoke"'))
    assert forged.body != hit.body
    assert hit.headers["x-peopleos-signature"] != _expected_signature(forged)


def test_failure_is_retried_after_a_back_off_with_the_same_key(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int, webhook: FakeAccessSystem
) -> None:
    webhook.codes = [500, 503, 200]  # first two calls fail, the rest succeed
    view = _onboarding(ctx, hr, hr_admin, ayla)
    cid = _cid(view)
    rows = _requests(ctx, cid)
    failed = [r for r in rows if r.status == "failed"]
    assert len(failed) == 2 and {r.last_error for r in failed} == {"http_500", "http_503"}
    assert all(r.attempts == 1 and r.next_attempt_at is not None for r in failed)
    shown = {t["access_request"]["id"]: t for t in _access_tasks(_get(ctx, hr, cid))}
    for r in failed:
        assert shown[r.id]["status"] == "open"
        assert shown[r.id]["access_request"]["status"] == "failed"
        assert shown[r.id]["access_request"]["can_retry"] is True
    # Not yet due: the worker sends nothing.
    before = len(webhook.hits)
    assert _worker_run(ctx, webhook) == 0 and len(webhook.hits) == before
    ctx.clock.advance(timedelta(minutes=5))
    assert _worker_run(ctx, webhook) == 2
    after = {r.id: r for r in _requests(ctx, cid)}
    assert {after[r.id].status for r in failed} == {"provisioned"}
    assert {after[r.id].attempts for r in failed} == {2}
    # Every attempt for one request carried the same idempotency key.
    for r in failed:
        sent = [h for h in webhook.hits if h.headers["idempotency-key"] == r.idempotency_key]
        assert len(sent) == 2
        assert len({json.loads(h.body)["idempotency_key"] for h in sent}) == 1
    # A repeat run sends nothing more: settled requests are not sent twice.
    total = len(webhook.hits)
    ctx.clock.advance(timedelta(hours=1))
    assert _worker_run(ctx, webhook) == 0 and len(webhook.hits) == total


def test_hr_retries_a_failed_request_and_others_cannot(
    ctx: Ctx,
    hr: TestClient,
    hr_admin: TestClient,
    employee: TestClient,
    ayla: int,
    webhook: FakeAccessSystem,
) -> None:
    webhook.codes = [500]
    view = _onboarding(ctx, hr, hr_admin, ayla)
    task = _access_tasks(view)[0]
    rid = task["access_request"]["id"]
    assert task["access_request"]["status"] == "failed"
    denied = ctx.post(employee, f"{API}/access-requests/{rid}/retry")
    assert denied.status_code == 403
    webhook.codes = [200]
    # A URL in the body is ignored: the request goes to the configured address only.
    r = ctx.post(hr, f"{API}/access-requests/{rid}/retry", {"url": "http://169.254.169.254/"})
    assert r.status_code == 200, r.text
    assert r.json()["access_request"]["status"] == "provisioned"
    assert r.json()["status"] == "done"
    assert all(h.path == "/hooks/access" for h in webhook.hits)
    again = ctx.post(hr, f"{API}/access-requests/{rid}/retry")
    assert again.status_code == 409 and again.json()["error"]["code"] == "not_retryable"
    assert len(_audit(ctx, "access.retry_requested")) == 1
    assert ctx.post(hr, f"{API}/access-requests/999999/retry").status_code == 404


def test_last_failed_attempt_stops_and_tells_hr(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int, webhook: FakeAccessSystem
) -> None:
    webhook.codes = [500]
    view = _onboarding(ctx, hr, hr_admin, ayla)
    cid = _cid(view)
    n = len(_access_tasks(view))
    ctx.clock.advance(timedelta(minutes=5))
    assert _worker_run(ctx, webhook, max_attempts=2) == n
    rows = _requests(ctx, cid)
    assert {(r.status, r.attempts) for r in rows} == {("failed", 2)}
    assert all(r.next_attempt_at is None for r in rows)
    assert len(_audit(ctx, "access.provision_failed")) == n
    with ctx.db() as db:
        events = list(
            db.execute(
                select(NtfOutboxEvent).where(NtfOutboxEvent.event_type == "lifecycle.access_failed")
            ).scalars()
        )
    assert len(events) == n and all(e.payload["recipients"] for e in events)
    ctx.clock.advance(timedelta(days=1))
    assert _worker_run(ctx, webhook, max_attempts=2) == 0  # no automatic attempt after the last


def test_redirect_is_not_followed(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int, webhook: FakeAccessSystem
) -> None:
    other = FakeAccessSystem()
    server, thread = _serve(other)
    try:
        webhook.codes = [302]
        webhook.location = other.url
        view = _onboarding(ctx, hr, hr_admin, ayla)
        assert {r.last_error for r in _requests(ctx, _cid(view))} == {"http_302"}
        assert other.hits == []
    finally:
        server.shutdown()
        thread.join(timeout=5)


def test_unreachable_receiver_is_a_failed_request_not_an_error(
    ctx: Ctx,
    hr: TestClient,
    hr_admin: TestClient,
    ayla: int,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    # Nothing listens on port 9 of 127.0.0.1 (discard).
    monkeypatch.setattr(
        lifecycle_api,
        "build_access_provisioner",
        lambda _s, clock: WebhookProvisioner("http://127.0.0.1:9/x", SECRET, clock, timeout=2),
    )
    caplog.set_level(logging.DEBUG)
    view = _onboarding(ctx, hr, hr_admin, ayla)
    rows = _requests(ctx, _cid(view))
    assert rows and {r.status for r in rows} == {"failed"}
    assert {r.last_error for r in rows} <= {"connection_error", "timeout"}
    # The secret, the signature and the body never reach the log.
    assert caplog.records
    assert SECRET not in caplog.text and "sha256=" not in caplog.text
    assert "idempotency_key" not in caplog.text


def test_secret_and_signature_are_not_logged_on_http_failure(
    ctx: Ctx,
    hr: TestClient,
    hr_admin: TestClient,
    ayla: int,
    webhook: FakeAccessSystem,
    caplog: pytest.LogCaptureFixture,
) -> None:
    webhook.codes = [500]
    caplog.set_level(logging.DEBUG)
    _onboarding(ctx, hr, hr_admin, ayla)
    failures = [r for r in caplog.records if r.getMessage() == "access_webhook_failed"]
    assert failures and all(getattr(r, "error", None) == "http_500" for r in failures)
    assert SECRET not in caplog.text
    assert not any(h.headers["x-peopleos-signature"] in caplog.text for h in webhook.hits)


def test_leaver_revoke_waits_for_the_last_working_day(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, webhook: FakeAccessSystem
) -> None:
    from tests.talent.test_lifecycle_api import _free_employee

    person = _free_employee(ctx)
    with ctx.db() as db, db.begin():
        db.add(TaAccessGrant(employee_id=person, system_key="vpn", status="active"))
    view = _active_case(ctx, hr, hr_admin, person, kind="offboarding", when=_in_days(ctx, 3))
    cid = _cid(view)
    revokes = _access_tasks(view, "access_revoke")
    assert revokes and webhook.hits == []
    assert {t["access_request"]["status"] for t in revokes} == {"requested"}
    rid = revokes[0]["access_request"]["id"]
    early = ctx.post(hr, f"{API}/access-requests/{rid}/retry")
    assert early.status_code == 409 and early.json()["error"]["code"] == "not_due"
    ctx.clock.advance(timedelta(days=3))
    assert _worker_run(ctx, webhook) == len(revokes)
    assert {json.loads(h.body)["event"] for h in webhook.hits} == {"access.revoke"}
    hr = ctx.as_role("hr_specialist")  # the earlier session expired over three days
    after = _get(ctx, hr, cid)
    assert {t["access_request"]["status"] for t in _access_tasks(after, "access_revoke")} == {
        "revoked"
    }
    assert {t["status"] for t in _access_tasks(after, "access_revoke")} == {"done"}
    access = hr.get(f"{API}/access", params={"employee_id": person}).json()
    assert {a["status"] for a in access} == {"revoked"}


def test_cancelling_a_case_stops_its_pending_requests(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int, webhook: FakeAccessSystem
) -> None:
    webhook.codes = [500]
    view = _active_case(ctx, hr, hr_admin, ayla, kind="onboarding", when=_in_days(ctx, 10))
    cid = _cid(view)
    assert ctx.post(hr, f"{API}/cases/{cid}/cancel").status_code == 200
    rows = _requests(ctx, cid)
    assert {(r.status, r.last_error, r.next_attempt_at) for r in rows} == {
        ("failed", "case_cancelled", None)
    }
    ctx.clock.advance(timedelta(days=1))
    sent = len(webhook.hits)
    assert _worker_run(ctx, webhook) == 0 and len(webhook.hits) == sent
