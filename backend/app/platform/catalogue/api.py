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
            "The first handout named a 'Marketing Automation Module' that does not exist. "
            "We read it as Module 4 (RC-001, 24 November 2026). The updated handout says "
            "'Implement the whole HRM.' All four modules are built and tested: Core HR, Talent, "
            "People Analytics and the AI-Powered HR Experience (Module 4). All data is fictional."
        ),
        "modules": [asdict(m) for m in CATALOGUE],
        "platform": [asdict(f) for f in PLATFORM_FEATURES],
    }
