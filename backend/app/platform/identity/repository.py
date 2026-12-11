"""Repositories: the only code in the identity module that issues SQL."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.platform.identity.models import AccountActivation, UserAccount, UserSession


class UserRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    @property
    def db(self) -> Session:
        return self._db

    def by_email(self, email: str, *, for_update: bool = False) -> UserAccount | None:
        q = select(UserAccount).where(UserAccount.email == email.lower())
        if for_update:
            # Serialises concurrent sign-ins for one account so the failed-attempt
            # counter cannot be lost by parallel read-modify-write (lockout bypass).
            q = q.with_for_update()
        return self._db.execute(q).scalar_one_or_none()

    def by_id(self, user_id: int) -> UserAccount | None:
        return self._db.get(UserAccount, user_id)

    def add(self, user: UserAccount) -> UserAccount:
        self._db.add(user)
        self._db.flush()
        return user


class SessionRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def add(self, s: UserSession) -> UserSession:
        self._db.add(s)
        self._db.flush()
        return s

    def by_token_hash(self, token_hash: str) -> tuple[UserSession, UserAccount] | None:
        row = self._db.execute(
            select(UserSession, UserAccount)
            .join(UserAccount, UserAccount.id == UserSession.user_id)
            .where(UserSession.token_hash == token_hash)
        ).first()
        return (row[0], row[1]) if row else None


class ActivationRepository:
    def __init__(self, db: Session) -> None:
        self._db = db

    def by_token_hash(self, token_hash: str) -> tuple[AccountActivation, UserAccount] | None:
        # Row locks serialise two parallel uses of one link: the second waits, then sees
        # ``used_at`` set and fails (single use holds under concurrency on PostgreSQL).
        row = self._db.execute(
            select(AccountActivation, UserAccount)
            .join(UserAccount, UserAccount.id == AccountActivation.user_id)
            .where(AccountActivation.token_hash == token_hash)
            .with_for_update()
        ).first()
        return (row[0], row[1]) if row else None

    def close_others(self, user_id: int, *, keep: int, now: datetime) -> None:
        rows = self._db.execute(
            select(AccountActivation).where(
                AccountActivation.user_id == user_id,
                AccountActivation.id != keep,
                AccountActivation.used_at.is_(None),
                AccountActivation.revoked_at.is_(None),
            )
        ).scalars()
        for r in rows:
            r.revoked_at = now
