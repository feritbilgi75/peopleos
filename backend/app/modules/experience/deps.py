"""FastAPI dependencies that assemble Module 4 services from request-scoped parts."""

from __future__ import annotations

from fastapi import Depends
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.experience.copilot.service import CopilotService
from app.modules.experience.decision.service import DecisionService
from app.modules.experience.engagement.service import EngagementService
from app.modules.experience.workflows.repository import WorkflowRepository
from app.modules.experience.workflows.service import WorkflowService
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.deps import DB, get_audit, get_container, request_meta
from app.platform.notifications.service import EventPublisher


def get_workflows(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> WorkflowService:
    return WorkflowService(
        WorkflowRepository(db),
        c.ports.core_hr(db),
        c.ports.leave_ledger(db),
        AccountDirectory(db),
        EventPublisher(db, c.clock),
        audit,
        c.clock,
        meta,
    )


def get_copilot(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> CopilotService:
    return CopilotService(
        db,
        c.ports.core_hr(db),
        c.ports.benefits(db),
        WorkflowRepository(db),
        c.llm,
        audit,
        c.clock,
        meta,
    )


def get_decision(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> DecisionService:
    return DecisionService(
        db, c.ports.core_hr(db), c.ports.skills(db), AccountDirectory(db), audit, c.clock, meta
    )


def get_engagement(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> EngagementService:
    return EngagementService(
        db,
        c.ports.core_hr(db),
        AccountDirectory(db),
        EventPublisher(db, c.clock),
        audit,
        c.clock,
        meta,
        c.settings.survey_min_group_size,
    )
