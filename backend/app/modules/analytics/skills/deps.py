"""Module 3 skills: FastAPI dependency that builds the service from the container ports."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.analytics.skills.service import SkillsService, Sources
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.deps import DB, get_audit, get_container, request_meta


def get_skills(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> SkillsService:
    return SkillsService(
        db, Sources.from_ports(c.ports, db), audit, c.clock, meta, c.settings.survey_min_group_size
    )
