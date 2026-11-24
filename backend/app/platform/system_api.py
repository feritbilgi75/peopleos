"""Operational endpoints: liveness, readiness (FR-PLAT-007) and metrics (QA-OBS-002)."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from app.container import Container
from app.core.db import ping
from app.platform.identity.deps import get_container, require
from app.platform.identity.permissions import Permission

health_router = APIRouter(prefix="/health", tags=["system"])
system_router = APIRouter(prefix="/system", tags=["system"])
log = logging.getLogger("peopleos.health")


@health_router.get("/live")
def live() -> dict:
    """Process is up. Never touches dependencies, so a DB outage does not cause restarts."""
    return {"status": "ok"}


@health_router.get("/ready")
def ready(container: Container = Depends(get_container)) -> JSONResponse:
    """Ready to serve traffic: the database answers within the pool timeout."""
    try:
        ping(container.engine)
    except SQLAlchemyError:
        log.warning("readiness_failed", extra={"reason": "database_unreachable"})
        return JSONResponse(
            {"status": "unavailable", "checks": {"database": "unreachable"}}, status_code=503
        )
    return JSONResponse({"status": "ok", "checks": {"database": "ok"}})


@system_router.get("/metrics")
def metrics(
    _=Depends(require(Permission.SYSTEM_METRICS_READ)),
    container: Container = Depends(get_container),
) -> dict:
    return container.metrics.snapshot()
