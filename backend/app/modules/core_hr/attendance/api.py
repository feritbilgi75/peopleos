"""Module 1 time, attendance and leave: HTTP API (presentation). Skeleton: WP-1c adds the routes."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/hr", tags=["hr-time"])
