"""Versioned API surface: every module router is mounted under /api/v1."""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.core_hr.api import router as directory_router
from app.modules.experience.api import router as experience_router
from app.platform.audit_api import router as audit_router
from app.platform.catalogue.api import router as catalogue_router
from app.platform.identity.api import router as identity_router
from app.platform.notifications.api import router as notifications_router
from app.platform.system_api import system_router

api_v1 = APIRouter(prefix="/api/v1")
for r in (
    identity_router,
    catalogue_router,
    directory_router,
    audit_router,
    system_router,
    notifications_router,
    experience_router,
):
    api_v1.include_router(r)
