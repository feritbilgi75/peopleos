"""Structured, sanitised error responses.

Every error body has the shape ``{"error": {"code", "message", "request_id"}}``.
Unhandled exceptions are logged with the request id and returned as a generic 500
so stack traces, SQL and internal identifiers never reach the client (QA-SEC-008).
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.exceptions import AppError

log = logging.getLogger("peopleos.errors")


def _body(request: Request, code: str, message: str, details: object | None = None) -> dict:
    err: dict = {
        "code": code,
        "message": message,
        "request_id": getattr(request.state, "request_id", None),
    }
    if details is not None:
        err["details"] = details
    return {"error": err}


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        field = getattr(exc, "field", None)
        details = {"field": field} if isinstance(field, str) else None
        return JSONResponse(
            _body(request, exc.code, exc.message, details), status_code=exc.status_code
        )

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return JSONResponse(_body(request, code, message), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError) -> JSONResponse:
        # Echo locations and messages only, never the submitted input (may contain passwords).
        details = [
            {"loc": [str(p) for p in e.get("loc", ())], "msg": e.get("msg", "")}
            for e in exc.errors()
        ]
        return JSONResponse(
            _body(request, "validation_error", "The request is invalid.", details),
            status_code=422,
        )

    # PoolTimeout: every pooled connection stayed busy for pool_timeout seconds (ADR-009).
    # Same answer as a refused connection: 503, logged as database_unavailable.
    @app.exception_handler(PoolTimeout)
    @app.exception_handler(OperationalError)
    async def _db_down(request: Request, exc: OperationalError | PoolTimeout) -> JSONResponse:
        log.error("database_unavailable", extra={"request_id": request.state.request_id})
        return JSONResponse(
            _body(request, "service_unavailable", "The service is temporarily unavailable."),
            status_code=503,
        )

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", extra={"request_id": request.state.request_id})
        return JSONResponse(
            _body(request, "internal_error", "An unexpected error occurred."), status_code=500
        )
