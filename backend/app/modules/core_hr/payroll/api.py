"""Module 1 payroll and benefits: HTTP API (presentation). Skeleton: WP-1d adds the routes."""

from __future__ import annotations

from fastapi import APIRouter

router = APIRouter(prefix="/hr", tags=["hr-payroll"])
