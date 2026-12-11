"""Module 2 onboarding and offboarding: access provisioner adapters (infrastructure).

``RecordedProvisioner`` (default) calls nothing: the request stays a record and a person does
the work by hand. ``WebhookProvisioner`` posts one signed JSON request per grant or revoke to
the single URL from the operator's configuration (``PEOPLEOS_ACCESS_WEBHOOK_URL``). No URL
ever comes from a request, a database row or a user, so the server cannot be pointed at an
address of an attacker's choice (no SSRF). Redirects are not followed.

Signature: ``X-PeopleOS-Signature: sha256=<hex>``, HMAC-SHA256 with the shared secret over
``<timestamp>.<body>``; the timestamp goes in ``X-PeopleOS-Timestamp`` so a receiver can refuse
an old copy. The secret is read from the environment only. Neither the secret, the signature
nor the body is logged: a failure is logged with the request id and a short error code.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.request
from typing import Any

from app.core.clock import Clock
from app.core.config import Settings
from app.modules.talent.lifecycle.ports import (
    AccessCommand,
    AccessProvisioner,
    ProvisionResult,
    ProvisionStatus,
    done_status,
)

log = logging.getLogger("peopleos.access")

SIGNATURE_HEADER = "X-PeopleOS-Signature"
TIMESTAMP_HEADER = "X-PeopleOS-Timestamp"
EVENT_HEADER = "X-PeopleOS-Event"
IDEMPOTENCY_HEADER = "Idempotency-Key"
USER_AGENT = "PeopleOS-access-webhook/1"


class RecordedProvisioner:
    """Today's behaviour: nothing leaves PeopleOS. A person updates the task by hand."""

    mode = "recorded"

    def grant(self, cmd: AccessCommand) -> ProvisionResult:
        return ProvisionResult(ProvisionStatus.RECORDED)

    def revoke(self, cmd: AccessCommand) -> ProvisionResult:
        return ProvisionResult(ProvisionStatus.RECORDED)


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """A 3xx answer is a failure; the request never goes to a second address."""

    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def sign(secret: bytes, timestamp: str, body: bytes) -> str:
    mac = hmac.new(secret, timestamp.encode("ascii") + b"." + body, hashlib.sha256)
    return "sha256=" + mac.hexdigest()


def payload(cmd: AccessCommand, requested_at: str) -> dict[str, Any]:
    """The JSON body: ids and codes only. No name, e-mail address or note."""
    return {
        "event": f"access.{cmd.action.value}",
        "idempotency_key": cmd.idempotency_key,
        "employee_id": cmd.employee_id,
        "system": cmd.system_key,
        "case_id": cmd.case_id,
        "effective_date": cmd.effective_date.isoformat() if cmd.effective_date else None,
        "requested_at": requested_at,
    }


class WebhookProvisioner:
    mode = "webhook"

    def __init__(self, url: str, secret: str, clock: Clock, *, timeout: float = 5.0) -> None:
        if not url or not secret:
            raise ValueError("The access webhook needs a URL and a secret.")
        self._url = url
        self._secret = secret.encode("utf-8")
        self._clock = clock
        self._timeout = timeout
        self._opener = urllib.request.build_opener(_NoRedirect())

    def __repr__(self) -> str:  # never show the secret
        return "WebhookProvisioner(<configured>)"

    def grant(self, cmd: AccessCommand) -> ProvisionResult:
        return self._send(cmd)

    def revoke(self, cmd: AccessCommand) -> ProvisionResult:
        return self._send(cmd)

    def _send(self, cmd: AccessCommand) -> ProvisionResult:
        now = self._clock.now()
        body = json.dumps(payload(cmd, now.isoformat()), separators=(",", ":")).encode("utf-8")
        timestamp = str(int(now.timestamp()))
        req = urllib.request.Request(  # noqa: S310 - URL comes from operator configuration only
            self._url,
            data=body,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "User-Agent": USER_AGENT,
                EVENT_HEADER: f"access.{cmd.action.value}",
                IDEMPOTENCY_HEADER: cmd.idempotency_key,
                TIMESTAMP_HEADER: timestamp,
                SIGNATURE_HEADER: sign(self._secret, timestamp, body),
            },
        )
        error: str | None
        try:
            with self._opener.open(req, timeout=self._timeout) as resp:
                code = int(resp.status)
            error = None if 200 <= code < 300 else f"http_{code}"
        except urllib.error.HTTPError as exc:
            error = f"http_{exc.code}"
        except TimeoutError:
            error = "timeout"
        except (urllib.error.URLError, OSError) as exc:
            reason = getattr(exc, "reason", None)
            error = "timeout" if isinstance(reason, TimeoutError) else "connection_error"
        if error is None:
            return ProvisionResult(done_status(cmd.action))
        log.warning("access_webhook_failed", extra={"event": cmd.action.value, "error": error})
        return ProvisionResult(ProvisionStatus.FAILED, error)


def build_access_provisioner(settings: Settings, clock: Clock) -> AccessProvisioner:
    """The provisioner chosen by ``PEOPLEOS_ACCESS_PROVISIONER``. Settings already checked
    the URL (https, or localhost outside production) and the secret length."""
    if settings.access_provisioner == "webhook":
        assert settings.access_webhook_url and settings.access_webhook_secret
        return WebhookProvisioner(
            settings.access_webhook_url,
            settings.access_webhook_secret.get_secret_value(),
            clock,
            timeout=settings.access_webhook_timeout_seconds,
        )
    return RecordedProvisioner()
