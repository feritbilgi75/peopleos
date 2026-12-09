"""Pure self-service rules (MODULE1_PLAN.md section 3.5): alerts, uploads, team calendar."""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.modules.core_hr.ess import domain as d

TODAY = date(2026, 11, 24)


def alerts(**over):  # type: ignore[no-untyped-def]
    args = {
        "today": TODAY,
        "qualifications": [],
        "contract": None,
        "rejected_week": None,
        "bank_change_status": None,
    }
    args.update(over)
    return d.build_alerts(**args)


def test_no_alert_when_nothing_is_due() -> None:
    far = d.QualificationFact("Far", TODAY + timedelta(days=d.ALERT_WINDOW_DAYS + 1))
    never = d.QualificationFact("Degree", None)
    assert alerts(qualifications=[far, never]) == []


def test_certificate_window_edges() -> None:
    inside = d.QualificationFact("Edge", TODAY + timedelta(days=d.ALERT_WINDOW_DAYS))
    today = d.QualificationFact("Today", TODAY)
    yesterday = d.QualificationFact("Yesterday", TODAY - timedelta(days=1))
    got = {
        a.subject: (a.kind, a.days_left) for a in alerts(qualifications=[inside, today, yesterday])
    }
    assert got == {
        "Edge": ("qualification_expiring", d.ALERT_WINDOW_DAYS),
        "Today": ("qualification_expiring", 0),
        "Yesterday": ("qualification_expired", -1),
    }


def test_contract_and_probation_windows() -> None:
    soon = d.ContractFact("fixed_term", TODAY + timedelta(days=10), TODAY + timedelta(days=5))
    kinds = [a.kind for a in alerts(contract=soon)]
    assert kinds == ["contract_ending", "probation_ending"]  # warning before info
    past = d.ContractFact("fixed_term", TODAY - timedelta(days=1), TODAY - timedelta(days=30))
    assert alerts(contract=past) == []  # a date in the past is not an upcoming alert
    permanent = d.ContractFact(
        "permanent", None, TODAY + timedelta(days=d.PROBATION_WINDOW_DAYS + 1)
    )
    assert alerts(contract=permanent) == []


def test_alerts_sorted_by_severity_then_date() -> None:
    quals = [
        d.QualificationFact("B soon", TODAY + timedelta(days=30)),
        d.QualificationFact("A soon", TODAY + timedelta(days=10)),
        d.QualificationFact("Gone", TODAY - timedelta(days=3)),
    ]
    got = alerts(qualifications=quals, rejected_week="2026-W46", bank_change_status="pending")
    assert [a.subject for a in got] == [
        "Gone",
        "A soon",
        "B soon",
        "2026-W46",
        "Bank account change",
    ]
    assert [a.severity for a in got] == ["critical", "warning", "warning", "warning", "info"]


@pytest.mark.parametrize(
    ("status", "kinds"),
    [
        ("pending", ["bank_change_pending"]),
        ("rejected", ["bank_change_rejected"]),
        ("approved", []),
        (None, []),
    ],
)
def test_bank_change_alert_by_latest_status(status: str | None, kinds: list[str]) -> None:
    assert [a.kind for a in alerts(bank_change_status=status)] == kinds


def test_every_alert_kind_is_declared() -> None:
    quals = [d.QualificationFact("x", TODAY - timedelta(days=1))]
    contract = d.ContractFact("fixed_term", TODAY + timedelta(days=1), TODAY + timedelta(days=1))
    seen = {
        a.kind
        for a in alerts(
            qualifications=[*quals, d.QualificationFact("y", TODAY)],
            contract=contract,
            rejected_week="2026-W1",
            bank_change_status="pending",
        )
    }
    seen |= {a.kind for a in alerts(bank_change_status="rejected")}
    assert seen == set(d.ALERT_KINDS)


@pytest.mark.parametrize(
    ("uploader", "user", "category", "visibility", "allowed"),
    [
        (7, 7, "certificate", "employee", True),
        (7, 7, "other", "employee", True),
        (7, 8, "certificate", "employee", False),  # someone else uploaded it
        (None, 7, "certificate", "employee", False),  # seed or system file
        (7, 7, "contract", "employee", False),  # HR's category
        (7, 7, "payslip", "employee", False),
        (7, 7, "other", "hr_only", False),
    ],
)
def test_delete_own_document_rule(
    uploader: int | None, user: int, category: str, visibility: str, allowed: bool
) -> None:
    assert (
        d.can_delete_own_document(
            uploaded_by_user_id=uploader, user_id=user, category=category, visibility=visibility
        )
        is allowed
    )


def test_personal_and_upload_vocabularies() -> None:
    assert set(d.PERSONAL_FIELDS) == {
        "phone",
        "home_city",
        "emergency_contact_name",
        "emergency_contact_phone",
    }
    # Name, job title, pay and bank can never be self-edited.
    for sensitive in ("first_name", "last_name", "job_title", "annual_base", "iban"):
        assert sensitive not in d.PERSONAL_FIELDS
    assert set(d.PERSONAL_FIELDS) >= d.CLEARABLE_FIELDS
    assert "phone" not in d.CLEARABLE_FIELDS and "home_city" not in d.CLEARABLE_FIELDS
    assert d.UPLOAD_CATEGORIES == ("certificate", "other")


def test_calendar_window_and_overlap() -> None:
    start, end = d.calendar_window(TODAY)
    assert start == TODAY - timedelta(days=d.CALENDAR_BACK_DAYS)
    assert end == TODAY + timedelta(days=d.CALENDAR_AHEAD_DAYS)
    assert d.overlaps(start - timedelta(days=3), start, start, end)  # touches the first day
    assert not d.overlaps(start - timedelta(days=3), start - timedelta(days=1), start, end)
    assert d.overlaps(end, None, start, end)  # an open end stays inside
    assert not d.overlaps(end + timedelta(days=1), None, start, end)
    assert d.overlaps(start - timedelta(days=100), None, start, end)


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("  Ayla  ", "Ayla"),
        ("Ayse   Nur", "Ayse Nur"),
        ("O'Neil-Sen", "O'Neil-Sen"),
        ("Çağla", "Çağla"),
        ("", None),
        ("   ", None),
        ("A1ice", None),
        ("<b>x</b>", None),
        ("x" * (d.NAME_MAX + 1), None),
    ],
)
def test_clean_name(raw: str, clean: str | None) -> None:
    assert d.clean_name(raw) == clean


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        (" Ayla.Yilmaz@PeopleOS.example ", "ayla.yilmaz@peopleos.example"),
        ("a@b.co", "a@b.co"),
        ("no-at-sign", None),
        ("a@b", None),
        ("a@@b.co", None),
        ("a b@c.co", None),
        ("@b.co", None),
        ("a@.co", None),
    ],
)
def test_clean_email(raw: str, clean: str | None) -> None:
    assert d.clean_email(raw) == clean


def test_profile_change_fields_stay_out_of_the_self_service_fields() -> None:
    assert set(d.PROFILE_CHANGE_FIELDS) == {"first_name", "last_name", "work_email"}
    assert not set(d.PROFILE_CHANGE_FIELDS) & set(d.PERSONAL_FIELDS)
