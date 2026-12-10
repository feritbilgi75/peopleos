"""Module 4 adapter for Module 1's ``LeaveRequests`` port (FR-TIME-009, ADR-012).

Module 1 may not import Module 4, so Module 1 owns the contract (``core_hr/ports.py``) and
this file fills it with the workflow engine itself: every create, cancel and decision runs
through ``WorkflowService``, with the same state machine, approval policy, balance check,
ledger booking, audit events and notifications as the Module 4 screens. Nothing here
repeats an approval or balance rule; it only picks the leave request type and translates
rows into the port's DTO.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.exceptions import Conflict, NotFound
from app.modules.core_hr.ports import CoreHRDirectory, LeaveLedger, LeaveRequestDTO
from app.modules.experience.workflows.models import (
    XpWorkflowDefinition,
    XpWorkflowInstance,
)
from app.modules.experience.workflows.repository import WorkflowRepository
from app.modules.experience.workflows.service import WorkflowService
from app.modules.experience.workflows.state_machine import Action, State
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Principal
from app.platform.notifications.service import EventPublisher

LEAVE = "leave"
DEFAULT_KEY = "leave_request"  # the seeded leave request type; preferred when several exist


class WorkflowLeaveRequests:
    def __init__(
        self,
        db: Session,
        directory: CoreHRDirectory,
        ledger: LeaveLedger,
        clock: Clock,
        meta: RequestMeta,
    ) -> None:
        self._db = db
        self._repo = WorkflowRepository(db)
        self._accounts = AccountDirectory(db)
        self._svc = WorkflowService(
            self._repo,
            directory,
            ledger,
            self._accounts,
            EventPublisher(db, clock),
            AuditService(db, clock),
            clock,
            meta,
        )

    # --- helpers --------------------------------------------------------------------------

    def _definition(self) -> XpWorkflowDefinition:
        leave = [d for d in self._repo.active_definitions() if d.category == LEAVE]
        if not leave:
            raise NotFound(
                "Leave requests are not set up yet. Ask the People team.",
                code="leave_not_configured",
            )
        return next((d for d in leave if d.key == DEFAULT_KEY), leave[0])

    def _leave_instance(self, request_id: int) -> XpWorkflowInstance | None:
        inst = self._repo.instance(request_id)
        if inst is None:
            return None
        d = self._repo.definition(inst.definition_id)
        return inst if d is not None and d.category == LEAVE else None

    def _leave_rows(self, *conds: object) -> list[XpWorkflowInstance]:
        q = (
            select(XpWorkflowInstance)
            .join(XpWorkflowDefinition, XpWorkflowDefinition.id == XpWorkflowInstance.definition_id)
            .where(XpWorkflowDefinition.category == LEAVE, *conds)  # type: ignore[arg-type]
            .order_by(XpWorkflowInstance.id.desc())
            .limit(200)
        )
        return list(self._db.execute(q).scalars())

    def _dtos(self, actor: Principal, rows: list[XpWorkflowInstance]) -> list[LeaveRequestDTO]:
        names = {
            a.user_id: a.display_name
            for a in self._accounts.by_ids({i.requester_user_id for i in rows}).values()
        }
        out = []
        for inst in rows:
            tasks = self._repo.tasks(inst.id)
            pending = [t for t in tasks if t.status == "pending"]
            decided = [t for t in tasks if t.decided_at is not None and t.comment]
            pl = inst.payload
            out.append(
                LeaveRequestDTO(
                    id=inst.id,
                    requester_user_id=inst.requester_user_id,
                    requester_employee_id=inst.requester_employee_id,
                    requester_name=names.get(inst.requester_user_id, "Former user"),
                    leave_type=str(pl.get("leave_type", "")),
                    start_date=date.fromisoformat(pl["start_date"]),
                    end_date=date.fromisoformat(pl["end_date"]),
                    days=Decimal(str(pl.get("days", 0))),
                    note=pl.get("reason") or None,
                    state=inst.state,
                    created_at=inst.created_at,
                    updated_at=inst.updated_at,
                    waiting_on=pending[0].name if pending else None,
                    decision_note=decided[-1].comment if decided else None,
                    can_decide=bool(pending) and self._svc.actionable_task(actor, inst) is not None,
                )
            )
        return out

    def _dto(self, actor: Principal, inst: XpWorkflowInstance) -> LeaveRequestDTO:
        return self._dtos(actor, [inst])[0]

    def _reload(self, actor: Principal, request_id: int) -> LeaveRequestDTO:
        inst = self._repo.instance(request_id)
        assert inst is not None
        return self._dto(actor, inst)

    # --- port -----------------------------------------------------------------------------

    def create_request(
        self,
        actor: Principal,
        *,
        leave_type: str,
        start_date: date,
        end_date: date,
        note: str | None,
        idempotency_key: str,
    ) -> tuple[LeaveRequestDTO, bool]:
        d = self._definition()
        payload: dict[str, str] = {
            "leave_type": leave_type,
            "start_date": start_date.isoformat(),
            "end_date": end_date.isoformat(),
        }
        if note and note.strip():
            payload["reason"] = note.strip()
        view, created = self._svc.submit(actor, d.key, payload, idempotency_key)
        return self._reload(actor, view.id), created

    def by_idempotency_key(self, actor: Principal, key: str) -> LeaveRequestDTO | None:
        found = self._repo.by_idempotency_key(actor.user_id, key)
        inst = self._leave_instance(found.id) if found is not None else None
        return self._dto(actor, inst) if inst is not None else None

    def list_own(self, actor: Principal) -> list[LeaveRequestDTO]:
        return self._dtos(
            actor, self._leave_rows(XpWorkflowInstance.requester_user_id == actor.user_id)
        )

    def get(self, actor: Principal, request_id: int) -> LeaveRequestDTO | None:
        inst = self._leave_instance(request_id)
        return self._dto(actor, inst) if inst is not None else None

    def cancel(self, actor: Principal, request_id: int, reason: str | None) -> LeaveRequestDTO:
        if self._leave_instance(request_id) is None:
            raise NotFound("Leave request not found.")
        self._svc.cancel(actor, request_id, reason)
        return self._reload(actor, request_id)

    def list_for_approver(
        self, actor: Principal, requester_employee_ids: frozenset[int] | None
    ) -> list[LeaveRequestDTO]:
        conds: list[object] = [
            XpWorkflowInstance.state == State.PENDING_APPROVAL.value,
            XpWorkflowInstance.requester_user_id != actor.user_id,
        ]
        if requester_employee_ids is not None:
            if not requester_employee_ids:
                return []
            conds.append(XpWorkflowInstance.requester_employee_id.in_(requester_employee_ids))
        return self._dtos(actor, self._leave_rows(*conds))

    def decide(
        self, actor: Principal, request_id: int, *, approve: bool, note: str | None
    ) -> LeaveRequestDTO:
        inst = self._leave_instance(request_id)
        if inst is None:
            raise NotFound("Leave request not found.")
        task = next(
            (
                t
                for t in self._repo.tasks(inst.id)
                if t.status == "pending" and t.kind == "approval"
            ),
            None,
        )
        if task is None:
            raise Conflict("This request has already been decided.", code="already_decided")
        action = Action.APPROVE if approve else Action.REJECT
        self._svc.decide(actor, task.id, action, note)
        return self._reload(actor, request_id)
