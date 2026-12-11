"""Module 2 onboarding and offboarding: the access provisioning port (pure).

``AccessProvisioner`` asks an outside system (e-mail, VPN, badge, ...) to open or close a
person's access. Two adapters live in ``adapters.py``:

- ``recorded`` (default): calls nothing. The request is kept as a record and a person does
  the work by hand, as before.
- ``webhook``: posts a signed JSON request to the one URL the operator configured.

Both calls are idempotent: the same ``idempotency_key`` is sent on every attempt, so the
receiver can drop a repeat. A call never raises for a delivery problem; it returns a failed
``ProvisionResult`` with a short error code instead. The request holds ids and codes only:
no name, e-mail address or note.

States of one request (``ta_access_request.status``)::

    requested -> provisioned (grant done) | revoked (revoke done) | failed
    failed    -> requested   (automatic retry after a back-off, or HR presses retry)
    recorded                 (recorded mode: nothing was sent)
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Protocol


class AccessAction(StrEnum):
    GRANT = "grant"
    REVOKE = "revoke"


class ProvisionStatus(StrEnum):
    REQUESTED = "requested"
    PROVISIONED = "provisioned"
    REVOKED = "revoked"
    FAILED = "failed"
    RECORDED = "recorded"


@dataclass(frozen=True)
class AccessCommand:
    """What the outside system needs, and nothing more."""

    action: AccessAction
    idempotency_key: str
    employee_id: int
    system_key: str
    case_id: int | None
    effective_date: date | None


@dataclass(frozen=True)
class ProvisionResult:
    """``status`` is provisioned, revoked, failed or recorded. ``error`` is a short code
    (``http_500``, ``timeout``, ``connection_error``), never a message from the receiver."""

    status: ProvisionStatus
    error: str | None = None


class AccessProvisioner(Protocol):
    @property
    def mode(self) -> str:
        """``recorded`` or ``webhook``."""
        ...

    def grant(self, cmd: AccessCommand) -> ProvisionResult: ...

    def revoke(self, cmd: AccessCommand) -> ProvisionResult: ...


def done_status(action: AccessAction) -> ProvisionStatus:
    return ProvisionStatus.PROVISIONED if action is AccessAction.GRANT else ProvisionStatus.REVOKED


def retry_delay_seconds(attempts: int, base_seconds: int = 30) -> int:
    """Exponential back-off after the ``attempts``-th failure: 30 s, 60 s, 120 s, ..."""
    return base_seconds * 2 ** max(attempts - 1, 0)


def can_retry(status: str, mode: str) -> bool:
    """A webhook request that failed, or still waits, may be sent again by HR."""
    return mode == "webhook" and status in (ProvisionStatus.FAILED, ProvisionStatus.REQUESTED)
