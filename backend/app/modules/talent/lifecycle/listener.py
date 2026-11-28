"""Module 2 onboarding: the hire hook (application service, no FastAPI imports).

Recruiting calls ``on_hired`` inside the hire decision's transaction (``talent/hooks.py``).
This opens one draft onboarding case for the hired application. A second call for the same
application changes nothing. The employee record and the tasks come later, when a second HR
user approves the case.

The hook only gets a database session, so it uses the system clock like the other ports built
from a session.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.core.clock import Clock, SystemClock
from app.core.exceptions import Conflict, NotFound
from app.modules.talent import support
from app.modules.talent.lifecycle import checklist as rules
from app.modules.talent.lifecycle.models import TaLifecycleCase
from app.modules.talent.lifecycle.repository import LifecycleRepository
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Role
from app.platform.notifications.service import EventPublisher

EVENT_OPENED = "lifecycle.onboarding_opened"


def open_onboarding(
    db: Session, application_id: int, start_date: date, clock: Clock | None = None
) -> int | None:
    """Open the onboarding case for a hired application. Returns the case id, or None for an
    internal applicant (a move inside the company has no joiner case)."""
    clock = clock or SystemClock()
    repo = LifecycleRepository(db)
    existing = repo.case_for_application(application_id)
    if existing is not None:
        return existing.id
    ctx = repo.hire_context(application_id)
    if ctx is None:
        raise NotFound("Application not found.")
    if ctx.outcome != "hire":
        raise Conflict("The application has no hire decision.", code="not_hired")
    if ctx.internal_employee_id is not None or ctx.candidate_name is None:
        return None
    templates = repo.active_templates("onboarding")
    chosen = rules.pick_template([(t.id, t.department_id) for t in templates], ctx.department_id)
    template = next((t for t in templates if t.id == chosen), None)
    row = TaLifecycleCase(
        kind="onboarding",
        employee_id=None,
        application_id=application_id,
        person_name=ctx.candidate_name,
        job_title=ctx.job_title,
        position_id=ctx.position_id,
        department_id=ctx.department_id,
        manager_employee_id=ctx.hiring_manager_id,
        effective_date=start_date,
        template_id=template.id if template else None,
        template_version=template.version if template else None,
        status="draft",
        created_by_user_id=ctx.decided_by_user_id or 0,
        created_at=clock.now(),
    )
    if not repo.add_case(row):
        raise Conflict("The onboarding case could not be opened.", code="case_exists")
    support.record(
        AuditService(db, clock),
        RequestMeta(),
        None,
        "lifecycle.case_created",
        f"lifecycle_case:{row.id}",
        {"kind": "onboarding", "source": "hire", "application_id": application_id},
    )
    hr = [a.user_id for a in AccountDirectory(db).with_roles((Role.HR_SPECIALIST, Role.HR_ADMIN))]
    if hr:
        EventPublisher(db, clock).publish(
            EVENT_OPENED,
            recipients=hr,
            title="New starter to onboard",
            body="A hire was decided. An onboarding case is waiting for review.",
            link=f"/lifecycle/{row.id}",
        )
    return row.id
