"""Module 3 router: mounts the slice routers under /analytics. Owner: WP-3a."""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.analytics.attrition.api import router as attrition_router
from app.modules.analytics.dashboard.api import router as dashboard_router
from app.modules.analytics.planning.api import router as planning_router
from app.modules.analytics.skills.api import router as skills_router

router = APIRouter(prefix="/analytics")
for r in (dashboard_router, planning_router, attrition_router, skills_router):
    router.include_router(r)
