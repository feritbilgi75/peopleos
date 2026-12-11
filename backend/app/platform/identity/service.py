"""Authentication and session management (application layer).

Adapted from the Project #1 login design: scrypt hashing, generic failure message,
timing equalisation for unknown accounts, account lockout, and audit of every outcome.
Sessions are opaque server-side tokens (ADR-005): the browser holds a random token in
an HttpOnly cookie, the database holds only its SHA-256 hash.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from enum import StrEnum

from app.core.clock import Clock, as_utc
from app.core.config import Settings
from app.platform.audit.domain import AuditEventType, AuditOutcome
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.models import UserAccount, UserSession
from app.platform.identity.passwords import PasswordHasher, password_problem
from app.platform.identity.permissions import Principal, Role
from app.platform.identity.repository import (
    ActivationRepository,
    SessionRepository,
    UserRepository,
)

GENERIC_FAILURE = "Email or password is incorrect."
ACTIVATION_FAILURE = "This activation link is not valid. Ask HR for a new one."
EVENT_ACCOUNT_ACTIVATED = "identity.account.activated"
EVENT_ACTIVATION_FAILED = "identity.activation.failed"


class ActivationStatus(StrEnum):
    OK = "ok"
    INVALID = "activation_invalid"
    WEAK_PASSWORD = "weak_password"  # noqa: S105 - an error code, not a secret


@dataclass(frozen=True)
class ActivationResult:
    status: ActivationStatus
    message: str = ""


class LoginStatus(StrEnum):
    OK = "ok"
    INVALID = "invalid_credentials"
    LOCKED = "locked"


@dataclass(frozen=True)
class LoginResult:
    status: LoginStatus
    message: str = ""
    token: str | None = None
    csrf_token: str | None = None
    principal: Principal | None = None


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AuthService:
    def __init__(
        self,
        users: UserRepository,
        sessions: SessionRepository,
        hasher: PasswordHasher,
        audit: AuditService,
        clock: Clock,
        settings: Settings,
        activations: ActivationRepository | None = None,
    ) -> None:
        self._activations = activations or ActivationRepository(users.db)
        self._users = users
        self._sessions = sessions
        self._hasher = hasher
        self._audit = audit
        self._clock = clock
        self._settings = settings

    # -- sign in ---------------------------------------------------------------

    def login(self, email: str, password: str, meta: RequestMeta) -> LoginResult:
        email = (email or "").strip().lower()
        user = self._users.by_email(email, for_update=True) if email else None
        now = self._clock.now()

        if user is None or not user.is_active:
            self._hasher.verify_dummy(password)
            self._audit.record(
                AuditEventType.LOGIN_FAILED,
                AuditOutcome.FAILURE,
                actor_label=email[:254] or None,
                target="auth",
                meta=meta,
                details={"reason": "unknown_or_inactive"},
            )
            return LoginResult(LoginStatus.INVALID, GENERIC_FAILURE)

        if user.locked_until and as_utc(user.locked_until) > now:
            self._hasher.verify_dummy(password)
            self._audit.record(
                AuditEventType.LOGIN_LOCKED,
                AuditOutcome.DENIED,
                actor_user_id=user.id,
                actor_label=user.email,
                target="auth",
                meta=meta,
            )
            # Same response as a wrong password: a distinct "locked" answer would reveal
            # which e-mail addresses exist (only real accounts can become locked).
            return LoginResult(LoginStatus.LOCKED, GENERIC_FAILURE)

        if not self._hasher.verify(password, user.password_hash):
            user.failed_attempts += 1
            reason = "bad_password"
            if user.failed_attempts >= self._settings.lockout_threshold:
                user.locked_until = now + self._settings.lockout_duration
                user.failed_attempts = 0
                reason = "bad_password_lockout_started"
            self._audit.record(
                AuditEventType.LOGIN_FAILED,
                AuditOutcome.FAILURE,
                actor_user_id=user.id,
                actor_label=user.email,
                target="auth",
                meta=meta,
                details={"reason": reason},
            )
            return LoginResult(LoginStatus.INVALID, GENERIC_FAILURE)

        user.failed_attempts = 0
        user.locked_until = None
        if self._hasher.needs_rehash(user.password_hash):
            user.password_hash = self._hasher.hash(password)

        token = secrets.token_urlsafe(32)
        session = self._sessions.add(
            UserSession(
                token_hash=hash_token(token),
                user_id=user.id,
                created_at=now,
                last_seen_at=now,
                expires_at=now + self._settings.session_absolute_timeout,
                client_ip=meta.client_ip,
            )
        )
        self._audit.record(
            AuditEventType.LOGIN_SUCCEEDED,
            AuditOutcome.SUCCESS,
            actor_user_id=user.id,
            actor_label=user.email,
            target="auth",
            meta=meta,
        )
        return LoginResult(
            LoginStatus.OK,
            token=token,
            csrf_token=secrets.token_urlsafe(32),
            principal=_principal(user, session),
        )

    # -- per request ---------------------------------------------------------------

    def resolve(self, token: str | None) -> Principal | None:
        """Return the principal for a valid session token, else None.

        Enforces revocation, absolute expiry and idle timeout. ``last_seen_at`` is only
        written once per ``session_touch_interval`` to avoid a write on every request.
        """
        if not token or len(token) > 128:
            return None
        found = self._sessions.by_token_hash(hash_token(token))
        if found is None:
            return None
        session, user = found
        now = self._clock.now()
        if (
            session.revoked_at is not None
            or as_utc(session.expires_at) <= now
            or now - as_utc(session.last_seen_at) > self._settings.session_idle_timeout
            or not user.is_active
        ):
            return None
        if (now - as_utc(session.last_seen_at)).total_seconds() >= (
            self._settings.session_touch_interval_seconds
        ):
            session.last_seen_at = now
        return _principal(user, session)

    # -- activation (a new or reopened account sets its own password) ----------------

    def activate(self, token: str, password: str, meta: RequestMeta) -> ActivationResult:
        """Use a one-time activation link: set the password and make the account active.

        Unknown, used, expired and replaced links get one generic answer, so the endpoint tells
        nothing about which links exist. The password rule is checked before the link (it says
        nothing about the link). The token is never logged; audit rows hold the account id.
        """
        problem = password_problem(password)
        if problem is not None:
            return ActivationResult(ActivationStatus.WEAK_PASSWORD, problem)
        now = self._clock.now()
        reason = "unknown"
        found = None
        if token and len(token) <= 128:
            digest = hash_token(token)
            found = self._activations.by_token_hash(digest)
            # The row was found by its hash already; the constant-time comparison is a second
            # guard and keeps the check independent of how the database compares strings.
            if found is not None and not hmac.compare_digest(found[0].token_hash, digest):
                found = None
        if found is not None:
            link, user = found
            if link.used_at is not None:
                reason = "used"
            elif link.revoked_at is not None:
                reason = "revoked"
            elif as_utc(link.expires_at) <= now:
                reason = "expired"
            elif (problem := password_problem(password, email=user.email)) is not None:
                return ActivationResult(ActivationStatus.WEAK_PASSWORD, problem)
            else:
                user.password_hash = self._hasher.hash(password)
                user.is_active = True
                user.failed_attempts = 0
                user.locked_until = None
                link.used_at = now
                self._activations.close_others(user.id, keep=link.id, now=now)
                self._audit.record(
                    EVENT_ACCOUNT_ACTIVATED,
                    AuditOutcome.SUCCESS,
                    actor_user_id=user.id,
                    target=f"account:{user.id}",
                    meta=meta,
                )
                return ActivationResult(ActivationStatus.OK)
        # Same work as a success (one scrypt run) so timing does not tell a live link apart.
        self._hasher.verify_dummy(password)
        self._audit.record(
            EVENT_ACTIVATION_FAILED,
            AuditOutcome.FAILURE,
            target="auth",
            meta=meta,
            details={"reason": reason},
        )
        return ActivationResult(ActivationStatus.INVALID, ACTIVATION_FAILURE)

    def logout(self, token: str | None, meta: RequestMeta) -> None:
        if not token:
            return
        found = self._sessions.by_token_hash(hash_token(token))
        if found is None:
            return
        session, user = found
        if session.revoked_at is None:
            session.revoked_at = self._clock.now()
            self._audit.record(
                AuditEventType.LOGOUT,
                AuditOutcome.SUCCESS,
                actor_user_id=user.id,
                actor_label=user.email,
                target="auth",
                meta=meta,
            )


def _principal(user: UserAccount, session: UserSession) -> Principal:
    return Principal(
        user_id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=Role(user.role),
        employee_id=user.employee_id,
        session_id=session.id,
    )
