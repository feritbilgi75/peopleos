"""SQL adapters for the recruiting ports (MODULE2_PLAN.md section 8).

Wired in ``app/container.py``. Counts and dates only: candidate identities, CV text and
feedback never leave Module 2. The ports carry no authorization: the caller applies its own.

Stage counts "as of" a date are rebuilt from the stage history, so a past month shows
where each application stood then, not where it stands now.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import UTC, date, datetime, time

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.clock import as_utc
from app.modules.talent.ports import HireDTO, RequisitionDTO, StageCountDTO
from app.modules.talent.recruiting.models import (
    TaApplication,
    TaApplicationEvent,
    TaCandidate,
    TaHireDecision,
    TaRequisition,
)
from app.modules.talent.recruiting.pipeline import STAGES


def _end_of(day: date) -> datetime:
    return datetime.combine(day, time.max, tzinfo=UTC)


def _day(value: datetime) -> date:
    return as_utc(value).date()


class SqlRecruitingFacts:
    def __init__(self, db: Session) -> None:
        self._db = db

    def pipeline(self, *, as_of: date, department_id: int | None = None) -> list[StageCountDTO]:
        """Applications per requisition and stage on ``as_of``. Zero counts are left out."""
        cutoff = _end_of(as_of)
        q = (
            select(TaRequisition.id, TaRequisition.department_id, TaApplication.id)
            .join(TaApplication, TaApplication.requisition_id == TaRequisition.id)
            .where(TaApplication.applied_at <= cutoff)
        )
        if department_id is not None:
            q = q.where(TaRequisition.department_id == department_id)
        owner = {a: (r, d) for r, d, a in self._db.execute(q)}
        if not owner:
            return []
        stage_of: dict[int, str] = {}
        events = self._db.execute(
            select(TaApplicationEvent.application_id, TaApplicationEvent.to_stage)
            .where(
                TaApplicationEvent.application_id.in_(list(owner)),
                TaApplicationEvent.at <= cutoff,
            )
            .order_by(TaApplicationEvent.id)
        )
        for app_id, stage in events:
            stage_of[app_id] = stage
        counts: dict[tuple[int, int, str], int] = defaultdict(int)
        for app_id, (req_id, dept) in owner.items():
            counts[(req_id, dept, stage_of.get(app_id, "applied"))] += 1
        order = {s: i for i, s in enumerate(STAGES)}
        return [
            StageCountDTO(req_id, dept, stage, n)
            for (req_id, dept, stage), n in sorted(
                counts.items(), key=lambda kv: (kv[0][0], order[kv[0][2]])
            )
        ]

    def hires(self, *, since: date, until: date) -> list[HireDTO]:
        rows = self._db.execute(
            select(TaHireDecision, TaApplication, TaRequisition, TaCandidate.source)
            .join(TaApplication, TaApplication.id == TaHireDecision.application_id)
            .join(TaRequisition, TaRequisition.id == TaApplication.requisition_id)
            .outerjoin(TaCandidate, TaCandidate.id == TaApplication.candidate_id)
            .where(
                TaHireDecision.outcome == "hire",
                TaHireDecision.decided_at >= datetime.combine(since, time.min, tzinfo=UTC),
                TaHireDecision.decided_at <= _end_of(until),
            )
            .order_by(TaHireDecision.decided_at, TaHireDecision.id)
        ).all()
        out: list[HireDTO] = []
        for d, a, r, source in rows:
            applied, decided = _day(a.applied_at), _day(d.decided_at)
            internal = a.employee_id is not None
            out.append(
                HireDTO(
                    application_id=a.id,
                    requisition_id=r.id,
                    department_id=r.department_id,
                    position_id=r.position_id,
                    internal=internal,
                    applied_on=applied,
                    decided_on=decided,
                    days_to_hire=max(0, (decided - applied).days),
                    source="internal" if internal else (source or "other"),
                )
            )
        return out

    def open_requisitions(self, *, as_of: date) -> list[tuple[int, int, int]]:
        """(requisition_id, department_id, open headcount) for requisitions open on ``as_of``."""
        cutoff = _end_of(as_of)
        reqs = self._db.execute(
            select(TaRequisition).where(
                TaRequisition.opened_at.is_not(None), TaRequisition.opened_at <= cutoff
            )
        ).scalars()
        open_now = [r for r in reqs if r.closed_at is None or as_utc(r.closed_at) > cutoff]
        if not open_now:
            return []
        hired = dict(
            self._db.execute(
                select(TaApplication.requisition_id, func.count())
                .join(TaHireDecision, TaHireDecision.application_id == TaApplication.id)
                .where(
                    TaApplication.requisition_id.in_([r.id for r in open_now]),
                    TaHireDecision.outcome == "hire",
                    TaHireDecision.decided_at <= cutoff,
                )
                .group_by(TaApplication.requisition_id)
            ).all()
        )
        out = []
        for r in sorted(open_now, key=lambda x: x.id):
            left = r.headcount - int(hired.get(r.id, 0))
            if left > 0:
                out.append((r.id, r.department_id, left))
        return out


class SqlRecruitingPipeline:
    """Read model for Module 3 workforce planning: one row per requisition."""

    def __init__(self, db: Session) -> None:
        self._db = db

    def requisitions(self, *, start: date, end: date) -> list[RequisitionDTO]:
        """Requisitions open at any point in [start, end]."""
        reqs = [
            r
            for r in self._db.execute(
                select(TaRequisition).where(
                    TaRequisition.opened_at.is_not(None),
                    TaRequisition.opened_at <= _end_of(end),
                )
            ).scalars()
            if r.closed_at is None or _day(r.closed_at) >= start
        ]
        if not reqs:
            return []
        ids = [r.id for r in reqs]
        applicants = dict(
            self._db.execute(
                select(TaApplication.requisition_id, func.count())
                .where(TaApplication.requisition_id.in_(ids))
                .group_by(TaApplication.requisition_id)
            ).all()
        )
        offers = dict(
            self._db.execute(
                select(TaApplication.requisition_id, func.count(func.distinct(TaApplication.id)))
                .join(TaApplicationEvent, TaApplicationEvent.application_id == TaApplication.id)
                .where(
                    TaApplication.requisition_id.in_(ids), TaApplicationEvent.to_stage == "offer"
                )
                .group_by(TaApplication.requisition_id)
            ).all()
        )
        hired = dict(
            self._db.execute(
                select(TaApplication.requisition_id, func.count())
                .join(TaHireDecision, TaHireDecision.application_id == TaApplication.id)
                .where(TaApplication.requisition_id.in_(ids), TaHireDecision.outcome == "hire")
                .group_by(TaApplication.requisition_id)
            ).all()
        )
        out: list[RequisitionDTO] = []
        for r in sorted(reqs, key=lambda x: x.id):
            assert r.opened_at is not None
            closed = _day(r.closed_at) if r.closed_at else None
            filled = closed is not None and int(hired.get(r.id, 0)) >= r.headcount
            out.append(
                RequisitionDTO(
                    id=r.id,
                    department_id=r.department_id,
                    opened_on=_day(r.opened_at),
                    filled_on=closed if filled else None,
                    cancelled_on=closed if closed is not None and not filled else None,
                    applicants=int(applicants.get(r.id, 0)),
                    offers_made=int(offers.get(r.id, 0)),
                    offers_accepted=int(hired.get(r.id, 0)),
                )
            )
        return out
