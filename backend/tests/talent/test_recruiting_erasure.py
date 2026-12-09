"""Candidate data erasure and the retention list (FR-ATS-009, parent FR-TALENT-201).

HR erases a candidate who was rejected, withdrew or never applied. Personal fields become
placeholders or empty, the statistics Module 3 reads stay the same, a hired candidate is
refused with 409 and a role without ``recruit:manage`` gets 403 with ``access.denied``.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from app.modules.talent.recruiting.adapters import SqlRecruitingFacts
from app.modules.talent.recruiting.models import (
    TaApplication,
    TaApplicationEvent,
    TaCandidate,
    TaHireDecision,
    TaInterviewFeedback,
    TaScreeningResult,
)
from app.platform.audit.models import AuditEventRow
from tests.conftest import Ctx
from tests.talent.test_recruiting_api import (
    API,
    RATINGS,
    _advance,
    _apply,
    _audit,
    _candidate,
    _decide,
    _denials,
    _move,
    _open_requisition,
    _schedule,
)

SECRET_CV = "Quillon-unique-cv Python and Postgres services."
SECRET_NOTE = "Quillon-feedback-note"
SECRET_REASON = "Quillon-reject-reason"


@pytest.fixture
def req_id(ctx: Ctx, hiring_manager: TestClient, hr_admin: TestClient) -> int:
    """An open requisition with two openings, so one hire leaves it open."""
    return _open_requisition(ctx, hiring_manager, hr_admin, headcount=2)


def _stats(ctx: Ctx) -> tuple[list[object], list[object]]:
    today = ctx.clock.now().date()
    with ctx.db() as db:
        facts = SqlRecruitingFacts(db)
        return (
            facts.pipeline(as_of=today),
            facts.hires(since=today - timedelta(days=365), until=today),
        )


def _rejected_candidate(
    ctx: Ctx, hr: TestClient, employee: TestClient, req_id: int
) -> tuple[int, int, float]:
    """A candidate screened, interviewed with feedback notes, then rejected with a reason."""
    cand = _candidate(ctx, hr, "Quillon Vasquez", "quillon.vasquez@mail.example")
    app_id = _apply(ctx, hr, req_id, cand, SECRET_CV)
    score = ctx.post(hr, f"{API}/applications/{app_id}/screen").json()["score"]
    _advance(ctx, hr, app_id, "interview")
    iid = _schedule(ctx, hr, app_id, [ctx.employee_id("employee")]).json()["id"]
    fb = ctx.post(
        employee,
        f"{API}/interviews/{iid}/feedback",
        {"ratings": RATINGS, "recommendation": "no", "notes": SECRET_NOTE},
    )
    assert fb.status_code == 201, fb.text
    assert _move(ctx, hr, app_id, "rejected", SECRET_REASON).status_code == 200
    return cand, app_id, score


def test_erasure_empties_personal_fields_and_keeps_statistics(
    ctx: Ctx,
    hr: TestClient,
    hiring_manager: TestClient,
    employee: TestClient,
    req_id: int,
) -> None:
    # Another candidate is hired, so the hire statistics have a row to keep.
    other = _apply(ctx, hr, req_id, _candidate(ctx, hr, "Ines Haldor", "ines.h@mail.example"))
    _advance(ctx, hr, other, "offer")
    assert _decide(ctx, hiring_manager, other).status_code == 200
    cand, app_id, score = _rejected_candidate(ctx, hr, employee, req_id)
    with ctx.db() as db:
        db.execute(
            update(TaCandidate).where(TaCandidate.id == cand).values(retain_until=date(2026, 1, 1))
        )
        db.commit()
    before = _stats(ctx)

    r = ctx.post(hr, f"{API}/candidates/{cand}/erase")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["candidate"]["display_name"] == "Erased candidate"
    assert body["candidate"]["email"] is None and body["candidate"]["erased"] is True
    assert body["can_erase"] is False and body["erase_blocked_reason"] == "already_erased"
    assert [a["stage"] for a in body["applications"]] == ["rejected"]

    with ctx.db() as db:
        c = db.get(TaCandidate, cand)
        assert c is not None
        assert c.display_name == "Erased candidate"
        assert c.email == f"erased-{cand}@erased.invalid"
        assert c.retain_until is None and c.erased_at is not None
        assert c.source == "referral"  # not personal: hire statistics group by it
        app = db.get(TaApplication, app_id)
        assert app is not None and app.cv_text == "" and app.stage == "rejected"
        reasons = db.execute(
            select(TaApplicationEvent.reason).where(TaApplicationEvent.application_id == app_id)
        ).scalars()
        assert all(x is None for x in reasons)
        notes = db.execute(select(TaInterviewFeedback.notes)).scalars().all()
        assert SECRET_NOTE not in notes
        shot = db.execute(
            select(TaScreeningResult).where(TaScreeningResult.application_id == app_id)
        ).scalar_one()
        assert shot.score == score  # the score stays, the CV snippets go
        assert all(t["snippets"] == [] for t in shot.explanation["terms"])
        assert "Quillon" not in str(shot.explanation)
        # The hired candidate's data is untouched.
        assert (
            db.execute(
                select(TaHireDecision.reason).where(TaHireDecision.application_id == other)
            ).scalar_one()
            == "Strong fit."
        )

    assert _stats(ctx) == before
    erased = _audit(ctx, "candidate.erased")
    assert len(erased) == 1 and erased[0].target == f"candidate:{cand}"
    assert erased[0].details == {"applications": 1}
    with ctx.db() as db:
        dump = " ".join(
            f"{e.target} {e.details} {e.actor_label}"
            for e in db.execute(select(AuditEventRow)).scalars()
        )
    for needle in ("Quillon", "quillon", "Vasquez", SECRET_NOTE, SECRET_REASON):
        assert needle not in dump, needle
    # The pipeline view still counts the application, under the placeholder name.
    board = hr.get(f"{API}/requisitions/{req_id}/pipeline").json()
    rejected = next(c for c in board["columns"] if c["stage"] == "rejected")
    assert rejected["count"] == 1
    assert rejected["applications"][0]["applicant_name"] == "Erased candidate"
    detail = hr.get(f"{API}/applications/{app_id}").json()
    assert detail["cv_text"] == "" and all(h["reason"] is None for h in detail["history"])


def test_hired_candidate_cannot_be_erased(
    ctx: Ctx, hr: TestClient, hiring_manager: TestClient, req_id: int
) -> None:
    cand = _candidate(ctx, hr)
    app_id = _apply(ctx, hr, req_id, cand)
    _advance(ctx, hr, app_id, "offer")
    assert _decide(ctx, hiring_manager, app_id).status_code == 200
    assert hr.get(f"{API}/candidates/{cand}").json()["erase_blocked_reason"] == "candidate_hired"
    r = ctx.post(hr, f"{API}/candidates/{cand}/erase")
    assert r.status_code == 409 and r.json()["error"]["code"] == "candidate_hired"
    with ctx.db() as db:
        c = db.get(TaCandidate, cand)
        assert c is not None and c.erased_at is None and c.display_name == "Nora Brandt"
    assert not _audit(ctx, "candidate.erased")


def test_candidate_in_progress_cannot_be_erased(ctx: Ctx, hr: TestClient, req_id: int) -> None:
    cand = _candidate(ctx, hr)
    _apply(ctx, hr, req_id, cand)
    r = ctx.post(hr, f"{API}/candidates/{cand}/erase")
    assert r.status_code == 409 and r.json()["error"]["code"] == "candidate_in_progress"


@pytest.mark.parametrize("role", ["manager", "employee", "auditor"])
def test_erasure_needs_recruit_manage(ctx: Ctx, hr: TestClient, role: str) -> None:
    cand = _candidate(ctx, hr)
    before = len(_denials(ctx, "missing_permission"))
    r = ctx.post(ctx.as_role(role), f"{API}/candidates/{cand}/erase")
    assert r.status_code == 403
    denials = _denials(ctx, "missing_permission")
    assert len(denials) == before + 1
    assert denials[-1].target == "permission:recruit:manage"
    with ctx.db() as db:
        c = db.get(TaCandidate, cand)
        assert c is not None and c.erased_at is None


def test_second_erasure_is_409_and_an_erased_candidate_cannot_apply(
    ctx: Ctx, hr: TestClient, req_id: int
) -> None:
    cand = _candidate(ctx, hr)
    assert ctx.post(hr, f"{API}/candidates/{cand}/erase").status_code == 200
    again = ctx.post(hr, f"{API}/candidates/{cand}/erase")
    assert again.status_code == 409 and again.json()["error"]["code"] == "already_erased"
    app = ctx.post(
        hr, f"{API}/applications", {"candidate_id": cand, "requisition_id": req_id, "cv_text": ""}
    )
    assert app.status_code == 409 and app.json()["error"]["code"] == "candidate_erased"
    # The e-mail address is free again for a new profile.
    assert _candidate(ctx, hr) != cand
    assert len(_audit(ctx, "candidate.erased")) == 1


def test_retention_list_shows_only_candidates_past_their_date(ctx: Ctx, hr: TestClient) -> None:
    today = ctx.clock.now().date()
    old = _candidate(ctx, hr, "Old Applicant", "old.applicant@mail.example")
    fresh = _candidate(ctx, hr, "Fresh Applicant", "fresh.applicant@mail.example")
    gone = _candidate(ctx, hr, "Gone Applicant", "gone.applicant@mail.example")
    with ctx.db() as db:
        for cid, when in ((old, today - timedelta(days=1)), (fresh, today + timedelta(days=30))):
            db.execute(update(TaCandidate).where(TaCandidate.id == cid).values(retain_until=when))
        db.execute(
            update(TaCandidate)
            .where(TaCandidate.id == gone)
            .values(retain_until=today - timedelta(days=5))
        )
        db.commit()
    assert ctx.post(hr, f"{API}/candidates/{gone}/erase").status_code == 200
    page = hr.get(f"{API}/candidates", params={"retention": "ended", "limit": 100}).json()
    ids = [row["id"] for row in page["items"]]
    assert old in ids and fresh not in ids and gone not in ids
    row = next(x for x in page["items"] if x["id"] == old)
    assert row["retain_until"] == (today - timedelta(days=1)).isoformat()
    assert row["erased"] is False
    # Without the filter the erased profile is listed with its placeholder and no e-mail.
    every = hr.get(f"{API}/candidates", params={"q": "erased", "limit": 100}).json()["items"]
    assert any(x["id"] == gone and x["erased"] and x["email"] == "" for x in every)
