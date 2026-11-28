"""In-module hook between recruiting (WP-2a) and lifecycle (WP-2b). Pure.

Recruiting calls ``HireListener.on_hired`` when a hire decision is final. The container wires
``LifecycleHireListener``, which opens the onboarding case (``lifecycle/listener.py``).
``NoopHireListener`` stays for tests and for builds without the lifecycle slice.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Protocol


class HireListener(Protocol):
    def on_hired(self, application_id: int, start_date: date) -> None: ...


class NoopHireListener:
    """Does nothing. The optional argument lets it be built from a DB session like every
    other entry in ``Ports``; it ignores the session."""

    def __init__(self, _db: object = None) -> None:
        pass

    def on_hired(self, application_id: int, start_date: date) -> None:
        return None


class LifecycleHireListener:
    """Opens the draft onboarding case for a hired application. Built from a DB session.

    The import sits inside the method so this file stays free of database code. Calling it
    twice for the same application opens one case.
    """

    def __init__(self, db: Any) -> None:
        self._db = db

    def on_hired(self, application_id: int, start_date: date) -> None:
        from app.modules.talent.lifecycle.listener import open_onboarding

        open_onboarding(self._db, application_id, start_date)
