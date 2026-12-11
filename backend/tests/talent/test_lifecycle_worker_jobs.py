"""Worker jobs of joiner/leaver cases: sending due access requests and file retention."""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.core.config import Settings
from app.modules.talent.lifecycle import adapters
from app.modules.talent.lifecycle import api as lifecycle_api
from app.modules.talent.lifecycle.adapters import WebhookProvisioner
from app.modules.talent.lifecycle.models import TaAccessGrant, TaLifecycleFile
from app.worker import JobRunner, build_jobs
from tests.conftest import Ctx
from tests.talent.test_lifecycle_access_webhook import (  # noqa: F401 - fixture
    SECRET,
    FakeAccessSystem,
    _requests,
    access_system,
)
from tests.talent.test_lifecycle_api import (
    API,
    _active_case,
    _audit,
    _cid,
    _finish_all,
    _free_employee,
    _in_days,
    _today,
)
from tests.talent.test_lifecycle_files import PDF, _hr_task, _upload


def _runner(ctx: Ctx, settings: Settings) -> JobRunner:
    c = ctx.client.app.state.container
    return JobRunner(
        c.session_factory, ctx.clock, build_jobs(c.ports, ctx.clock, settings=settings)
    )


def _files(ctx: Ctx) -> int:
    with ctx.db() as db:
        return int(db.execute(select(func.count()).select_from(TaLifecycleFile)).scalar_one())


def test_access_job_is_a_no_op_in_recorded_mode(ctx: Ctx) -> None:
    result = _runner(ctx, ctx.settings).run_due()
    assert result["lifecycle_access"] == {"sent": 0}


def test_access_job_sends_a_leaver_revoke_on_the_last_day(
    ctx: Ctx,
    hr: TestClient,
    hr_admin: TestClient,
    access_system: FakeAccessSystem,  # noqa: F811
    monkeypatch: Any,
) -> None:
    def webhook(_settings: Settings, clock: Any) -> WebhookProvisioner:
        return WebhookProvisioner(access_system.url, SECRET, clock, timeout=3)

    monkeypatch.setattr(lifecycle_api, "build_access_provisioner", webhook)
    monkeypatch.setattr("app.worker.build_access_provisioner", webhook)
    person = _free_employee(ctx)
    with ctx.db() as db, db.begin():
        db.add(TaAccessGrant(employee_id=person, system_key="vpn", status="active"))
    view = _active_case(ctx, hr, hr_admin, person, kind="offboarding", when=_in_days(ctx, 2))
    assert access_system.hits == []
    runner = _runner(ctx, ctx.settings)
    assert runner.run_due()["lifecycle_access"] == {"sent": 0}  # not the last day yet
    ctx.clock.advance(timedelta(days=2))
    sent = runner.run_due()["lifecycle_access"]
    assert sent is not None and sent["sent"] == len(access_system.hits) > 0
    assert {json.loads(h.body)["event"] for h in access_system.hits} == {"access.revoke"}
    assert {r.status for r in _requests(ctx, _cid(view))} == {"revoked"}
    ctx.clock.advance(timedelta(minutes=5))
    assert runner.run_due()["lifecycle_access"] == {"sent": 0}  # nothing is sent twice


def test_retention_job_deletes_files_of_old_completed_cases_only(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient
) -> None:
    done = _active_case(ctx, hr, hr_admin, _free_employee(ctx), "onboarding", _today(ctx))
    _upload(ctx, hr, f"{API}/tasks/{_hr_task(done)['id']}/files", "kept.pdf", PDF)
    _finish_all(ctx, hr, _cid(done))
    assert ctx.post(hr, f"{API}/cases/{_cid(done)}/complete").status_code == 200
    open_case = _active_case(ctx, hr, hr_admin, _free_employee(ctx), "onboarding", _today(ctx))
    _upload(ctx, hr, f"{API}/tasks/{_hr_task(open_case)['id']}/files", "open.pdf", PDF)
    assert _files(ctx) == 2
    settings = ctx.settings.model_copy(update={"lifecycle_file_retention_days": 30})
    runner = _runner(ctx, settings)
    assert runner.run_due()["lifecycle_file_retention"] == {"expired": 0}  # too recent
    ctx.clock.advance(timedelta(days=31))
    assert runner.run_due()["lifecycle_file_retention"] == {"expired": 1}
    assert _files(ctx) == 1  # the active case keeps its file
    rows = _audit(ctx, "lifecycle.file_expired")
    assert len(rows) == 1 and rows[0].actor_label == "system@worker"
    details = rows[0].details or {}
    assert details["case_id"] == _cid(done) and details["retention_days"] == 30
    assert "filename" not in details and "content" not in details
    ctx.clock.advance(timedelta(days=1))
    assert runner.run_due()["lifecycle_file_retention"] == {"expired": 0}


def test_retention_days_has_a_default_of_365() -> None:
    settings = Settings(environment="test", database_url="sqlite+pysqlite:///:memory:")
    assert settings.lifecycle_file_retention_days == 365
    assert adapters.RecordedProvisioner().mode == "recorded"
