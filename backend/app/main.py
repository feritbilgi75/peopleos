"""Application factory."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import api_v1
from app.container import build_container
from app.core.clock import Clock
from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestContextMiddleware
from app.platform.system_api import health_router


def create_app(settings: Settings | None = None, clock: Clock | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level, settings.log_json)
    container = build_container(settings, clock)

    app = FastAPI(
        title="PeopleOS API",
        version="0.1.0",
        description="PeopleOS HRM platform — CS411 Project #2 prototype.",
        docs_url="/api/docs" if settings.environment != "production" else None,
        openapi_url="/api/openapi.json" if settings.environment != "production" else None,
        redoc_url=None,
    )
    app.state.container = container
    install_error_handlers(app)
    app.add_middleware(RequestContextMiddleware, metrics=container.metrics)
    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
            allow_headers=["Content-Type", settings.csrf_header_name, "X-Request-ID"],
        )
    app.include_router(health_router)
    app.include_router(api_v1)
    return app


def app_factory() -> FastAPI:  # pragma: no cover - uvicorn --factory entry point
    return create_app()
