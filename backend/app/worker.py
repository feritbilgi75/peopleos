"""Background worker: relays the transactional outbox (``python -m app.worker``).

Same image and configuration as the API. Safe to run several copies: on PostgreSQL each
event is claimed with ``FOR UPDATE SKIP LOCKED`` and deliveries are idempotent.
"""

from __future__ import annotations

import logging
import signal
import time

from app.core.clock import SystemClock
from app.core.config import get_settings
from app.core.db import build_engine, build_session_factory
from app.core.logging import configure_logging
from app.platform.notifications.relay import OutboxRelay

log = logging.getLogger("peopleos.worker")


def main(poll_seconds: float = 1.0) -> None:  # pragma: no cover - process entry point
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    factory = build_session_factory(build_engine(settings.database_url, 4, 2))
    relay = OutboxRelay(factory, SystemClock())
    running = True

    def stop(*_: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("worker_started")
    while running:
        try:
            n = relay.run_once()
            if n:
                log.info("outbox_published", extra={"published": n})
        except Exception:  # keep the loop alive across database restarts
            log.exception("relay_iteration_failed")
            time.sleep(5)
        time.sleep(poll_seconds)
    log.info("worker_stopped")


if __name__ == "__main__":  # pragma: no cover
    main()
