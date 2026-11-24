"""The demo seed produces a usable Module 4 demo and stays fictional."""

from __future__ import annotations

from sqlalchemy import func, select

from app.core.clock import FrozenClock
from app.models_registry import metadata
from app.modules.experience.engagement.models import XpSurveyResponse
from app.modules.experience.workflows.models import XpWorkflowInstance
from app.platform.identity.passwords import PasswordHasher
from app.platform.notifications.models import NtfOutboxEvent
from app.seed import _reset, seed
from tests.conftest import Ctx


def test_demo_activity_seed(ctx: Ctx) -> None:
    engine = ctx.client.app.state.container.engine
    metadata.drop_all(engine)
    metadata.create_all(engine)
    with ctx.db() as db, db.begin():
        seed(
            db,
            employees=60,
            password="x-demo-password",
            hasher=PasswordHasher(n=2**10),
            year=2026,
            demo_activity=True,
            clock=FrozenClock(),
        )
    with ctx.db() as db:
        states = db.execute(select(XpWorkflowInstance.state)).scalars().all()
        assert states == ["pending_approval", "pending_approval"]  # leave + onboarding
        responses = db.execute(select(func.count()).select_from(XpSurveyResponse)).scalar_one()
        assert responses >= 5
        assert (
            db.execute(
                select(func.count())
                .select_from(XpSurveyResponse)
                .where(XpSurveyResponse.respondent_user_id.is_not(None))
            ).scalar_one()
            == 0
        )
        assert db.execute(select(func.count()).select_from(NtfOutboxEvent)).scalar_one() >= 3
    with ctx.db() as db, db.begin():
        _reset(db)
    with ctx.db() as db:
        assert db.execute(select(func.count()).select_from(XpWorkflowInstance)).scalar_one() == 0
