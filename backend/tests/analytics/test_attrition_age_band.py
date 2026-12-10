"""Age band port (FR-ATTR-009): the audit input comes from real HR data, as a band only.

``SqlEmploymentHistory.age_bands`` is what the fairness audit reads. These tests run it on the
seeded fictional HR data and check the band rules: edges, the placeholder birth date a hire
from Module 2 starts with, and people who left earlier.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import select, update

from app.modules.core_hr.hris.adapters import SqlEmploymentHistory, age_band
from app.modules.core_hr.hris.domain import PLACEHOLDER_BIRTH_DATE
from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.ports import AGE_BANDS
from tests.conftest import Ctx

ON = date(2026, 12, 11)


@pytest.mark.parametrize(
    ("born", "band"),
    [
        (date(1996, 12, 12), AGE_BANDS[0]),  # turns 30 tomorrow: 29
        (date(1996, 12, 11), AGE_BANDS[1]),  # 30 today
        (date(1981, 12, 12), AGE_BANDS[1]),  # 44
        (date(1981, 12, 11), AGE_BANDS[2]),  # 45 today
        (date(2008, 1, 1), AGE_BANDS[0]),
        (date(1960, 6, 1), AGE_BANDS[2]),
        (date(1926, 12, 11), AGE_BANDS[2]),  # 100 is still plausible
    ],
)
def test_band_edges(born: date, band: str) -> None:
    assert age_band(born, ON) == band


@pytest.mark.parametrize(
    "born",
    [
        None,
        PLACEHOLDER_BIRTH_DATE,  # a hire from Module 2 until HR completes the file
        ON + timedelta(days=1),  # in the future
        date(1925, 12, 10),  # older than 100
    ],
)
def test_no_usable_birth_date_gives_no_band(born: date | None) -> None:
    assert age_band(born, ON) is None


def test_the_bands_are_the_three_the_audit_names() -> None:
    assert AGE_BANDS == ("Under 30", "30 to 44", "45 or older")


def test_the_port_returns_bands_from_real_hr_birth_dates(ctx: Ctx) -> None:
    with ctx.db() as db:
        bands = SqlEmploymentHistory(db).age_bands(as_of=ON)
        rows = db.execute(
            select(HrEmployee.id, HrEmployee.birth_date, HrEmployee.termination_date)
        ).all()
    assert rows and bands
    # Real, varied data: every band is used, and only the band leaves the port.
    assert set(bands.values()) == set(AGE_BANDS)
    for employee_id, born, left in rows:
        end = min(ON, left) if left else ON
        assert bands.get(employee_id) == age_band(born, end)


def test_a_placeholder_birth_date_is_left_out_not_guessed(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        victim = db.execute(select(HrEmployee.id).order_by(HrEmployee.id)).scalars().first()
        db.execute(
            update(HrEmployee)
            .where(HrEmployee.id == victim)
            .values(birth_date=PLACEHOLDER_BIRTH_DATE)
        )
    with ctx.db() as db:
        bands = SqlEmploymentHistory(db).age_bands(as_of=ON)
    assert victim not in bands and len(bands) >= 10


def test_someone_who_left_is_banded_on_the_last_day_at_work(ctx: Ctx) -> None:
    with ctx.db() as db, db.begin():
        person = db.execute(select(HrEmployee.id).order_by(HrEmployee.id)).scalars().first()
        # Born 44 years before the last day at work, and 46 before the audit date.
        db.execute(
            update(HrEmployee)
            .where(HrEmployee.id == person)
            .values(birth_date=date(1980, 1, 1), termination_date=date(2024, 6, 30))
        )
    with ctx.db() as db:
        bands = SqlEmploymentHistory(db).age_bands(as_of=ON)
    assert bands[person] == AGE_BANDS[1]  # 44 when they left, not 46 today
