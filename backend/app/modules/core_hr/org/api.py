"""Module 1 organisation and positions: HTTP API (presentation). Skeleton: WP-1b adds the routes."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/hr", tags=["hr-org"])
