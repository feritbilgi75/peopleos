"""Module 3 attrition prediction: group fairness check (pure, standard library only).

A read-only report on how the model's scores fall across groups. It compares, per group,
the share of people the model flags (selection rate) and the share of real leavers it
catches (recall).

Groups come from non-protected data: the department and a tenure band. Those are the
main check. A second, separate block, the protected-group audit, repeats the same two numbers
by age band. That is the only place a protected attribute is read. The reason is plain:
a gap between age groups cannot be measured without knowing the age group. The attribute is
used for this report alone. It is never a model feature (``features.guard_features`` rejects
it at import and before each training) and it never enters a score. Gender is not in the
HR data, so it is not audited. Tenure can still relate to age; the model card says so.

Rules kept here:

- A group with fewer than ``min_group_size`` different people is suppressed: no numbers
  at all. A person can appear in several snapshot rows, so people are counted, not rows.
  Recall also needs that many different real leavers in the group, or it is left out.
- When the highest and lowest rate of a dimension differ by more than ``max_gap``, the
  dimension is marked ``review_needed``. That is a warning for a human. Nothing acts on it.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, field

MIN_GROUP_SIZE = 5
MAX_GAP = 0.20  # absolute difference between the highest and the lowest group rate

# (label, upper bound in months, exclusive). The last band has no bound.
TENURE_BANDS: tuple[tuple[str, int | None], ...] = (
    ("Under 1 year", 12),
    ("1 to under 3 years", 36),
    ("3 to under 5 years", 60),
    ("5 years or more", None),
)


def tenure_band(months: float | None) -> str | None:
    """The band label for a tenure in months, ``None`` when tenure is unknown."""
    if months is None:
        return None
    for label, upper in TENURE_BANDS:
        if upper is None or months < upper:
            return label
    return None  # unreachable: the last band is open


@dataclass(frozen=True)
class Case:
    """One scored test row: its group on one dimension, the model score, the real label."""

    group: str
    score: float
    label: int
    person: int  # employee id: the same person in several snapshots counts once for size


@dataclass(frozen=True)
class GroupStat:
    label: str
    n: int | None  # different people; None when suppressed
    rows: int | None  # person-snapshot rows behind the rates
    leavers: int | None  # different people who really left (label 1)
    selection_rate: float | None
    recall: float | None  # None when the group has too few different real leavers
    suppressed: bool


@dataclass(frozen=True)
class DimensionReport:
    key: str
    label: str
    groups: list[GroupStat]
    selection_gap: float | None  # highest minus lowest, shown groups only
    recall_gap: float | None
    review_needed: bool
    left_out_people: int = 0  # different people with no usable value, not in any group


@dataclass(frozen=True)
class FairnessReport:
    rows: int  # scored test rows behind the numbers
    threshold: float
    min_group_size: int
    max_gap: float
    dimensions: list[DimensionReport]
    review_needed: bool
    audit: list[DimensionReport] = field(default_factory=list)  # protected-group audit


def _gap(values: Sequence[float]) -> float | None:
    return round(max(values) - min(values), 4) if len(values) >= 2 else None


def dimension_report(
    key: str,
    label: str,
    cases: Sequence[Case],
    threshold: float,
    *,
    order: Sequence[str] = (),
    min_group_size: int = MIN_GROUP_SIZE,
    max_gap: float = MAX_GAP,
    left_out_people: int = 0,
) -> DimensionReport:
    """Selection rate and recall per group of one dimension.

    ``order`` lists the group labels to show first, in that order; other groups follow
    alphabetically.
    """
    by_group: dict[str, list[Case]] = defaultdict(list)
    for c in cases:
        by_group[c.group].append(c)
    names = [g for g in order if g in by_group] + sorted(g for g in by_group if g not in order)
    stats: list[GroupStat] = []
    for name in names:
        items = by_group[name]
        people = len({c.person for c in items})
        if people < min_group_size:
            stats.append(GroupStat(name, None, None, None, None, None, True))
            continue
        flagged = [c for c in items if c.score >= threshold]
        positives = [c for c in items if c.label == 1]
        leavers = len({c.person for c in positives})
        caught = sum(1 for c in positives if c.score >= threshold)
        recall = round(caught / len(positives), 4) if leavers >= min_group_size else None
        stats.append(
            GroupStat(
                name,
                people,
                len(items),
                leavers,
                round(len(flagged) / len(items), 4),
                recall,
                False,
            )
        )
    sel_gap = _gap([g.selection_rate for g in stats if g.selection_rate is not None])
    rec_gap = _gap([g.recall for g in stats if g.recall is not None])
    needed = any(v is not None and v > max_gap for v in (sel_gap, rec_gap))
    return DimensionReport(key, label, stats, sel_gap, rec_gap, needed, left_out_people)


def fairness_report(
    dimensions: Sequence[tuple[str, str, Sequence[Case], Sequence[str]]],
    threshold: float,
    *,
    min_group_size: int = MIN_GROUP_SIZE,
    max_gap: float = MAX_GAP,
    audit: Sequence[tuple[str, str, Sequence[Case], Sequence[str], int]] = (),
) -> FairnessReport:
    """``dimensions`` holds ``(key, label, cases, display order)`` per grouping.

    ``audit`` holds ``(key, label, cases, display order, people left out)`` per protected
    attribute. It follows the same rules, but its warning does not feed ``review_needed``
    of the main check; each audited dimension carries its own.
    """
    reports = [
        dimension_report(
            key,
            label,
            cases,
            threshold,
            order=order,
            min_group_size=min_group_size,
            max_gap=max_gap,
        )
        for key, label, cases, order in dimensions
    ]
    audited = [
        dimension_report(
            key,
            label,
            cases,
            threshold,
            order=order,
            min_group_size=min_group_size,
            max_gap=max_gap,
            left_out_people=left_out,
        )
        for key, label, cases, order, left_out in audit
    ]
    rows = max((len(cases) for _, _, cases, _ in dimensions), default=0)
    return FairnessReport(
        rows,
        threshold,
        min_group_size,
        max_gap,
        reports,
        any(r.review_needed for r in reports),
        audited,
    )
