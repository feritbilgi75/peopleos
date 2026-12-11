"""Public account interface for other packages (no ORM objects leave this file).

``AccountDirectory`` is read-only: business modules turn workflow assignees (an employee or
a role) into user accounts to notify, and show who acted.

``AccountAdmin`` is the only write port into ``identity_user``. Modules receive it from the
composition root (``Ports.account_admin`` in ``app/container.py``) and use it when Module 1
ends someone's employment (the sign-in is closed and every open session revoked) and when
HR approves a name or work e-mail change (the sign-in e-mail and display name follow).
It writes into the caller's transaction, so the HR record and the account change commit or
roll back together. Audit events hold ids, field names and counts, never an e-mail or name.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import Clock
from app.core.exceptions import AppError, Conflict, NotFound, PermissionDenied
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.models import UserAccount, UserSession
from app.platform.identity.permissions import Role

EVENT_ACCOUNT_DEACTIVATED = "identity.account.deactivated"
EVENT_ACCOUNT_REACTIVATED = "identity.account.reactivated"
EVENT_ACCOUNT_UPDATED = "identity.account.updated"
# Roles that run the system. The last active account of each can never be closed.
ADMIN_ROLES = frozenset({Role.HR_ADMIN, Role.SYSTEM_ADMIN})
EMAIL_MAX = 254
NAME_MAX = 120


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


# --- write port -----------------------------------------------------------------------


class InvalidAccountInput(AppError):
    """422: an e-mail or display name the sign-in account cannot take."""

    status_code = 422
    code = "invalid_input"

    def __init__(self, message: str, *, field: str) -> None:
        super().__init__(message)
        self.field = field


class AccountSelfChangeDenied(PermissionDenied):
    """403 after an ``access.denied`` row: nobody closes their own sign-in.

    The row is written in the caller's transaction. A route that keeps it commits before the
    403 goes out, and only does so when nothing else was written yet.
    """


@dataclass(frozen=True)
class AccountActor:
    """Who asks for the change. ``session_id`` is the caller's own session, which an e-mail
    change never revokes."""

    user_id: int | None
    label: str | None
    session_id: int | None = None


@dataclass(frozen=True)
class AccountState:
    user_id: int
    role: Role
    employee_id: int | None
    is_active: bool


@dataclass(frozen=True)
class AccountChange:
    user_id: int
    is_active: bool
    changed: bool
    sessions_revoked: int


def clean_account_email(value: str) -> str | None:
    """Lower-cased address, or ``None`` when it does not look like one."""
    text = value.strip().lower()
    local, _, domain = text.partition("@")
    if (
        not local
        or "." not in domain
        or domain.startswith(".")
        or domain.endswith(".")
        or "@" in domain
        or len(text) > EMAIL_MAX
        or any(ch.isspace() for ch in text)
    ):
        return None
    return text


class AccountAdmin(Protocol):
    """Write port into the sign-in accounts. It carries no role check: the calling module's
    route and policy decide who may trigger it."""

    def account_of_employee(self, employee_id: int) -> AccountState | None: ...

    def email_in_use(self, email: str, *, except_user_id: int | None = None) -> bool: ...

    def set_active(
        self, user_id: int, active: bool, *, actor: AccountActor, meta: RequestMeta | None = None
    ) -> AccountChange: ...

    def update_profile(
        self,
        user_id: int,
        *,
        email: str | None,
        display_name: str | None,
        actor: AccountActor,
        meta: RequestMeta | None = None,
    ) -> AccountChange: ...


class SqlAccountAdmin:
    """SQL adapter for ``AccountAdmin``. Writes into the caller's session; never commits."""

    def __init__(self, db: Session, clock: Clock) -> None:
        self._db = db
        self._clock = clock
        self._audit = AuditService(db, clock)

    @staticmethod
    def _state(u: UserAccount) -> AccountState:
        return AccountState(u.id, Role(u.role), u.employee_id, bool(u.is_active))

    def _user(self, user_id: int) -> UserAccount:
        user = self._db.execute(
            select(UserAccount).where(UserAccount.id == user_id).with_for_update()
        ).scalar_one_or_none()
        if user is None:
            raise NotFound("No sign-in account was found.", code="account_not_found")
        return user

    def account_of_employee(self, employee_id: int) -> AccountState | None:
        user = self._db.execute(
            select(UserAccount).where(UserAccount.employee_id == employee_id)
        ).scalar_one_or_none()
        return self._state(user) if user is not None else None

    def email_in_use(self, email: str, *, except_user_id: int | None = None) -> bool:
        q = select(UserAccount.id).where(UserAccount.email == email.strip().lower())
        if except_user_id is not None:
            q = q.where(UserAccount.id != except_user_id)
        return self._db.execute(q.limit(1)).first() is not None

    def _revoke_sessions(self, user_id: int, *, keep: int | None = None) -> int:
        sessions = self._db.execute(
            select(UserSession).where(
                UserSession.user_id == user_id, UserSession.revoked_at.is_(None)
            )
        ).scalars()
        now = self._clock.now()
        revoked = 0
        for s in sessions:
            if keep is not None and s.id == keep:
                continue
            s.revoked_at = now
            revoked += 1
        return revoked

    def _record(
        self,
        event: str,
        actor: AccountActor,
        user_id: int,
        meta: RequestMeta | None,
        details: dict[str, object],
    ) -> None:
        self._audit.record(
            event,
            AuditOutcome.SUCCESS,
            actor_user_id=actor.user_id,
            actor_label=actor.label,
            target=f"account:{user_id}",
            meta=meta,
            details=details,
        )

    def set_active(
        self, user_id: int, active: bool, *, actor: AccountActor, meta: RequestMeta | None = None
    ) -> AccountChange:
        if not active and actor.user_id is not None and actor.user_id == user_id:
            self._audit.record(
                AuditEventType.ACCESS_DENIED,
                AuditOutcome.DENIED,
                actor_user_id=actor.user_id,
                actor_label=actor.label,
                target=f"account:{user_id}",
                meta=meta,
                details={"reason": "self_deactivation"},
            )
            raise AccountSelfChangeDenied("You cannot close your own sign-in.")
        user = self._user(user_id)
        if bool(user.is_active) == active:
            # Idempotent: a second close (or open) changes nothing and writes no event.
            return AccountChange(user.id, active, False, 0)
        if not active and Role(user.role) in ADMIN_ROLES:
            others = self._db.execute(
                select(func.count())
                .select_from(UserAccount)
                .where(
                    UserAccount.role == user.role,
                    UserAccount.is_active.is_(True),
                    UserAccount.id != user.id,
                )
            ).scalar_one()
            if not others:
                raise Conflict(
                    "This is the last active administrator sign-in. It cannot be closed.",
                    code="last_admin",
                )
        user.is_active = active
        revoked = 0
        if not active:
            revoked = self._revoke_sessions(user.id)
        self._db.flush()
        self._record(
            EVENT_ACCOUNT_REACTIVATED if active else EVENT_ACCOUNT_DEACTIVATED,
            actor,
            user.id,
            meta,
            {"sessions_revoked": revoked},
        )
        return AccountChange(user.id, active, True, revoked)

    def update_profile(
        self,
        user_id: int,
        *,
        email: str | None,
        display_name: str | None,
        actor: AccountActor,
        meta: RequestMeta | None = None,
    ) -> AccountChange:
        user = self._user(user_id)
        changes: dict[str, str] = {}
        if email is not None:
            clean = clean_account_email(email)
            if clean is None:
                raise InvalidAccountInput("This e-mail address is not valid.", field="email")
            if clean != user.email:
                if self.email_in_use(clean, except_user_id=user.id):
                    raise Conflict("That e-mail is already used to sign in.", code="email_taken")
                changes["email"] = clean
        if display_name is not None:
            name = " ".join(display_name.split())
            if not name or len(name) > NAME_MAX:
                raise InvalidAccountInput("This name is not valid.", field="display_name")
            if name != user.display_name:
                changes["display_name"] = name
        if not changes:
            return AccountChange(user.id, bool(user.is_active), False, 0)
        # The caller has already written in this transaction (on SQLite a savepoint needs a
        # started transaction). The savepoint turns a parallel unique-key clash into a 409
        # instead of a broken session; the raise then rolls the whole request back.
        try:
            with self._db.begin_nested():
                for name, value in changes.items():
                    setattr(user, name, value)
                self._db.flush()
        except IntegrityError:
            raise Conflict("That e-mail is already used to sign in.", code="email_taken") from None
        revoked = 0
        if "email" in changes:
            # The sign-in identifier moved: other sessions end, the caller's own one stays.
            revoked = self._revoke_sessions(user.id, keep=actor.session_id)
            self._db.flush()
        self._record(
            EVENT_ACCOUNT_UPDATED,
            actor,
            user.id,
            meta,
            {"fields": sorted(changes), "sessions_revoked": revoked},
        )
        return AccountChange(user.id, bool(user.is_active), True, revoked)
