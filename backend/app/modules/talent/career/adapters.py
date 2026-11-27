"""SQL adapter for the CareerFacts port. Skeleton: WP-2e implements every method.

Wired in ``app/container.py``. Nothing calls it until WP-2e lands.
Counts only: successor names never leave Module 2.
"""

from __future__ import annotations

from datetime import date

from sqlalchemy.orm import Session

from app.modules.talent.ports import MovementDTO, SuccessionCoverageDTO

_TODO = "Not built yet: WP-2e (MODULE2_PLAN.md section 3.5)"


class SqlCareerFacts:
    def __init__(self, db: Session) -> None:
        self._db = db

    def movements(self, *, since: date, until: date) -> list[MovementDTO]:
        raise NotImplementedError(_TODO)

    def succession_coverage(self) -> list[SuccessionCoverageDTO]:
        raise NotImplementedError(_TODO)
