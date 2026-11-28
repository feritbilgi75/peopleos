"""Module 2 router: mounts the slice routers under /talent. Owner: WP-2.0."""

from __future__ import annotations

from fastapi import APIRouter

from app.modules.talent.career.api import router as career_router
from app.modules.talent.learning.api import router as learning_router
from app.modules.talent.lifecycle.api import router as lifecycle_router
from app.modules.talent.performance.api import router as performance_router
from app.modules.talent.recruiting.api import router as recruiting_router

router = APIRouter(prefix="/talent")
for r in (
    recruiting_router,
    lifecycle_router,
    performance_router,
    learning_router,
    career_router,
):
    router.include_router(r)
