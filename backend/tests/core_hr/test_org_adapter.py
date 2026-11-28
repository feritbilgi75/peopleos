"""OrgDirectory port adapter and the job-history hook of the org service."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import select

from app.modules.core_hr.models import HrDepartment, HrEmployee
from app.modules.core_hr.org.adapters import SqlOrgDirectory
from app.modules.core_hr.org.repository import OrgRepository
from app.modules.core_hr.org.service import OrgService
from app.modules.core_hr.ports import OrgDirectory
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.permissions import Principal, Role
from tests.conftest import Ctx


def test_department_tree_port_returns_parents_before_children(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        eng = db.execute(select(HrDepartment).where(HrDepartment.code == "ENG")).scalar_one()
        sub = HrDepartment(code="ENG-SUB", name="Platform", parent_id=eng.id)
        db.add(sub)
    with ctx.db() as db:
        port: OrgDirectory = SqlOrgDirectory(db)
        nodes = port.department_tree()
        total = db.query(HrDepartment).count()
    assert len(nodes) == total
    ids = [n.id for n in nodes]
    for n in nodes:
        if n.parent_id is not None:
            assert ids.index(n.parent_id) < ids.index(n.id)
    sub_node = next(n for n in nodes if n.code == "ENG-SUB")
    assert sub_node.parent_id == next(n.id for n in nodes if n.code == "ENG")


def test_positions_port_filters_by_department_and_status(ctx: Ctx) -> None:
    with ctx.db() as db:
        port = SqlOrgDirectory(db)
        eng = db.execute(select(HrDepartment.id).where(HrDepartment.code == "ENG")).scalar_one()
        everything = port.positions(department_id=None, status=None)
        in_eng = port.positions(department_id=eng, status=None)
        frozen = port.positions(department_id=None, status="frozen")
    assert in_eng and all(p.department_id == eng for p in in_eng)
    assert len(in_eng) < len(everything)
    assert frozen and all(p.status == "frozen" for p in frozen)
    assert all(isinstance(p.budgeted_fte, Decimal) for p in everything)


def test_manager_chain_port_is_nearest_first(ctx: Ctx) -> None:
    ayla, mert = ctx.employee_id("employee"), ctx.employee_id("manager")
    with ctx.db() as db:
        chain = SqlOrgDirectory(db).manager_chain(ayla)
        head = db.get(HrEmployee, mert).manager_id  # type: ignore[union-attr]
        assert SqlOrgDirectory(db).manager_chain(chain[-1]) == []  # the top has no manager
    assert chain[:2] == [mert, head]
    assert len(chain) == 3


def test_headcount_port_lists_every_department(ctx: Ctx) -> None:
    with ctx.db() as db:
        rows = SqlOrgDirectory(db).headcount(date(2026, 11, 24))
        depts = db.query(HrDepartment).count()
    assert len(rows) == depts
    assert all(r.open_fte == r.budgeted_fte - r.filled_fte for r in rows)  # nobody assigned yet


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def record(self, **kw: Any) -> None:
        self.calls.append(kw)


def test_service_calls_the_job_history_hook_for_transfers_and_manager_changes(ctx: Ctx) -> None:
    admin = Principal(
        ctx.user_id("hr_admin"), "admin@example.test", "A", Role.HR_ADMIN,
        ctx.employee_id("hr_admin"), 1,
    )  # fmt: skip
    ayla, selin = ctx.employee_id("employee"), ctx.employee_id("hr_specialist")
    rec = _Recorder()
    with ctx.db() as db, db.begin():
        svc = OrgService(
            OrgRepository(db), AuditService(db, ctx.clock), ctx.clock, RequestMeta(), rec
        )
        fin = db.execute(select(HrDepartment.id).where(HrDepartment.code == "FIN")).scalar_one()
        pos = svc.create_position(
            admin, code="HOOK-1", title="Hook", department_id=fin, pay_grade="E2",
            budgeted_fte=Decimal(2), reports_to_position_id=None,
        )  # fmt: skip
        svc.assign_position(admin, ayla, pos.id)
        svc.change_manager(admin, ayla, selin)
        svc.assign_position(admin, ayla, None)  # unassign: no history row
    assert [c["change_type"] for c in rec.calls] == ["transfer", "manager_change"]
    assert rec.calls[0]["department_id"] == fin and rec.calls[0]["position_id"] == pos.id
    assert rec.calls[1]["manager_id"] == selin and rec.calls[1]["employee_id"] == ayla
    assert all(c["actor_user_id"] == admin.user_id for c in rec.calls)
