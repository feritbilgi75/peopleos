"""Module 3 FastAPI dependencies: build services from the container ports (presentation)."""

from __future__ import annotations

from collections.abc import Callable

from fastapi import Depends
from sqlalchemy.orm import Session

from app.container import Container
from app.modules.analytics.dashboard.service import DashboardService, Sources
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.deps import (
    DB,
    current_principal,
    deny,
    get_audit,
    get_container,
    request_meta,
)
from app.platform.identity.permissions import Permission, Principal


def require_any(*permissions: Permission) -> Callable[..., Principal]:
    """Like ``require``, but one of several permissions is enough. Denials are audited
    and committed before the 403, as in ``require``."""

    def _dep(
        principal: Principal = Depends(current_principal),
        audit: AuditService = Depends(get_audit),
        db: Session = DB,
        meta: RequestMeta = Depends(request_meta),
    ) -> Principal:
        if not any(principal.has(p) for p in permissions):
            target = "permission:" + "|".join(str(p) for p in permissions)
            err = deny(audit, principal, target, meta, "missing_permission")
            db.commit()
            raise err
        return principal

    return _dep


def sources(db: Session, c: Container) -> Sources:
    return Sources(
        directory=c.ports.core_hr(db),
        history=c.ports.employment_history(db),
        absence=c.ports.absence(db),
        payroll=c.ports.payroll_aggregates(db),
        recruiting=c.ports.recruiting_pipeline(db),
        goals=c.ports.performance_records(db),
        reviews=c.ports.performance_facts(db),
    )


def get_dashboard(
    db: Session = DB,
    audit: AuditService = Depends(get_audit),
    c: Container = Depends(get_container),
    meta: RequestMeta = Depends(request_meta),
) -> DashboardService:
    return DashboardService(
        db, sources(db, c), audit, c.clock, meta, c.settings.survey_min_group_size
    )
