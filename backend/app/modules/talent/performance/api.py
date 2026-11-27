"""Module 2 performance and goals: HTTP API (presentation). Skeleton: WP-2c adds the routes."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/performance", tags=["talent-performance"])
