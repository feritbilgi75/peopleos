"""Module 2 recruitment and applicant tracking: repository (infrastructure).

All SQL for the slice lives here. Inserts that can race (candidate e-mail, application per
requisition, feedback per panelist, one decision per application) run in a savepoint and
return ``None`` when the database rejects a duplicate, so the service can answer 409.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from datetime import date, datetime
from typing import Any

from sqlalchemy import ColumnElement, and_, delete, func, or_, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.modules.talent.models import TaSkill
from app.modules.talent.recruiting.models import (
    TaApplication,
    TaApplicationCv,
    TaApplicationEvent,
    TaCandidate,
    TaHireDecision,
    TaInterview,
    TaInterviewFeedback,
    TaInterviewPanelist,
    TaRequisition,
    TaRequisitionKeyword,
    TaRequisitionSkill,
    TaScreeningResult,
)


def _escape_like(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


class RecruitingRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def _insert(self, row: Any) -> bool:
        try:
            with self.db.begin_nested():
                self.db.add(row)
                self.db.flush()
            return True
        except IntegrityError:
            return False

    # Skills ---------------------------------------------------------------------------
    def skills(self, keys: Collection[str] | None = None) -> list[TaSkill]:
        q = select(TaSkill).order_by(TaSkill.category, TaSkill.name)
        if keys is not None:
            q = q.where(TaSkill.key.in_(list(keys)))
        return list(self.db.execute(q).scalars())

    # Requisitions ---------------------------------------------------------------------
    def requisition(self, req_id: int, *, for_update: bool = False) -> TaRequisition | None:
        q = select(TaRequisition).where(TaRequisition.id == req_id)
        if for_update:
            q = q.with_for_update().execution_options(populate_existing=True)
        return self.db.execute(q).scalar_one_or_none()

    def requisition_by_key(self, user_id: int, key: str) -> TaRequisition | None:
        return self.db.execute(
            select(TaRequisition).where(
                TaRequisition.created_by_user_id == user_id, TaRequisition.idempotency_key == key
            )
        ).scalar_one_or_none()

    def add_requisition(self, row: TaRequisition) -> bool:
        return self._insert(row)

    def requisitions(
        self,
        *,
        hiring_manager_ids: Collection[int] | None,
        created_by_user_id: int | None,
        status: str | None,
        limit: int = 200,
    ) -> list[TaRequisition]:
        """``hiring_manager_ids=None`` means no scope (HR). Otherwise the scope is the ids
        plus anything the user created."""
        q = select(TaRequisition)
        if hiring_manager_ids is not None:
            scope: list[ColumnElement[bool]] = [
                TaRequisition.hiring_manager_employee_id.in_(list(hiring_manager_ids))
            ]
            if created_by_user_id is not None:
                scope.append(TaRequisition.created_by_user_id == created_by_user_id)
            q = q.where(or_(*scope))
        if status:
            q = q.where(TaRequisition.status == status)
        return list(self.db.execute(q.order_by(TaRequisition.id.desc()).limit(limit)).scalars())

    def requisition_skills(self, req_id: int) -> list[TaRequisitionSkill]:
        return list(
            self.db.execute(
                select(TaRequisitionSkill)
                .where(TaRequisitionSkill.requisition_id == req_id)
                .order_by(TaRequisitionSkill.weight.desc(), TaRequisitionSkill.skill_key)
            ).scalars()
        )

    def requisition_keywords(self, req_id: int) -> list[TaRequisitionKeyword]:
        return list(
            self.db.execute(
                select(TaRequisitionKeyword)
                .where(TaRequisitionKeyword.requisition_id == req_id)
                .order_by(TaRequisitionKeyword.weight.desc(), TaRequisitionKeyword.term)
            ).scalars()
        )

    def replace_terms(
        self,
        req_id: int,
        skills: Iterable[TaRequisitionSkill],
        keywords: Iterable[TaRequisitionKeyword],
    ) -> None:
        self.db.execute(
            delete(TaRequisitionSkill).where(TaRequisitionSkill.requisition_id == req_id)
        )
        self.db.execute(
            delete(TaRequisitionKeyword).where(TaRequisitionKeyword.requisition_id == req_id)
        )
        self.db.add_all([*skills, *keywords])
        self.db.flush()

    def stages_by_requisition(self, req_ids: Collection[int]) -> dict[int, list[str]]:
        out: dict[int, list[str]] = {i: [] for i in req_ids}
        if not req_ids:
            return out
        rows = self.db.execute(
            select(TaApplication.requisition_id, TaApplication.stage).where(
                TaApplication.requisition_id.in_(list(req_ids))
            )
        )
        for rid, stage in rows:
            out[rid].append(stage)
        return out

    def hire_count(self, req_id: int) -> int:
        return int(
            self.db.execute(
                select(func.count())
                .select_from(TaHireDecision)
                .join(TaApplication, TaApplication.id == TaHireDecision.application_id)
                .where(TaApplication.requisition_id == req_id, TaHireDecision.outcome == "hire")
            ).scalar_one()
        )

    # Candidates -----------------------------------------------------------------------
    def candidate(self, candidate_id: int, *, for_update: bool = False) -> TaCandidate | None:
        if not for_update:
            return self.db.get(TaCandidate, candidate_id)
        q = (
            select(TaCandidate)
            .where(TaCandidate.id == candidate_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
        return self.db.execute(q).scalar_one_or_none()

    def any_hire_decision(self, app_ids: Collection[int]) -> bool:
        if not app_ids:
            return False
        return (
            self.db.execute(
                select(TaHireDecision.id).where(
                    TaHireDecision.application_id.in_(list(app_ids)),
                    TaHireDecision.outcome == "hire",
                )
            ).first()
            is not None
        )

    def erase_application_texts(self, app_ids: Collection[int], placeholder: str) -> None:
        """Empty the free text written about these applications (FR-ATS-009).

        CV text, stage reasons, decision reasons and interview notes are cleared, and the
        uploaded CV files are deleted. Screening
        keeps score and matched terms but loses the CV snippets. Stages, dates, ratings and
        counts stay, so pipeline and hire statistics do not change.
        """
        ids = list(app_ids)
        if not ids:
            return
        self.db.execute(update(TaApplication).where(TaApplication.id.in_(ids)).values(cv_text=""))
        self.db.execute(
            update(TaApplicationEvent)
            .where(TaApplicationEvent.application_id.in_(ids))
            .values(reason=None)
        )
        self.db.execute(
            update(TaHireDecision)
            .where(TaHireDecision.application_id.in_(ids))
            .values(reason=placeholder)
        )
        interviews = select(TaInterview.id).where(TaInterview.application_id.in_(ids))
        self.db.execute(
            update(TaInterviewFeedback)
            .where(TaInterviewFeedback.interview_id.in_(interviews))
            .values(notes="")
        )
        shots = self.db.execute(
            select(TaScreeningResult).where(TaScreeningResult.application_id.in_(ids))
        ).scalars()
        for shot in shots:
            x = dict(shot.explanation)
            x["terms"] = [{**t, "snippets": []} for t in x.get("terms", [])]
            shot.explanation = x
        self.db.execute(delete(TaApplicationCv).where(TaApplicationCv.application_id.in_(ids)))
        self.db.flush()

    # CV files ------------------------------------------------------------------------------

    def cv_file(self, app_id: int) -> TaApplicationCv | None:
        return self.db.execute(
            select(TaApplicationCv).where(TaApplicationCv.application_id == app_id)
        ).scalar_one_or_none()

    def replace_cv_file(self, row: TaApplicationCv) -> None:
        """One file per application: the new upload replaces the old one."""
        self.delete_cv_file(row.application_id)
        self.db.add(row)
        self.db.flush()

    def delete_cv_file(self, app_id: int) -> bool:
        result = self.db.execute(
            delete(TaApplicationCv).where(TaApplicationCv.application_id == app_id)
        )
        self.db.flush()
        return bool(getattr(result, "rowcount", 0))

    def candidates(self, ids: Collection[int]) -> dict[int, TaCandidate]:
        if not ids:
            return {}
        rows = self.db.execute(select(TaCandidate).where(TaCandidate.id.in_(list(ids)))).scalars()
        return {c.id: c for c in rows}

    def candidate_by_email(self, email: str) -> TaCandidate | None:
        return self.db.execute(
            select(TaCandidate).where(TaCandidate.email == email)
        ).scalar_one_or_none()

    def add_candidate(self, row: TaCandidate) -> bool:
        return self._insert(row)

    def search_candidates(
        self, *, query: str | None, limit: int, offset: int, retention_before: date | None = None
    ) -> tuple[list[tuple[TaCandidate, int]], int]:
        """``retention_before`` keeps only candidates not yet erased whose retention date
        is earlier than that day (HR's "retention ended" list)."""
        base = select(TaCandidate)
        if retention_before is not None:
            base = base.where(
                TaCandidate.erased_at.is_(None), TaCandidate.retain_until < retention_before
            )
        if query:
            like = f"%{_escape_like(query.strip().lower())}%"
            base = base.where(
                or_(
                    func.lower(TaCandidate.display_name).like(like, escape="\\"),
                    func.lower(TaCandidate.email).like(like, escape="\\"),
                )
            )
        total = self.db.execute(select(func.count()).select_from(base.subquery())).scalar_one()
        rows = list(
            self.db.execute(
                base.order_by(TaCandidate.display_name, TaCandidate.id).limit(limit).offset(offset)
            ).scalars()
        )
        counts = dict(
            self.db.execute(
                select(TaApplication.candidate_id, func.count())
                .where(TaApplication.candidate_id.in_([c.id for c in rows] or [0]))
                .group_by(TaApplication.candidate_id)
            ).all()
        )
        return [(c, int(counts.get(c.id, 0))) for c in rows], int(total)

    # Applications ---------------------------------------------------------------------
    def application(self, app_id: int, *, for_update: bool = False) -> TaApplication | None:
        q = select(TaApplication).where(TaApplication.id == app_id)
        if for_update:
            q = q.with_for_update().execution_options(populate_existing=True)
        return self.db.execute(q).scalar_one_or_none()

    def application_by_key(self, user_id: int, key: str) -> TaApplication | None:
        return self.db.execute(
            select(TaApplication).where(
                TaApplication.created_by_user_id == user_id, TaApplication.idempotency_key == key
            )
        ).scalar_one_or_none()

    def application_of(self, candidate_id: int, requisition_id: int) -> TaApplication | None:
        return self.db.execute(
            select(TaApplication).where(
                TaApplication.candidate_id == candidate_id,
                TaApplication.requisition_id == requisition_id,
            )
        ).scalar_one_or_none()

    def add_application(self, row: TaApplication) -> bool:
        return self._insert(row)

    def applications_of_requisition(self, req_id: int, *, limit: int = 500) -> list[TaApplication]:
        return list(
            self.db.execute(
                select(TaApplication)
                .where(TaApplication.requisition_id == req_id)
                .order_by(TaApplication.applied_at, TaApplication.id)
                .limit(limit)
            ).scalars()
        )

    def applications_of_candidate(self, candidate_id: int) -> list[TaApplication]:
        return list(
            self.db.execute(
                select(TaApplication)
                .where(TaApplication.candidate_id == candidate_id)
                .order_by(TaApplication.applied_at.desc(), TaApplication.id.desc())
            ).scalars()
        )

    def requisitions_by_ids(self, ids: Collection[int]) -> dict[int, TaRequisition]:
        if not ids:
            return {}
        rows = self.db.execute(
            select(TaRequisition).where(TaRequisition.id.in_(list(ids)))
        ).scalars()
        return {r.id: r for r in rows}

    # Stage history, screening ---------------------------------------------------------
    def add_event(self, row: TaApplicationEvent) -> None:
        self.db.add(row)
        self.db.flush()

    def events(self, app_id: int) -> list[TaApplicationEvent]:
        return list(
            self.db.execute(
                select(TaApplicationEvent)
                .where(TaApplicationEvent.application_id == app_id)
                .order_by(TaApplicationEvent.id)
            ).scalars()
        )

    def add_screening(self, row: TaScreeningResult) -> None:
        self.db.add(row)
        self.db.flush()

    def latest_screening(self, app_id: int) -> TaScreeningResult | None:
        return self.db.execute(
            select(TaScreeningResult)
            .where(TaScreeningResult.application_id == app_id)
            .order_by(TaScreeningResult.id.desc())
            .limit(1)
        ).scalar_one_or_none()

    def latest_scores(self, app_ids: Collection[int]) -> dict[int, float]:
        if not app_ids:
            return {}
        newest = (
            select(func.max(TaScreeningResult.id))
            .where(TaScreeningResult.application_id.in_(list(app_ids)))
            .group_by(TaScreeningResult.application_id)
        )
        rows = self.db.execute(
            select(TaScreeningResult.application_id, TaScreeningResult.score).where(
                TaScreeningResult.id.in_(newest)
            )
        )
        return {a: s for a, s in rows}

    # Interviews, feedback -------------------------------------------------------------
    def interview(self, interview_id: int, *, for_update: bool = False) -> TaInterview | None:
        q = select(TaInterview).where(TaInterview.id == interview_id)
        if for_update:
            q = q.with_for_update().execution_options(populate_existing=True)
        return self.db.execute(q).scalar_one_or_none()

    def add_interview(self, row: TaInterview, panelist_ids: Iterable[int]) -> None:
        self.db.add(row)
        self.db.flush()
        self.db.add_all(
            TaInterviewPanelist(interview_id=row.id, employee_id=e) for e in panelist_ids
        )
        self.db.flush()

    def interviews_of_application(self, app_id: int) -> list[TaInterview]:
        return list(
            self.db.execute(
                select(TaInterview)
                .where(TaInterview.application_id == app_id)
                .order_by(TaInterview.scheduled_at, TaInterview.id)
            ).scalars()
        )

    def panelists(self, interview_ids: Collection[int]) -> dict[int, list[int]]:
        out: dict[int, list[int]] = {i: [] for i in interview_ids}
        if not interview_ids:
            return out
        rows = self.db.execute(
            select(TaInterviewPanelist.interview_id, TaInterviewPanelist.employee_id)
            .where(TaInterviewPanelist.interview_id.in_(list(interview_ids)))
            .order_by(TaInterviewPanelist.employee_id)
        )
        for iid, eid in rows:
            out[iid].append(eid)
        return out

    def interviews_of_panelist(self, employee_id: int) -> list[TaInterview]:
        return list(
            self.db.execute(
                select(TaInterview)
                .join(TaInterviewPanelist, TaInterviewPanelist.interview_id == TaInterview.id)
                .where(TaInterviewPanelist.employee_id == employee_id)
                .order_by(TaInterview.scheduled_at.desc(), TaInterview.id.desc())
                .limit(200)
            ).scalars()
        )

    def feedback_for(self, interview_ids: Collection[int]) -> list[TaInterviewFeedback]:
        if not interview_ids:
            return []
        return list(
            self.db.execute(
                select(TaInterviewFeedback)
                .where(TaInterviewFeedback.interview_id.in_(list(interview_ids)))
                .order_by(TaInterviewFeedback.id)
            ).scalars()
        )

    def feedback_of(self, interview_id: int, employee_id: int) -> TaInterviewFeedback | None:
        return self.db.execute(
            select(TaInterviewFeedback).where(
                TaInterviewFeedback.interview_id == interview_id,
                TaInterviewFeedback.panelist_employee_id == employee_id,
            )
        ).scalar_one_or_none()

    def add_feedback(self, row: TaInterviewFeedback) -> bool:
        return self._insert(row)

    # Decisions ------------------------------------------------------------------------
    def decision(self, app_id: int) -> TaHireDecision | None:
        return self.db.execute(
            select(TaHireDecision).where(TaHireDecision.application_id == app_id)
        ).scalar_one_or_none()

    def add_decision(self, row: TaHireDecision) -> bool:
        return self._insert(row)

    def interview_counts(self, app_ids: Collection[int]) -> dict[int, int]:
        if not app_ids:
            return {}
        rows = self.db.execute(
            select(TaInterview.application_id, func.count())
            .where(TaInterview.application_id.in_(list(app_ids)))
            .group_by(TaInterview.application_id)
        )
        return {a: int(n) for a, n in rows}

    def applications_visible_to_hiring_manager(
        self, candidate_id: int, hiring_manager_employee_id: int
    ) -> list[TaApplication]:
        return list(
            self.db.execute(
                select(TaApplication)
                .join(TaRequisition, TaRequisition.id == TaApplication.requisition_id)
                .where(
                    and_(
                        TaApplication.candidate_id == candidate_id,
                        TaRequisition.hiring_manager_employee_id == hiring_manager_employee_id,
                    )
                )
                .order_by(TaApplication.applied_at.desc())
            ).scalars()
        )

    def touch(self, app: TaApplication, when: datetime) -> None:
        app.updated_at = when
        self.db.flush()
