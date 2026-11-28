"""One FTE rule for the organisation headcount and the HRIS employment spells."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import update

from app.modules.core_hr.hris import domain as hris_rules
from app.modules.core_hr.hris.adapters import SqlEmploymentHistory
from app.modules.core_hr.models import HrEmployee
from app.modules.core_hr.org import domain as org_rules
from app.modules.core_hr.org.adapters import SqlOrgDirectory
from tests.conftest import Ctx

AS_OF = date(2026, 11, 24)


def test_org_and_hris_share_one_pure_fte_function() -> None:
    assert org_rules.fte_of is hris_rules.fte_of
    assert hris_rules.fte_of("full_time") == Decimal("1")
    assert hris_rules.fte_of("part_time") == Decimal("0.5")
    assert hris_rules.fte_of("contractor") == Decimal("1")
    assert set(hris_rules.EMPLOYMENT_TYPES) == set(hris_rules.FTE)


@pytest.mark.parametrize("employment_type", hris_rules.EMPLOYMENT_TYPES)
def test_headcount_and_spells_count_each_person_the_same(ctx: Ctx, employment_type: str) -> None:
    """Everybody gets one type; both ports must then report the same FTE per person."""
    with ctx.db() as db:
        db.execute(update(HrEmployee).values(employment_type=employment_type))
        db.commit()
        spells = SqlEmploymentHistory(db).spells(start=AS_OF, end=AS_OF)
        active = [s for s in spells if s.termination_date is None]
        filled = sum((r.filled_fte for r in SqlOrgDirectory(db).headcount(AS_OF)), Decimal(0))
    assert active
    assert {s.fte for s in active} == {hris_rules.fte_of(employment_type)}
    assert filled == sum((s.fte for s in active), Decimal(0))
