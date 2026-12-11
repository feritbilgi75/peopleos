"""The seed command must know every table the application knows.

``python -m app.seed --reset`` deletes rows through ``Base.metadata``. A table whose model the
seed process never imports (it was ``hr_profile_change``) stays in the database and blocks
``DELETE FROM hr_employee`` with a foreign-key error. These tests start a fresh interpreter,
because the test process already imports every model and would hide the gap."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select

from app.core.db import build_engine, build_session_factory
from app.models_registry import metadata
from app.modules.core_hr.ess.models import HrProfileChange
from app.modules.core_hr.models import HrEmployee
from app.seed import seed_database

BACKEND = Path(__file__).resolve().parents[2]
PRINT_TABLES = "from app.core.db import Base; print(sorted(Base.metadata.tables))"


def _tables_after(imports: str) -> set[str]:
    out = subprocess.run(  # noqa: S603 - fixed argv, no user input
        [sys.executable, "-c", f"{imports}; {PRINT_TABLES}"],
        cwd=BACKEND,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return set(json.loads(out.replace("'", '"')))


def test_seed_process_has_the_same_tables_as_the_application() -> None:
    seed_tables = _tables_after("import app.seed")
    app_tables = _tables_after("import app.main, app.models_registry")
    assert seed_tables == app_tables, sorted(app_tables ^ seed_tables)
    assert "hr_profile_change" in seed_tables


def test_reset_cli_works_when_an_employee_has_a_profile_change(tmp_path: Path) -> None:
    url = f"sqlite+pysqlite:///{(tmp_path / 'seed.db').as_posix()}"
    engine = build_engine(url)
    metadata.create_all(engine)
    factory = build_session_factory(engine)
    seed_database(factory, employees=40)
    with factory() as db, db.begin():
        employee_id = db.scalars(select(HrEmployee.id).limit(1)).one()
        db.add(
            HrProfileChange(
                employee_id=employee_id,
                first_name="Ada",
                status="pending",
                requested_at=datetime.now(UTC),
            )
        )
    engine.dispose()

    result = subprocess.run(
        [sys.executable, "-m", "app.seed", "--employees", "40", "--reset", "--history"],
        cwd=BACKEND,
        env={**os.environ, "PEOPLEOS_DATABASE_URL": url},
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr[-1500:]

    engine = build_engine(url)
    with build_session_factory(engine)() as db:
        assert db.scalar(select(func.count()).select_from(HrProfileChange)) == 0
        # --history adds leavers' replacements, so only "seeded again" is asserted.
        assert (db.scalar(select(func.count()).select_from(HrEmployee)) or 0) >= 40
    engine.dispose()
