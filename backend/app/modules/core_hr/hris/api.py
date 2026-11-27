"""Module 1 HRIS: HTTP API (presentation). Skeleton: WP-1a adds the routes."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/hr", tags=["hr-hris"])
