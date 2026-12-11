"""Files on joiner and leaver tasks and documents (PDF §2.2.2 documentation).

Who: the task's holder, HR and the person's manager; the person on their own document rows.
What: PDF, TXT, PNG or JPG, 2 MB at most, type checked from the first bytes. Every denial
writes an ``access.denied`` audit row. Cancelling a case deletes its files.
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.modules.talent.lifecycle.models import TaLifecycleFile
from tests.conftest import Ctx
from tests.talent.test_lifecycle_api import (
    API,
    _active_case,
    _audit,
    _cid,
    _denials,
    _get,
    _in_days,
    _today,
)

PDF = b"%PDF-1.4\n% fictional demo file\n1 0 obj << >> endobj\n%%EOF\n"
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
TXT = b"Laptop handed over. Serial number on the form.\n"


@pytest.fixture
def ayla(ctx: Ctx) -> int:
    return ctx.employee_id("employee")


def _upload(
    ctx: Ctx, c: TestClient, path: str, name: str, data: bytes, ctype: str = "application/pdf"
) -> Any:
    return c.post(path, files={"file": (name, data, ctype)}, headers=ctx.csrf(c))


def _delete(ctx: Ctx, c: TestClient, file_id: int) -> Any:
    return c.delete(f"{API}/files/{file_id}", headers=ctx.csrf(c))


def _case(ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int, **kw: Any) -> dict[str, Any]:
    return _active_case(
        ctx, hr, hr_admin, ayla, kind="onboarding", when=kw.get("when") or _today(ctx)
    )


def _hr_task(view: dict[str, Any]) -> dict[str, Any]:
    return next(t for t in view["tasks"] if t["assignee_employee_id"] is None)


def _file_rows(ctx: Ctx) -> int:
    with ctx.db() as db:
        return int(db.execute(select(func.count()).select_from(TaLifecycleFile)).scalar_one())


def test_hr_attaches_downloads_and_deletes_a_task_file(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    view = _case(ctx, hr, hr_admin, ayla)
    task = _hr_task(view)
    assert task["can_attach"] is True and task["files"] == []
    r = _upload(ctx, hr, f"{API}/tasks/{task['id']}/files", "../../contract scan.pdf", PDF)
    assert r.status_code == 201, r.text
    f = r.json()
    assert f["filename"] == "contract scan.pdf"  # path parts dropped
    assert f["content_type"] == "application/pdf" and f["size_bytes"] == len(PDF)
    shown = next(t for t in _get(ctx, hr, _cid(view))["tasks"] if t["id"] == task["id"])
    assert [x["id"] for x in shown["files"]] == [f["id"]]
    got = hr.get(f"{API}/files/{f['id']}")
    assert got.status_code == 200 and got.content == PDF
    assert got.headers["content-type"] == "application/pdf"
    assert got.headers["x-content-type-options"] == "nosniff"
    assert "attachment" in got.headers["content-disposition"]
    assert _delete(ctx, hr, f["id"]).status_code == 204
    assert hr.get(f"{API}/files/{f['id']}").status_code == 404
    added = _audit(ctx, "lifecycle.file_added")
    assert added and "filename" not in (added[0].details or {})
    assert len(_audit(ctx, "lifecycle.file_deleted")) == 1


@pytest.mark.parametrize(
    ("name", "data", "code"),
    [
        ("tool.exe", b"MZ\x90\x00binary", "file_type"),
        ("noextension", PDF, "file_type"),
        ("photo.pdf", PNG, "file_content"),  # extension and first bytes disagree
        ("notes.txt", b"\x00\x01\x02binary", "file_content"),
        ("image.png", TXT, "file_content"),
        ("empty.pdf", b"", "file_empty"),
    ],
)
def test_bad_files_are_refused(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int, name: str, data: bytes, code: str
) -> None:
    task = _hr_task(_case(ctx, hr, hr_admin, ayla))
    r = _upload(ctx, hr, f"{API}/tasks/{task['id']}/files", name, data)
    assert r.status_code == 422, r.text
    assert r.json()["error"]["code"] == code
    assert _file_rows(ctx) == 0


def test_good_types_are_accepted(ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int) -> None:
    task = _hr_task(_case(ctx, hr, hr_admin, ayla))
    for name, data, ctype in (
        ("a.png", PNG, "image/png"),
        ("b.jpg", b"\xff\xd8\xff\xe0" + b"\x00" * 16, "image/jpeg"),
        ("c.txt", TXT, "text/plain"),
    ):
        r = _upload(ctx, hr, f"{API}/tasks/{task['id']}/files", name, data, "application/x-lie")
        assert r.status_code == 201, r.text
        assert r.json()["content_type"] == ctype  # from the bytes, not the client's header


def test_a_file_over_2_mb_is_413(ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int) -> None:
    task = _hr_task(_case(ctx, hr, hr_admin, ayla))
    big = PDF + b"0" * (2 * 1024 * 1024)
    r = _upload(ctx, hr, f"{API}/tasks/{task['id']}/files", "big.pdf", big)
    assert r.status_code == 413 and r.json()["error"]["code"] == "file_too_large"
    exact = b"%PDF-" + b"0" * (2 * 1024 * 1024 - 5)
    assert _upload(ctx, hr, f"{API}/tasks/{task['id']}/files", "ok.pdf", exact).status_code == 201


def test_only_holder_hr_or_manager_touch_task_files(
    ctx: Ctx,
    hr: TestClient,
    hr_admin: TestClient,
    manager: TestClient,
    employee: TestClient,
    ayla: int,
) -> None:
    view = _case(ctx, hr, hr_admin, ayla)
    hr_task = _hr_task(view)
    path = f"{API}/tasks/{hr_task['id']}/files"
    # Ayla sees her own case but does not hold the HR task: 403 with an audit row.
    mine = next(t for t in _get(ctx, employee, _cid(view))["tasks"] if t["id"] == hr_task["id"])
    assert mine["can_attach"] is False
    r = _upload(ctx, employee, path, "x.pdf", PDF)
    assert r.status_code == 403
    assert _denials(ctx, "file_not_in_scope")
    # Her manager may attach.
    ok = _upload(ctx, manager, path, "from-manager.pdf", PDF)
    assert ok.status_code == 201, ok.text
    fid = ok.json()["id"]
    # Ayla cannot download or delete it either.
    assert employee.get(f"{API}/files/{fid}").status_code == 403
    assert _delete(ctx, employee, fid).status_code == 403
    assert len(_denials(ctx, "file_not_in_scope")) == 3
    # HR can.
    assert hr.get(f"{API}/files/{fid}").status_code == 200


def test_someone_outside_the_case_gets_404_and_an_audit_row(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, employee: TestClient
) -> None:
    from tests.talent.test_lifecycle_api import _free_employee

    other = _free_employee(ctx)
    view = _active_case(ctx, hr, hr_admin, other, kind="onboarding", when=_today(ctx))
    task = _hr_task(view)
    fid = _upload(ctx, hr, f"{API}/tasks/{task['id']}/files", "a.pdf", PDF).json()["id"]
    outsider = _upload(ctx, employee, f"{API}/tasks/{task['id']}/files", "b.pdf", PDF)
    assert outsider.status_code == 404
    assert employee.get(f"{API}/files/{fid}").status_code == 404
    assert len(_denials(ctx, "out_of_scope")) >= 2


def test_the_person_attaches_to_their_own_document_and_its_status_follows(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, employee: TestClient, ayla: int
) -> None:
    view = _case(ctx, hr, hr_admin, ayla)
    doc = view["documents"][0]
    assert doc["status"] == "missing"
    seen = _get(ctx, employee, _cid(view))["documents"][0]
    assert seen["can_attach"] is True and seen["can_update"] is False
    r = _upload(ctx, employee, f"{API}/documents/{doc['id']}/files", "id.png", PNG, "image/png")
    assert r.status_code == 201, r.text
    after = _get(ctx, hr, _cid(view))["documents"][0]
    assert after["status"] == "received" and len(after["files"]) == 1
    assert _delete(ctx, employee, r.json()["id"]).status_code == 204
    assert _get(ctx, hr, _cid(view))["documents"][0]["status"] == "missing"


def test_files_of_a_closed_case_are_read_only_and_cancel_deletes_them(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    view = _active_case(ctx, hr, hr_admin, ayla, kind="onboarding", when=_in_days(ctx, 10))
    cid = _cid(view)
    task = _hr_task(view)
    path = f"{API}/tasks/{task['id']}/files"
    fid = _upload(ctx, hr, path, "a.pdf", PDF).json()["id"]
    _upload(ctx, hr, f"{API}/documents/{view['documents'][0]['id']}/files", "b.txt", TXT)
    assert _file_rows(ctx) == 2
    assert ctx.post(hr, f"{API}/cases/{cid}/cancel").status_code == 200
    assert _file_rows(ctx) == 0  # bytes gone with the cancelled case
    cancelled = _audit(ctx, "lifecycle.case_cancelled")[-1]
    assert cancelled.details["files_deleted"] == 2
    assert hr.get(f"{API}/files/{fid}").status_code == 404
    late = _upload(ctx, hr, path, "c.pdf", PDF)
    assert late.status_code == 409 and late.json()["error"]["code"] == "case_not_active"


def test_upload_needs_multipart_and_csrf(
    ctx: Ctx, hr: TestClient, hr_admin: TestClient, ayla: int
) -> None:
    task = _hr_task(_case(ctx, hr, hr_admin, ayla))
    path = f"{API}/tasks/{task['id']}/files"
    no_csrf = hr.post(path, files={"file": ("a.pdf", PDF, "application/pdf")})
    assert no_csrf.status_code == 403
    as_json = ctx.post(hr, path, {"file": "a.pdf"})
    assert as_json.status_code == 422
    assert as_json.json()["error"]["code"] == "multipart_required"
