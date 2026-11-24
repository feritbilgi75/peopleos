"""Audit domain: event vocabulary and canonical hashing (pure, no framework imports)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

GENESIS_HASH = "0" * 64


class AuditEventType(StrEnum):
    LOGIN_SUCCEEDED = "auth.login.succeeded"
    LOGIN_FAILED = "auth.login.failed"
    LOGIN_LOCKED = "auth.login.locked"
    LOGOUT = "auth.logout"
    ACCESS_DENIED = "access.denied"
    SENSITIVE_READ = "data.sensitive_read"


class AuditOutcome(StrEnum):
    SUCCESS = "success"
    FAILURE = "failure"
    DENIED = "denied"


@dataclass
class AuditRecord:
    occurred_at: datetime
    event_type: str
    outcome: str
    actor_user_id: int | None
    actor_label: str | None
    target: str | None
    request_id: str | None
    client_ip: str | None
    details: dict[str, Any] = field(default_factory=dict)
    prev_hash: str = GENESIS_HASH


def canonical_hash(rec: AuditRecord) -> str:
    """SHA-256 over a canonical JSON encoding that includes the previous hash."""
    payload = {
        "occurred_at": rec.occurred_at.isoformat(timespec="microseconds"),
        "event_type": rec.event_type,
        "outcome": rec.outcome,
        "actor_user_id": rec.actor_user_id,
        "actor_label": rec.actor_label,
        "target": rec.target,
        "request_id": rec.request_id,
        "client_ip": rec.client_ip,
        "details": rec.details,
        "prev_hash": rec.prev_hash,
    }
    encoded = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(encoded.encode("utf-8")).hexdigest()
