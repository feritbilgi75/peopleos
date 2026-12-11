"""Module 3 shared domain (pure): month helpers, small-group suppression, protected attributes.

Small-group rule (ADR-004, MODULE3_PLAN.md section 2.4): any aggregate cell built from
fewer than ``k`` people is hidden. In a breakdown that also shows a total, hiding one
cell is not enough, because ``total - sum(visible cells)`` gives it back. So more cells
are hidden until the hidden part covers at least ``k`` people (complementary suppression).

The same idea protects Module 4 survey results. That code is not imported here: module
boundaries forbid importing Module 4 domain code, so this file has its own functions.
"""

from __future__ import annotations

import calendar
from collections.abc import Hashable, Mapping
from datetime import date, timedelta

# --- Audit event names (Module 3) ---------------------------------------------------------

ANALYTICS_COST_VIEWED = "analytics.cost_viewed"
ANALYTICS_SNAPSHOT_CREATED = "analytics.snapshot_created"
ANALYTICS_OUTPUT_ENTERED = "analytics.output_entered"
ANALYTICS_OUTPUT_CORRECTED = "analytics.output_corrected"
ANALYTICS_OUTPUT_DELETED = "analytics.output_deleted"

# --- Data label ---------------------------------------------------------------------------

SYNTHETIC = "synthetic"

# --- Protected attributes -----------------------------------------------------------------
# Never used by any analytics model, score or breakdown. The list in
# experience/decision/scoring.py, plus the extra items of MODULE3_PLAN.md section 3.3.
# Kept here because Module 3 may not import Module 4 domain code.

PROTECTED_ATTRIBUTES = frozenset(
    {
        "age",
        "birth_date",
        "gender",
        "sex",
        "nationality",
        "ethnicity",
        "religion",
        "marital_status",
        "pregnancy",
        "disability",
        "health",
        "home_city",
        "phone",
        "photo",
        "family",
        "survey_answers",
    }
)


# --- Months -------------------------------------------------------------------------------


def month_start(d: date) -> date:
    return d.replace(day=1)


def month_end(d: date) -> date:
    return d.replace(day=calendar.monthrange(d.year, d.month)[1])


def add_months(d: date, n: int) -> date:
    """First day of the month ``n`` months after the month of ``d`` (``n`` may be negative)."""
    index = d.year * 12 + (d.month - 1) + n
    return date(index // 12, index % 12 + 1, 1)


def months_between(a: date, b: date) -> int:
    """Whole calendar months from the month of ``a`` to the month of ``b``."""
    return (b.year - a.year) * 12 + (b.month - a.month)


def parse_month(text: str) -> date:
    """``YYYY-MM`` to the first day of that month. Raises ``ValueError`` on bad input."""
    parts = text.split("-")
    if len(parts) != 2 or len(parts[0]) != 4 or len(parts[1]) != 2:
        raise ValueError("month must look like YYYY-MM")
    return date(int(parts[0]), int(parts[1]), 1)


def format_month(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def working_days(start: date, end: date) -> int:
    """Monday to Friday days in ``[start, end]``, both ends included. Public holidays are
    not modelled (stated in the indicator text)."""
    if end < start:
        return 0
    days = (end - start).days + 1
    full_weeks, rest = divmod(days, 7)
    count = full_weeks * 5
    for i in range(rest):
        if (start + timedelta(days=full_weeks * 7 + i)).weekday() < 5:
            count += 1
    return count


# --- Small-group suppression --------------------------------------------------------------


def visible(n: int, k: int) -> bool:
    """A value built from ``n`` people may be shown only when ``n >= k``."""
    return n >= k


def suppress_cells[K: Hashable](
    cells: Mapping[K, int], k: int, *, total_shown: bool
) -> tuple[set[K], bool]:
    """Cells to hide in one breakdown, and whether the total may still be shown.

    ``cells`` maps each cell to the number of people behind it. Cells with
    ``0 < n < k`` are hidden first. If a total is shown and the hidden cells together
    cover fewer than ``k`` people, the smallest visible cells are hidden as well, one by
    one, until the hidden part covers at least ``k`` people. Then
    ``total - sum(visible)`` describes a group of at least ``k`` people. If no cell is
    left to add (for example a single small cell), the total must be hidden too: the
    second value is then ``False``.

    Empty cells (``n == 0``) hold no person and are not hidden; they never help to
    re-identify anyone.
    """
    hidden = {key for key, n in cells.items() if 0 < n < k}
    if not total_shown or not hidden:
        return hidden, total_shown
    hidden_people = sum(cells[key] for key in hidden)
    candidates = sorted(
        (key for key, n in cells.items() if key not in hidden and n > 0),
        key=lambda key: (cells[key], str(key)),
    )
    for key in candidates:
        if hidden_people >= k:
            break
        hidden.add(key)
        hidden_people += cells[key]
    return hidden, hidden_people >= k
