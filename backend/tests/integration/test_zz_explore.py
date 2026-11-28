from sqlalchemy import func, select

from app.modules.core_hr.models import HrEmployee
from tests.conftest import Ctx


def test_explore(ctx: Ctx) -> None:
    mert = ctx.employee_id("manager")
    with ctx.db() as db:
        n = db.scalar(select(func.count()).select_from(HrEmployee).where(HrEmployee.manager_id == mert))
        print("mert reports", n)
        rows = db.execute(
            select(HrEmployee.department_id, func.count()).group_by(HrEmployee.department_id)
        ).all()
        print("dept sizes", rows)
    c = ctx.as_role("hr_admin")
    r = c.get("/api/v1/directory/employees", params={"q": "Kaya"})
    print(r.status_code, list(r.json().keys()), r.json()["total"] if "total" in r.json() else "")
    r = c.get("/api/v1/leave/balances")
    print(r.status_code)
    r = c.get(f"/api/v1/hr/leave/{ctx.employee_id('employee')}/ledger")
    print(r.status_code, str(r.json())[:300])
    emp = ctx.as_role("employee")
    r = emp.get("/api/v1/workflows/definitions")
    print(r.status_code, [d["key"] for d in r.json()])
