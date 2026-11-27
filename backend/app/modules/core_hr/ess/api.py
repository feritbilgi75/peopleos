"""Module 1 employee self-service: HTTP API (presentation). Skeleton: WP-1e adds the routes."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/hr", tags=["hr-ess"])
