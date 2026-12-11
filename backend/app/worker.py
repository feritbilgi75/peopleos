"""Background worker (``python -m app.worker``).

Same image and configuration as the API. Safe to run several copies: on PostgreSQL each
outbox event is claimed with ``FOR UPDATE SKIP LOCKED`` and deliveries are idempotent.

Besides relaying the outbox, the worker runs five scheduled jobs from Module 2:
certification expiry reminders, overdue joiner/leaver task reminders, the internal mobility
sync, sending due access requests (webhook mode; a no-op in the default recorded mode) and
deleting files of completed joiner/leaver cases after the retention period. Each job is
idempotent (it marks or removes what it already handled), so a repeated run sends nothing
twice. A failing job is logged by name and error type only (no personal data) and never
stops the loop or the other jobs.
"""

from __future__ import annotations

import logging
import os
import signal
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy.orm import Session, sessionmaker

from app.container import Ports
from app.core.clock import Clock, SystemClock
from app.core.config import Settings, get_settings
from app.core.db import build_engine, build_session_factory
from app.core.logging import configure_logging
from app.modules.talent.career.repository import CareerRepository
from app.modules.talent.career.service import CareerService
from app.modules.talent.learning.repository import LearningRepository
from app.modules.talent.learning.service import certification_expiry_scan
from app.modules.talent.lifecycle.adapters import build_access_provisioner
from app.modules.talent.lifecycle.ports import AccessProvisioner
from app.modules.talent.lifecycle.repository import LifecycleRepository
from app.modules.talent.lifecycle.service import LifecycleService
from app.platform.audit.service import AuditService, RequestMeta
from app.platform.identity.accounts import AccountDirectory
from app.platform.identity.permissions import Principal, Role
from app.platform.notifications.relay import OutboxRelay
from app.platform.notifications.service import EventPublisher

log = logging.getLogger("peopleos.worker")

INTERVAL_ENV = "PEOPLEOS_JOBS_INTERVAL_SECONDS"  # one interval for every job (optional)
DAILY = timedelta(days=1)
HOURLY = timedelta(hours=1)
# Access requests back off from 30 s; checking each minute keeps retries close to schedule.
ACCESS_EVERY = timedelta(minutes=1)
RETRY_AFTER = timedelta(minutes=15)  # a failed job tries again sooner than its interval
MAX_SYNC_PASSES = 20  # the career scan handles 200 stage changes per pass

# The worker has no signed-in user. Audit rows still need an actor.
SYSTEM_ACTOR = Principal(
    user_id=0,
    email="system@worker",
    display_name="Worker",
    role=Role.SYSTEM_ADMIN,
    employee_id=None,
    session_id=0,
)

JobBody = Callable[[Session], dict[str, int]]


@dataclass
class ScheduledJob:
    """A named job that runs at most once per ``interval`` (first run at start-up)."""

    name: str
    interval: timedelta
    body: JobBody
    next_run: datetime | None = None


class JobRunner:
    """Runs due jobs, each in its own transaction. One failure does not affect the rest."""

    def __init__(
        self,
        session_factory: sessionmaker[Session],
        clock: Clock,
        jobs: Sequence[ScheduledJob],
        *,
        retry_after: timedelta = RETRY_AFTER,
    ) -> None:
        self._factory = session_factory
        self._clock = clock
        self._jobs = list(jobs)
        self._retry_after = retry_after

    def run_due(self) -> dict[str, dict[str, int] | None]:
        """Run every job that is due. A failed job maps to ``None``."""
        results: dict[str, dict[str, int] | None] = {}
        for job in self._jobs:
            now = self._clock.now()
            if job.next_run is not None and now < job.next_run:
                continue
            try:
                with self._factory() as db, db.begin():
                    counts = job.body(db)
            except Exception as exc:  # one job must not stop the others
                job.next_run = now + min(job.interval, self._retry_after)
                results[job.name] = None
                # Type only: messages of database errors can carry row values.
                log.error("job_failed", extra={"event": job.name, "error": type(exc).__name__})
                continue
            job.next_run = now + job.interval
            results[job.name] = counts
            log.info("job_done job=%s %s", job.name, _summary(counts))
        return results


def _summary(counts: dict[str, int]) -> str:
    return " ".join(f"{k}={v}" for k, v in sorted(counts.items()))


def certification_job(ports: Ports, clock: Clock) -> JobBody:
    def run(db: Session) -> dict[str, int]:
        repo = LearningRepository(db)
        types = {t.key: t.name for t in repo.cert_types()}
        result = certification_expiry_scan(
            repo, AccountDirectory(db), EventPublisher(db, clock), types, clock.now()
        )
        return {"checked": result.checked, "reminders": result.reminders}

    return run


def _lifecycle(
    ports: Ports,
    clock: Clock,
    db: Session,
    provisioner: AccessProvisioner | None = None,
    max_attempts: int = 5,
) -> LifecycleService:
    return LifecycleService(
        LifecycleRepository(db),
        ports.core_hr(db),
        ports.employee_lifecycle(db),
        AccountDirectory(db),
        EventPublisher(db, clock),
        AuditService(db, clock),
        clock,
        RequestMeta(request_id="worker"),
        provisioner=provisioner,
        max_attempts=max_attempts,
    )


def lifecycle_overdue_job(ports: Ports, clock: Clock) -> JobBody:
    def run(db: Session) -> dict[str, int]:
        result = _lifecycle(ports, clock, db).notify_overdue(SYSTEM_ACTOR)
        return {"tasks": result.tasks, "notified": result.notified_people}

    return run


def lifecycle_access_job(ports: Ports, clock: Clock, settings: Settings) -> JobBody:
    """Send due webhook access requests (revokes on the last day, retries after a failure).
    In recorded mode nothing is ever due, so the job sends nothing."""
    provisioner = build_access_provisioner(settings, clock)

    def run(db: Session) -> dict[str, int]:
        svc = _lifecycle(ports, clock, db, provisioner, settings.access_webhook_max_attempts)
        return {"sent": svc.deliver_due()}

    return run


def lifecycle_file_retention_job(ports: Ports, clock: Clock, settings: Settings) -> JobBody:
    def run(db: Session) -> dict[str, int]:
        svc = _lifecycle(ports, clock, db)
        return {"expired": svc.expire_files(SYSTEM_ACTOR, settings.lifecycle_file_retention_days)}

    return run


def career_sync_job(ports: Ports, clock: Clock) -> JobBody:
    def run(db: Session) -> dict[str, int]:
        svc = CareerService(
            CareerRepository(db),
            ports.core_hr(db),
            ports.org(db),
            ports.workforce_facts(db),
            ports.skills(db),
            ports.performance_facts(db),
            ports.learning_facts(db),
            AccountDirectory(db),
            AuditService(db, clock),
            EventPublisher(db, clock),
            clock,
            RequestMeta(request_id="worker"),
        )
        totals = {"handled": 0, "applicant": 0, "manager": 0, "moves": 0}
        for _ in range(MAX_SYNC_PASSES):
            r = svc.scan()
            totals["handled"] += r.handled
            totals["applicant"] += r.applicant_notices
            totals["manager"] += r.manager_notices
            totals["moves"] += r.moves
            if r.handled == 0:
                break
        return totals

    return run


def build_jobs(
    ports: Ports,
    clock: Clock,
    *,
    interval: timedelta | None = None,
    settings: Settings | None = None,
) -> list[ScheduledJob]:
    """The scheduled jobs. ``interval`` overrides the default period of every job."""
    settings = settings or get_settings()
    return [
        ScheduledJob("certification_expiry", interval or DAILY, certification_job(ports, clock)),
        ScheduledJob("lifecycle_overdue", interval or DAILY, lifecycle_overdue_job(ports, clock)),
        ScheduledJob("career_sync", interval or HOURLY, career_sync_job(ports, clock)),
        ScheduledJob(
            "lifecycle_access",
            interval or ACCESS_EVERY,
            lifecycle_access_job(ports, clock, settings),
        ),
        ScheduledJob(
            "lifecycle_file_retention",
            interval or DAILY,
            lifecycle_file_retention_job(ports, clock, settings),
        ),
    ]


def interval_from_env() -> timedelta | None:
    raw = os.environ.get(INTERVAL_ENV)
    if not raw:
        return None
    seconds = int(raw)
    if seconds < 1:
        raise SystemExit(f"{INTERVAL_ENV} must be a positive number of seconds.")
    return timedelta(seconds=seconds)


def main(poll_seconds: float = 1.0) -> None:  # pragma: no cover - process entry point
    settings = get_settings()
    configure_logging(settings.log_level, settings.log_json)
    factory = build_session_factory(build_engine(settings.database_url, 4, 2))
    clock = SystemClock()
    relay = OutboxRelay(factory, clock)
    jobs = JobRunner(
        factory, clock, build_jobs(Ports(), clock, interval=interval_from_env(), settings=settings)
    )
    running = True

    def stop(*_: object) -> None:
        nonlocal running
        running = False

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("worker_started")
    while running:
        try:
            jobs.run_due()  # never raises: failures are logged per job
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
