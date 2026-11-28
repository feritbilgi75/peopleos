"""Module catalogue API (FR-PLAT-005)."""

from __future__ import annotations

from dataclasses import asdict

from fastapi import APIRouter, Depends

from app.platform.catalogue.catalogue import CATALOGUE, PLATFORM_FEATURES
from app.platform.identity.deps import current_principal

router = APIRouter(prefix="/modules", tags=["catalogue"], dependencies=[Depends(current_principal)])


@router.get("")
def list_modules() -> dict:
    return {
        "scope_notice": (
            "The assignment's 'Marketing Automation Module' was clarified to mean Module 4, "
            "AI-Powered HR Experience & Process Automation (RC-001, confirmed 24 November 2026). "
            "All four modules are built and tested: Core HR, Talent, People Analytics and the "
            "AI-Powered HR Experience (Module 4). All data is fictional."
        ),
        "modules": [asdict(m) for m in CATALOGUE],
        "platform": [asdict(f) for f in PLATFORM_FEATURES],
    }
