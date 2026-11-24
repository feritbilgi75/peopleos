"""Module 4 router: mounts the sub-package routers and the personal summary."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.modules.experience.copilot.api import router as copilot_router
from app.modules.experience.decision.api import router as decision_router
from app.modules.experience.deps import get_engagement, get_workflows
from app.modules.experience.engagement.api import router as engagement_router
from app.modules.experience.engagement.service import EngagementService
from app.modules.experience.workflows.api import router as workflows_router
from app.modules.experience.workflows.service import WorkflowService
from app.platform.identity.deps import require
from app.platform.identity.permissions import Permission, Principal

router = APIRouter()
for r in (workflows_router, copilot_router, decision_router, engagement_router):
    router.include_router(r)


class ExperienceSummary(BaseModel):
    open_requests: int
    awaiting_my_decision: int
    surveys_to_answer: int


@router.get("/experience/summary", response_model=ExperienceSummary, tags=["experience"])
def summary(
    p: Principal = Depends(require(Permission.EXPERIENCE_USE)),
    wf: WorkflowService = Depends(get_workflows),
    eng: EngagementService = Depends(get_engagement),
) -> ExperienceSummary:
    s = wf.summary(p)
    return ExperienceSummary(
        open_requests=s["open_requests"],
        awaiting_my_decision=s["awaiting_my_decision"],
        surveys_to_answer=eng.open_surveys_waiting(p),
    )
