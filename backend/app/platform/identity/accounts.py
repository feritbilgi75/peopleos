"""Public, read-only account lookup for other packages (no ORM objects leave this file).

Business modules need to turn workflow assignees (an employee or a role) into user
accounts to notify, and to show who acted. They use this interface instead of reading
``identity_`` tables themselves (data ownership, ADR-004).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.platform.identity.models import UserAccount
from app.platform.identity.permissions import Role


@dataclass(frozen=True)
class AccountDTO:
    user_id: int
    display_name: str
    role: Role
    employee_id: int | None


class AccountDirectory:
    def __init__(self, db: Session) -> None:
        self._db = db

    @staticmethod
    def _dto(u: UserAccount) -> AccountDTO:
        return AccountDTO(u.id, u.display_name, Role(u.role), u.employee_id)

    def by_ids(self, user_ids: Iterable[int]) -> dict[int, AccountDTO]:
        ids = set(user_ids)
        if not ids:
            return {}
        rows = self._db.execute(select(UserAccount).where(UserAccount.id.in_(ids))).scalars()
        return {u.id: self._dto(u) for u in rows}

    def for_employees(self, employee_ids: Iterable[int]) -> dict[int, AccountDTO]:
        """Active accounts keyed by employee id (employees without an account are absent)."""
        ids = set(employee_ids)
        if not ids:
            return {}
        rows = self._db.execute(
            select(UserAccount).where(
                UserAccount.employee_id.in_(ids), UserAccount.is_active.is_(True)
            )
        ).scalars()
        return {u.employee_id: self._dto(u) for u in rows if u.employee_id is not None}

    def with_roles(self, roles: Iterable[Role]) -> list[AccountDTO]:
        values = [r.value for r in roles]
        rows = self._db.execute(
            select(UserAccount)
            .where(UserAccount.role.in_(values), UserAccount.is_active.is_(True))
            .order_by(UserAccount.id)
        ).scalars()
        return [self._dto(u) for u in rows]

    def all_workforce(self) -> list[AccountDTO]:
        """Accounts linked to an employee record (survey eligibility, recognition)."""
        rows = self._db.execute(
            select(UserAccount)
            .where(UserAccount.employee_id.is_not(None), UserAccount.is_active.is_(True))
            .order_by(UserAccount.id)
        ).scalars()
        return [self._dto(u) for u in rows]
