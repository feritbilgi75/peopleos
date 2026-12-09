"""SQL adapter for the ``RecruitmentShortlist`` port read by Module 4 (FR-DECISION-007).

Wired in ``app/container.py``. Reads through ``RecruitingRepository`` and returns Module 2's own
stored screening result (``screening.screen``), so Module 4 ranks on the same score the
recruiter sees. Only the requisition's terms and matched flags leave: no candidate name,
e-mail, source, CV text or snippet. The port carries no authorization: the caller applies its own.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.modules.talent.ports import (
    OpenRequisitionDTO,
    ScreenedApplicationDTO,
    ScreeningTermDTO,
)
from app.modules.talent.recruiting.models import TaRequisition
from app.modules.talent.recruiting.pipeline import OPEN_STAGES
from app.modules.talent.recruiting.repository import RecruitingRepository


class SqlRecruitmentShortlist:
    def __init__(self, db: Session) -> None:
        self._repo = RecruitingRepository(db)

    def _dto(self, req: TaRequisition) -> OpenRequisitionDTO:
        return OpenRequisitionDTO(
            id=req.id,
            title=req.title,
            department_id=req.department_id,
            hiring_manager_employee_id=req.hiring_manager_employee_id,
            headcount=req.headcount,
            skills=tuple(
                (s.skill_key, s.min_level, s.weight, bool(s.required))
                for s in self._repo.requisition_skills(req.id)
            ),
        )

    def open_requisitions(self) -> list[OpenRequisitionDTO]:
        rows = self._repo.requisitions(
            hiring_manager_ids=None, created_by_user_id=None, status="open"
        )
        return [self._dto(r) for r in rows]

    def open_requisition(self, requisition_id: int) -> OpenRequisitionDTO | None:
        req = self._repo.requisition(requisition_id)
        if req is None or req.status != "open":
            return None
        return self._dto(req)

    def screened_applications(self, requisition_id: int) -> list[ScreenedApplicationDTO]:
        out = []
        for app in self._repo.applications_of_requisition(requisition_id):
            if app.stage not in OPEN_STAGES:
                continue
            shot = self._repo.latest_screening(app.id)
            x = shot.explanation if shot else {}
            out.append(
                ScreenedApplicationDTO(
                    application_id=app.id,
                    stage=app.stage,
                    score=shot.score if shot else None,
                    rules_version=shot.rules_version if shot else None,
                    terms=tuple(
                        ScreeningTermDTO(
                            kind=str(t.get("kind", "skill")),
                            label=str(t.get("label", "")),
                            weight=int(t.get("weight", 0)),
                            required=bool(t.get("required", False)),
                            matched=bool(t.get("matched", False)),
                        )
                        for t in x.get("terms", [])
                    ),
                    missing_required=tuple(str(m) for m in x.get("missing_required", [])),
                )
            )
        return out
