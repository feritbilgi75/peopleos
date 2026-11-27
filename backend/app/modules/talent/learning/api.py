"""Module 2 learning and development: HTTP API (presentation). Skeleton: WP-2d adds the routes."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/learning", tags=["talent-learning"])
