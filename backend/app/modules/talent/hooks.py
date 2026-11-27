"""In-module hook between recruiting (WP-2a) and lifecycle (WP-2b). Pure.

WP-2a calls ``HireListener.on_hired`` when a hire decision is final.
WP-2b implements it to open the onboarding case.
"""

from __future__ import annotations

from datetime import date
from typing import Protocol


class HireListener(Protocol):
    def on_hired(self, application_id: int, start_date: date) -> None: ...
