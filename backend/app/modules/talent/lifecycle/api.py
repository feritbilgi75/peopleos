"""Module 2 onboarding and offboarding: HTTP API (presentation). Skeleton: WP-2b adds the routes."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/lifecycle", tags=["talent-lifecycle"])
