"""Public account interface for other packages (no ORM objects leave this file).

``AccountDirectory`` is read-only: business modules turn workflow assignees (an employee or
a role) into user accounts to notify, and show who acted.

``AccountAdmin`` is the only write port into ``identity_user``. Modules receive it from the
composition root (``Ports.account_admin`` in ``app/container.py``) and use it when Module 1
ends someone's employment (the sign-in is closed and every open session revoked) and when
HR approves a name or work e-mail change (the sign-in e-mail and display name follow).
It writes into the caller's transaction, so the HR record and the account change commit or
roll back together. Audit events hold ids, field names and counts, never an e-mail or name.

Joiners and reopened accounts (PDF §2.2.2 access management): ``invite`` creates a sign-in
that cannot be used yet (inactive, no password) and ``issue_activation`` gives an inactive
account a new one-time activation link. The person opens the link and sets their own
password (``AuthService.activate``); only then does the account become active. The random
token goes back to the caller once, for HR to hand over; the database keeps its SHA-256 only,
and neither the token nor its hash ever goes into an audit row or a log line.
"""

from __future__ import annotations

import secrets
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.clock import Clock, as_utc
from app.core.exceptions import AppError, Conflict, NotFound, PermissionDenied
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.models import AccountActivation, UserAccount, UserSession
from app.platform.identity.passwords import UNUSABLE_PASSWORD
from app.platform.identity.permissions import Role
from app.platform.identity.service import hash_token

EVENT_ACCOUNT_DEACTIVATED = "identity.account.deactivated"
EVENT_ACCOUNT_REACTIVATED = "identity.account.reactivated"
EVENT_ACCOUNT_UPDATED = "identity.account.updated"
EVENT_ACCOUNT_INVITED = "identity.account.invited"
EVENT_ACTIVATION_ISSUED = "identity.activation.issued"
EVENT_ACTIVATION_REVOKED = "identity.activation.revoked"
# How long an activation link works. Long enough to hand it over across a weekend.
ACTIVATION_TTL = timedelta(hours=72)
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


class SignInStatus(StrEnum):
    NONE = "none"  # no PeopleOS account for this person
    INVITED = "invited"  # account made, waiting for the person to set a password
    ACTIVE = "active"
    REVOKED = "revoked"  # closed (leaver, or closed early by HR); no open link


@dataclass(frozen=True)
class SignInState:
    status: SignInStatus
    user_id: int | None = None
    link_expires_at: datetime | None = None
    link_expired: bool = False


@dataclass(frozen=True)
class ActivationLink:
    """``token`` is shown once to HR and never stored or logged; only its hash is kept."""

    user_id: int
    token: str
    expires_at: datetime
    account_created: bool


def activation_path(token: str) -> str:
    """Frontend path of the activation page. The token sits in the URL fragment, which the
    browser never sends to a server, so it stays out of proxy logs and Referer headers."""
    return f"/activate#token={token}"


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

    def sign_in_state(self, employee_id: int) -> SignInState: ...

    def invite(
        self,
        employee_id: int,
        *,
        email: str,
        display_name: str,
        actor: AccountActor,
        meta: RequestMeta | None = None,
    ) -> ActivationLink: ...

    def issue_activation(
        self, user_id: int, *, actor: AccountActor, meta: RequestMeta | None = None
    ) -> ActivationLink: ...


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
        # Closing also ends any activation link still open, so an invited joiner who leaves
        # before using it cannot activate afterwards. An invited account is already inactive.
        links = self._revoke_links(user.id) if not active else 0
        if bool(user.is_active) == active:
            # Idempotent: a second close (or open) changes nothing and writes no event.
            if links:
                self._db.flush()
                self._record(EVENT_ACTIVATION_REVOKED, actor, user.id, meta, {"links": links})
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

    # --- activation links -------------------------------------------------------------

    def _open_links(self, user_id: int) -> list[AccountActivation]:
        return list(
            self._db.execute(
                select(AccountActivation)
                .where(
                    AccountActivation.user_id == user_id,
                    AccountActivation.used_at.is_(None),
                    AccountActivation.revoked_at.is_(None),
                )
                .order_by(AccountActivation.id)
            ).scalars()
        )

    def _revoke_links(self, user_id: int) -> int:
        now = self._clock.now()
        links = self._open_links(user_id)
        for link in links:
            link.revoked_at = now
        return len(links)

    def sign_in_state(self, employee_id: int) -> SignInState:
        user = self._db.execute(
            select(UserAccount).where(UserAccount.employee_id == employee_id)
        ).scalar_one_or_none()
        if user is None:
            return SignInState(SignInStatus.NONE)
        if user.is_active:
            return SignInState(SignInStatus.ACTIVE, user.id)
        links = self._open_links(user.id)
        if not links:
            return SignInState(SignInStatus.REVOKED, user.id)
        expires = as_utc(links[-1].expires_at)
        return SignInState(SignInStatus.INVITED, user.id, expires, expires <= self._clock.now())

    def _new_link(
        self, user: UserAccount, actor: AccountActor, meta: RequestMeta | None, *, created: bool
    ) -> ActivationLink:
        """Revoke every open link of ``user`` and add a fresh one (the only valid link)."""
        replaced = self._revoke_links(user.id)
        now = self._clock.now()
        token = secrets.token_urlsafe(32)  # 256 bits from the OS CSPRNG
        expires = now + ACTIVATION_TTL
        self._db.add(
            AccountActivation(
                token_hash=hash_token(token),
                user_id=user.id,
                created_by_user_id=actor.user_id,
                created_at=now,
                expires_at=expires,
            )
        )
        self._db.flush()
        self._record(
            EVENT_ACTIVATION_ISSUED,
            actor,
            user.id,
            meta,
            {"links_replaced": replaced, "valid_hours": ACTIVATION_TTL // timedelta(hours=1)},
        )
        return ActivationLink(user.id, token, expires, created)

    def invite(
        self,
        employee_id: int,
        *,
        email: str,
        display_name: str,
        actor: AccountActor,
        meta: RequestMeta | None = None,
    ) -> ActivationLink:
        """Create an inactive employee sign-in with no password, and its first link.

        The role is always ``employee``; a role change is a separate admin decision.
        """
        existing = self._db.execute(
            select(UserAccount.id).where(UserAccount.employee_id == employee_id)
        ).first()
        if existing is not None:
            raise Conflict("This person already has a PeopleOS sign-in.", code="account_exists")
        clean = clean_account_email(email)
        if clean is None:
            raise InvalidAccountInput("This e-mail address is not valid.", field="email")
        name = " ".join(display_name.split())
        if not name or len(name) > NAME_MAX:
            raise InvalidAccountInput("This name is not valid.", field="display_name")
        if self.email_in_use(clean):
            raise Conflict("That e-mail is already used to sign in.", code="email_taken")
        user = UserAccount(
            email=clean,
            display_name=name,
            password_hash=UNUSABLE_PASSWORD,
            role=Role.EMPLOYEE.value,
            employee_id=employee_id,
            is_active=False,
            failed_attempts=0,
            locked_until=None,
            created_at=self._clock.now(),
        )
        self._db.add(user)
        try:
            self._db.flush()
        except IntegrityError:
            # A parallel request took the e-mail or the employee first. The raise rolls the
            # whole request back, so the broken flush is never committed.
            raise Conflict("That e-mail is already used to sign in.", code="email_taken") from None
        self._record(EVENT_ACCOUNT_INVITED, actor, user.id, meta, {"role": user.role})
        return self._new_link(user, actor, meta, created=True)

    def issue_activation(
        self, user_id: int, *, actor: AccountActor, meta: RequestMeta | None = None
    ) -> ActivationLink:
        """A new link for an inactive account; any older link stops working.

        The old password is wiped, so a reopened account can only be used by whoever sets a
        new password through the link. Open sessions are revoked as well (closing already did,
        this is a second guard).
        """
        user = self._user(user_id)
        if user.is_active:
            raise Conflict("This sign-in is already active.", code="already_active")
        user.password_hash = UNUSABLE_PASSWORD
        user.failed_attempts = 0
        user.locked_until = None
        self._revoke_sessions(user.id)
        return self._new_link(user, actor, meta, created=False)
