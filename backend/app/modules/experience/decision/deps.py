"""FastAPI dependency for recruitment and allocation decision support (FR-DECISION-007/008)."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.experience.decision.service import StaffingDecisionService
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.deps import DB, get_audit, get_container, request_meta


def get_staffing(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> StaffingDecisionService:
    return StaffingDecisionService(
        db,
        c.ports.core_hr(db),
        c.ports.skills(db),
        c.ports.recruitment_shortlist(db),
        c.ports.staffing_signals(db),
        AccountDirectory(db),
        audit,
        c.clock,
        meta,
        c.settings.survey_min_group_size,
    )
