"""Pure HRIS rules: validation, file checks, cycle detection and the access policy."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from app.modules.core_hr.hris import domain as d
from app.modules.core_hr.hris.models import HrContract, HrDocument, HrJobHistory, HrQualification
from app.modules.core_hr.hris.upload import parse_multipart
from app.platform.identity.permissions import Principal, Role

D = date


def principal(role: Role, employee_id: int | None = 1) -> Principal:
    return Principal(
        user_id=1,
        email="x@corvane.example",
        display_name="X",
        role=role,
        employee_id=employee_id,
        session_id=0,
    )


# --- Contract rules ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("contract_type", "start", "end", "hours", "probation", "field"),
    [
        ("fixed_term", D(2026, 1, 1), None, "40", None, "end_date"),
        ("permanent", D(2026, 1, 1), D(2027, 1, 1), "40", None, "end_date"),
        ("internship", D(2026, 1, 1), D(2025, 12, 31), "40", None, "end_date"),
        ("permanent", D(2026, 1, 1), None, "0", None, "weekly_hours"),
        ("permanent", D(2026, 1, 1), None, "60.1", None, "weekly_hours"),
        ("permanent", D(2026, 1, 1), None, "40", D(2025, 12, 1), "probation_end"),
        ("fixed_term", D(2026, 1, 1), D(2026, 6, 30), "40", D(2026, 7, 1), "probation_end"),
        ("freelance", D(2026, 1, 1), None, "40", None, "contract_type"),
    ],
)
def test_contract_rules_reject_bad_input(
    contract_type, start, end, hours, probation, field
) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises(d.InvalidInput) as err:
        d.validate_contract(contract_type, start, end, Decimal(hours), probation)
    assert err.value.field == field
    assert err.value.status_code == 422


@pytest.mark.parametrize(
    ("contract_type", "end", "hours"),
    [
        ("permanent", None, "40"),
        ("permanent", None, "60"),
        ("fixed_term", D(2026, 12, 31), "37.5"),
        ("internship", D(2026, 6, 30), "20"),
        ("internship", None, "20"),
    ],
)
def test_contract_rules_accept_valid_input(contract_type, end, hours) -> None:  # type: ignore[no-untyped-def]
    d.validate_contract(contract_type, D(2026, 1, 1), end, Decimal(hours), D(2026, 3, 1))


def test_qualification_rules() -> None:
    today = D(2026, 11, 24)
    d.validate_qualification("degree", D(2020, 1, 1), None, today)
    d.validate_qualification("licence", D(2020, 1, 1), D(2020, 1, 1), today)
    with pytest.raises(d.InvalidInput):
        d.validate_qualification("degree", D(2026, 11, 25), None, today)
    with pytest.raises(d.InvalidInput):
        d.validate_qualification("degree", D(2020, 1, 1), D(2019, 12, 31), today)
    with pytest.raises(d.InvalidInput):
        d.validate_qualification("medal", D(2020, 1, 1), None, today)


def test_termination_and_effective_date_rules() -> None:
    d.validate_termination(D(2020, 1, 1), D(2020, 1, 1))
    with pytest.raises(d.InvalidInput):
        d.validate_termination(D(2020, 1, 1), D(2019, 12, 31))
    d.validate_effective_date(D(2026, 1, 1), D(2020, 1, 1), D(2026, 11, 24))
    with pytest.raises(d.InvalidInput):
        d.validate_effective_date(D(2019, 1, 1), D(2020, 1, 1), D(2026, 11, 24))
    with pytest.raises(d.InvalidInput):
        d.validate_effective_date(D(2026, 11, 25), D(2020, 1, 1), D(2026, 11, 24))
    assert d.termination_type("resignation") == "voluntary"
    assert d.termination_type("redundancy") == "involuntary"
    with pytest.raises(d.InvalidInput):
        d.termination_type("sabbatical")


def test_terminated_employee_is_read_only() -> None:
    d.ensure_active("active")
    with pytest.raises(d.Terminated) as err:
        d.ensure_active("terminated")
    assert (err.value.status_code, err.value.code) == (409, "terminated")


# --- Reporting line ---------------------------------------------------------------------


def test_manager_cycle_detection() -> None:
    chain = {1: None, 2: 1, 3: 2, 4: 3}  # 4 reports to 3, 3 to 2, 2 to 1
    manager_of = chain.get
    assert d.creates_manager_cycle(2, 4, manager_of)  # a descendant becomes the manager
    assert d.creates_manager_cycle(2, 2, manager_of)  # your own manager
    assert not d.creates_manager_cycle(4, 1, manager_of)  # moving up is fine
    assert not d.creates_manager_cycle(3, 1, manager_of)
    assert not d.creates_manager_cycle(1, 99, manager_of)  # unknown manager chain ends


def test_manager_cycle_check_survives_a_loop_already_in_the_data() -> None:
    broken = {1: 2, 2: 1, 3: None}
    assert d.creates_manager_cycle(3, 1, broken.get)  # must return, not hang


# --- Field changes ----------------------------------------------------------------------


def test_changed_fields_lists_only_differences_sorted() -> None:
    before = {"job_title": "A", "location": "X", "manager_id": 1}
    after = {"job_title": "B", "location": "X", "manager_id": 2}
    assert d.changed_fields(before, after) == ["job_title", "manager_id"]
    assert d.changed_fields(before, {"location": "X"}) == []


def test_job_change_types_follow_job_fields() -> None:
    assert d.job_change_types(["location"], promotion=False) == []
    assert d.job_change_types(["job_title"], promotion=False) == ["title_change"]
    assert d.job_change_types(["job_title"], promotion=True) == ["promotion"]
    assert d.job_change_types(["manager_id", "department_id", "job_title"], promotion=False) == [
        "title_change",
        "transfer",
        "manager_change",
    ]
    assert d.job_change_types(["department_id"], promotion=True) == ["transfer"]


# --- Files ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("data", "expected"),
    [
        (b"%PDF-1.7\n...", "application/pdf"),
        (b"\x89PNG\r\n\x1a\nrest", "image/png"),
        (b"\xff\xd8\xff\xe0JFIF", "image/jpeg"),
        (b"GIF89a....", None),
        (b"<html><script>", None),
        (b"MZ\x90\x00", None),
        (b"%PDF", None),  # too short to be a header
        (b"", None),
    ],
)
def test_file_type_comes_from_magic_bytes(data: bytes, expected: str | None) -> None:
    assert d.sniff_file_type(data) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("offer.pdf", "offer.pdf"),
        ("../../etc/passwd", "passwd"),
        ("C:\\Users\\me\\scan.png", "scan.png"),
        ("..\\..\\evil.pdf", "evil.pdf"),
        ("a/b\\c/my file<1>.pdf", "my file_1_.pdf"),
        ("name\x00.pdf", "name.pdf"),
        ("  ..  ", "document.pdf"),
        ("", "document.pdf"),
        (None, "document.pdf"),
        ("x" * 300 + ".pdf", "x" * 120),
        ("Üçgen.pdf", "__gen.pdf"),
    ],
)
def test_safe_filename(raw: str | None, expected: str) -> None:
    got = d.safe_filename(raw, "application/pdf")
    assert got == expected
    assert "/" not in got and "\\" not in got and ".." not in got


def test_safe_filename_falls_back_to_the_detected_extension() -> None:
    assert d.safe_filename("", "image/png") == "document.png"
    assert d.safe_filename(None, "image/jpeg") == "document.jpg"


# --- Multipart --------------------------------------------------------------------------


def _multipart(parts: list[tuple[str, str | None, bytes]]) -> tuple[str, bytes]:
    boundary = "----probe123"
    body = b""
    for name, filename, payload in parts:
        disposition = f'form-data; name="{name}"' + (f'; filename="{filename}"' if filename else "")
        body += f"--{boundary}\r\nContent-Disposition: {disposition}\r\n".encode()
        if filename:
            body += b"Content-Type: application/octet-stream\r\n"
        body += b"\r\n" + payload + b"\r\n"
    body += f"--{boundary}--\r\n".encode()
    return f"multipart/form-data; boundary={boundary}", body


def test_multipart_keeps_binary_bytes_exactly() -> None:
    nasty = b"%PDF-1.4\r\n\x00\x01\xff\xfe\n\n\r\r--not-a-boundary\r\n\x00" * 50
    content_type, body = _multipart(
        [
            ("category", None, b"contract"),
            ("title", None, "Çalışma sözleşmesi".encode()),
            ("file", "a.pdf", nasty),
        ]
    )
    parsed = parse_multipart(content_type, body)
    assert parsed.data == nasty
    assert parsed.filename == "a.pdf"
    assert parsed.fields == {"category": "contract", "title": "Çalışma sözleşmesi"}


def test_multipart_without_a_file_has_empty_data() -> None:
    content_type, body = _multipart([("category", None, b"other")])
    parsed = parse_multipart(content_type, body)
    assert parsed.data == b"" and parsed.filename is None


def test_multipart_rejects_non_multipart_bodies() -> None:
    with pytest.raises(d.InvalidInput):
        parse_multipart("multipart/form-data; boundary=x", b"just text")


# --- Access policy ----------------------------------------------------------------------


def test_read_policy_by_relationship() -> None:
    team = frozenset({7})
    hr = principal(Role.HR_SPECIALIST, 2)
    mgr = principal(Role.MANAGER, 3)
    emp = principal(Role.EMPLOYEE, 4)
    # HR reads everything.
    assert d.read_denial(hr, 99, frozenset(), team_may_read=False) is None
    # Self reads everything.
    assert d.read_denial(emp, 4, frozenset(), team_may_read=False) is None
    # A manager reads job history of a report, never contracts.
    assert d.read_denial(mgr, 7, team, team_may_read=True) is None
    assert d.read_denial(mgr, 7, team, team_may_read=False) == "not_self_or_hr"
    # Everyone else is denied with a reason.
    assert d.read_denial(emp, 7, frozenset(), team_may_read=True) == "not_self_team_or_hr"
    assert d.read_denial(mgr, 99, team, team_may_read=True) == "not_self_team_or_hr"
    # An employee-role principal never gets team access even if a team set were passed.
    assert d.read_denial(emp, 7, team, team_may_read=True) == "not_self_team_or_hr"
    # Roles without directory data stay out.
    assert d.read_denial(principal(Role.AUDITOR, None), 4, frozenset(), team_may_read=True)


def test_write_policy_blocks_self_change() -> None:
    assert d.write_denial(principal(Role.HR_SPECIALIST, 2), 2) == "self_change"
    assert d.write_denial(principal(Role.HR_SPECIALIST, 2), 3) is None
    assert d.write_denial(principal(Role.SYSTEM_ADMIN, None), 3) is None


def test_document_visibility_policy() -> None:
    assert d.visible_visibilities(principal(Role.HR_ADMIN, 2), 9) == {"employee", "hr_only"}
    assert d.visible_visibilities(principal(Role.EMPLOYEE, 9), 9) == {"employee"}
    assert d.visible_visibilities(principal(Role.MANAGER, 3), 9) == frozenset()
    assert d.visible_visibilities(principal(Role.EMPLOYEE, 4), 9) == frozenset()
    assert d.visible_visibilities(principal(Role.AUDITOR, None), 9) == frozenset()


# --- Vocabulary and database agree ------------------------------------------------------


def _check_sql(model: type, name: str) -> str:
    for constraint in model.__table__.constraints:  # type: ignore[attr-defined]
        if constraint.name == f"ck_{model.__tablename__}_{name}":  # type: ignore[attr-defined]
            return str(constraint.sqltext)
    raise AssertionError(f"no check constraint {name}")


@pytest.mark.parametrize(
    ("model", "name", "values"),
    [
        (HrContract, "type_valid", d.CONTRACT_TYPES),
        (HrJobHistory, "change_type_valid", d.CHANGE_TYPES),
        (HrQualification, "kind_valid", d.QUALIFICATION_KINDS),
        (HrDocument, "category_valid", d.DOCUMENT_CATEGORIES),
        (HrDocument, "visibility_valid", d.DOCUMENT_VISIBILITY),
    ],
)
def test_domain_vocabulary_matches_the_database_checks(model, name, values) -> None:  # type: ignore[no-untyped-def]
    sql = _check_sql(model, name)
    assert all(f"'{v}'" in sql for v in values)
    assert sql.count("'") == 2 * len(values)  # the database allows no extra value


def test_every_employment_type_has_default_hours_and_fte() -> None:
    assert set(d.DEFAULT_WEEKLY_HOURS) == set(d.EMPLOYMENT_TYPES) == set(d.FTE)
    assert d.FTE["part_time"] == Decimal("0.5")
