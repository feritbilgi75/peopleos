"""Password hashing with scrypt (adapted from Project #1, QA-SEC-004).

Format: ``scrypt$<n>$<r>$<p>$<salt b64>$<hash b64>`` so the cost can be raised later
and old hashes still verify and are flagged for rehash.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os

# Password rule for a password a person sets themselves (account activation). Length is the
# main defence (NIST SP 800-63B); the other two checks stop the most obvious weak choices.
PASSWORD_MIN = 12
PASSWORD_MAX = 128
PASSWORD_MIN_DISTINCT = 5
# Stored in place of a hash while an account has no password of its own (invited, or reopened
# and waiting for a new activation). It has no "$" fields, so ``verify`` always fails on it.
UNUSABLE_PASSWORD = "!"  # noqa: S105 - a marker that matches no password, not a secret


def password_problem(password: str, *, email: str | None = None) -> str | None:
    """Why ``password`` may not be used, or ``None`` when it may."""
    if len(password) < PASSWORD_MIN or len(password) > PASSWORD_MAX:
        return f"Use {PASSWORD_MIN} to {PASSWORD_MAX} characters."
    if not password.strip() or len(set(password)) < PASSWORD_MIN_DISTINCT:
        return f"Use at least {PASSWORD_MIN_DISTINCT} different characters."
    if email:
        local = email.split("@", 1)[0].lower()
        if len(local) >= 3 and local in password.lower():
            return "Do not use your e-mail address in the password."
    return None


class PasswordHasher:
    def __init__(self, n: int = 2**14, r: int = 8, p: int = 1, dklen: int = 64) -> None:
        self.n, self.r, self.p, self.dklen = n, r, p, dklen
        # Verified when the account does not exist so response time does not reveal
        # which e-mail addresses are registered.
        self._dummy_hash = self.hash("peopleos-timing-equaliser")

    def hash(self, password: str) -> str:
        salt = os.urandom(16)
        digest = self._derive(password, salt, self.n, self.r, self.p, self.dklen)
        return "scrypt${}${}${}${}${}".format(
            self.n,
            self.r,
            self.p,
            base64.b64encode(salt).decode("ascii"),
            base64.b64encode(digest).decode("ascii"),
        )

    def verify(self, password: str, stored: str) -> bool:
        try:
            scheme, n, r, p, salt_b64, hash_b64 = stored.split("$")
            if scheme != "scrypt":
                return False
            salt = base64.b64decode(salt_b64)
            expected = base64.b64decode(hash_b64)
            actual = self._derive(password, salt, int(n), int(r), int(p), len(expected))
        except (ValueError, TypeError):
            return False
        return hmac.compare_digest(actual, expected)

    def verify_dummy(self, password: str) -> None:
        self.verify(password, self._dummy_hash)

    def needs_rehash(self, stored: str) -> bool:
        try:
            scheme, n, r, p, _, _ = stored.split("$")
        except ValueError:
            return True
        return scheme != "scrypt" or (int(n), int(r), int(p)) != (self.n, self.r, self.p)

    @staticmethod
    def _derive(password: str, salt: bytes, n: int, r: int, p: int, dklen: int) -> bytes:
        return hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=n,
            r=r,
            p=p,
            dklen=dklen,
            maxmem=128 * r * (n + p + 2) + 1024 * 1024,
        )
