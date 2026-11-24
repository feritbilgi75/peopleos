"""HTTP middleware: request id, access log, latency metrics, security headers."""

from __future__ import annotations

import logging
import re
import time
import uuid

from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import ASGIApp

from app.core.metrics import RequestMetrics

log = logging.getLogger("peopleos.http")
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9\-]{8,64}$")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    # API responses are JSON; nothing should ever be rendered or framed from them.
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Cache-Control": "no-store",
}


def route_template(request: Request) -> str:
    """Path with parameter values replaced by their names (``/employees/{employee_id}``).

    Used for metrics and logs so identifiers (employee ids, tokens in paths) never become
    metric labels or log content, and cardinality stays bounded.
    """
    if request.scope.get("route") is None:
        return "unmatched"
    params = {str(v): k for k, v in request.scope.get("path_params", {}).items()}
    parts = [f"{{{params[p]}}}" if p in params else p for p in request.url.path.split("/")]
    return "/".join(parts)


class RequestContextMiddleware(BaseHTTPMiddleware):
    def __init__(self, app: ASGIApp, metrics: RequestMetrics) -> None:
        super().__init__(app)
        self.metrics = metrics

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        incoming = request.headers.get("X-Request-ID", "")
        request_id = incoming if _REQUEST_ID_RE.match(incoming) else uuid.uuid4().hex
        request.state.request_id = request_id
        started = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            # Handled here (not only by the outer ServerErrorMiddleware) so a 500 still
            # gets security headers, the request id, an access-log line and a metric.
            log.exception("unhandled_error", extra={"request_id": request_id})
            response = JSONResponse(
                {
                    "error": {
                        "code": "internal_error",
                        "message": "An unexpected error occurred.",
                        "request_id": request_id,
                    }
                },
                status_code=500,
            )
        duration_ms = (time.perf_counter() - started) * 1000

        template = route_template(request)
        route_key = f"{request.method} {template}"
        self.metrics.observe(route_key, response.status_code, duration_ms)

        response.headers["X-Request-ID"] = request_id
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        log.info(
            "request",
            extra={
                "request_id": request_id,
                "method": request.method,
                "path": template,
                "status": response.status_code,
                "duration_ms": round(duration_ms, 2),
                "user_id": getattr(request.state, "user_id", None),
            },
        )
        return response
