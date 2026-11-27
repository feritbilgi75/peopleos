"""In-module hook between recruiting (WP-2a) and lifecycle (WP-2b). Pure.

WP-2a calls ``HireListener.on_hired`` when a hire decision is final.
WP-2b implements it to open the onboarding case and swaps it in ``Ports.hire_listener``.
Until then ``NoopHireListener`` is wired, so a hire decision works without lifecycle.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol


class HireListener(Protocol):
    def on_hired(self, application_id: int, start_date: date) -> None: ...


class NoopHireListener:
    """Default listener: does nothing. The optional argument lets it be built from a DB
    session like every other entry in ``Ports``; it ignores the session."""

    def __init__(self, _db: object = None) -> None:
        pass

    def on_hired(self, application_id: int, start_date: date) -> None:
        return None
