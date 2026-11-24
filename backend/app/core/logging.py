"""Structured JSON logging with request-id correlation (QA-OBS-001).

Only allow-listed ``extra`` keys are emitted, so a careless ``extra={"password": ...}``
cannot leak secrets into logs (QA-PRIV-002).
"""

from __future__ import annotations

import json
import logging
import sys
from datetime import UTC, datetime

SAFE_EXTRA_KEYS = frozenset(
    {
        "request_id",
        "method",
        "path",
        "status",
        "duration_ms",
        "user_id",
        "event",
        "client_ip",
        "role",
        "outcome",
        "reason",
        "event_id",
        "attempts",
        "error",
        "published",
        "provider",
        "intent",
        "latency_ms",
    }
)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
        }
        for key in SAFE_EXTRA_KEYS:
            if key in record.__dict__:
                payload[key] = record.__dict__[key]
        if record.exc_info:
            payload["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO", as_json: bool = True) -> None:
    handler = logging.StreamHandler(sys.stdout)
    if as_json:
        handler.setFormatter(JsonFormatter())
    else:
        handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    root = logging.getLogger("peopleos")
    root.handlers[:] = [handler]
    root.setLevel(level)
    root.propagate = False
