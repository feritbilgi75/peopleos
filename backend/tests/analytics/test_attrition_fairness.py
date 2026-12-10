"""Attrition group fairness check: the pure report and the model detail API.

The report compares selection rate and recall per department and tenure band. Small groups
are hidden, a big gap only raises a warning, and no protected data is read.
"""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.modules.analytics.attrition.fairness import (
    MAX_GAP,
    MIN_GROUP_SIZE,
    TENURE_BANDS,
    dimension_report,
    fairness_report,
    tenure_band,
)
from app.modules.analytics.attrition.fairness import (
    Case as _Case,
)
from app.modules.analytics.attrition.features import FEATURES
from app.modules.core_hr.ports import AGE_BANDS
from tests.analytics.fakes import FakePorts
from tests.analytics.test_attrition_api import API, _events, fp  # noqa: F401 - fixture
from tests.conftest import Ctx

THRESHOLD = 0.5
_people = itertools.count(1)


def Case(group: str, score: float, label: int, person: int | None = None) -> _Case:
    """A test row; each one is a new person unless ``person`` says otherwise."""
    return _Case(group, score, label, next(_people) if person is None else person)


def _cases(group: str, flagged: int, not_flagged: int, leavers_flagged: int = 0) -> list[Case]:
    """``flagged`` people at or above the threshold, ``not_flagged`` below it. The first
    ``leavers_flagged`` flagged people are real leavers."""
    out = [Case(group, 0.9, 1 if i < leavers_flagged else 0) for i in range(flagged)]
    out += [Case(group, 0.1, 0) for _ in range(not_flagged)]
    return out


# --- Pure report ----------------------------------------------------------------------


def test_selection_rate_and_recall_per_group() -> None:
    cases = [
        *[Case("A", 0.9, 1) for _ in range(6)],  # 6 leavers caught
        *[Case("A", 0.1, 1) for _ in range(2)],  # 2 leavers missed
        *[Case("A", 0.9, 0) for _ in range(2)],  # 2 stayers flagged
        *[Case("A", 0.1, 0) for _ in range(10)],
    ]
    (a,) = dimension_report("d", "D", cases, THRESHOLD).groups
    assert (a.n, a.rows, a.leavers) == (20, 20, 8)
    assert a.selection_rate == pytest.approx(8 / 20)  # 6 + 2 flagged
    assert a.recall == pytest.approx(6 / 8)
    assert not a.suppressed


def test_one_person_in_many_snapshots_counts_once_for_group_size() -> None:
    # 20 rows but only 4 different people: hidden, however many snapshots they fill.
    cases = [Case("A", 0.9, 0, person=i % 4) for i in range(20)]
    (g,) = dimension_report("d", "D", cases, THRESHOLD).groups
    assert g.suppressed and g.n is None and g.rows is None
    five = [Case("A", 0.9, 0, person=i % 5) for i in range(20)]
    (g,) = dimension_report("d", "D", five, THRESHOLD).groups
    assert not g.suppressed and (g.n, g.rows) == (5, 20)


def test_recall_needs_five_different_leavers_not_five_rows() -> None:
    cases = [Case("A", 0.9, 1, person=i % 4) for i in range(12)] + [
        Case("A", 0.1, 0) for _ in range(10)
    ]
    (g,) = dimension_report("d", "D", cases, THRESHOLD).groups
    assert g.leavers == 4 and g.recall is None


def test_threshold_is_inclusive_like_the_model() -> None:
    cases = [Case("A", THRESHOLD, 0) for _ in range(MIN_GROUP_SIZE)]
    (a,) = dimension_report("d", "D", cases, THRESHOLD).groups
    assert a.selection_rate == 1.0  # a score at the threshold counts as flagged


def test_group_below_five_people_is_suppressed_with_no_numbers() -> None:
    cases = _cases("Big", 5, 15, leavers_flagged=5) + _cases("Tiny", 4, 0, leavers_flagged=4)
    rep = dimension_report("d", "D", cases, THRESHOLD)
    tiny = next(g for g in rep.groups if g.label == "Tiny")
    assert tiny.suppressed and tiny.n is None and tiny.rows is None and tiny.leavers is None
    assert tiny.selection_rate is None and tiny.recall is None
    # The hidden group must not leak into the gap: one shown group leaves no gap.
    assert rep.selection_gap is None and rep.recall_gap is None and not rep.review_needed


def test_group_of_exactly_five_is_shown() -> None:
    (g,) = dimension_report("d", "D", _cases("Five", 2, 3), THRESHOLD).groups
    assert not g.suppressed and g.n == 5


def test_recall_is_left_out_with_fewer_than_five_real_leavers() -> None:
    (g,) = dimension_report("d", "D", _cases("A", 10, 10, leavers_flagged=4), THRESHOLD).groups
    assert g.leavers == 4 and g.recall is None and g.selection_rate == 0.5


def test_gap_above_the_limit_asks_for_review_and_only_warns() -> None:
    cases = _cases("High", 10, 10) + _cases("Low", 2, 18)  # 0.50 against 0.10
    rep = dimension_report("d", "D", cases, THRESHOLD)
    assert rep.selection_gap == pytest.approx(0.40)
    assert rep.review_needed
    # Numbers and a flag only: no decision, no action.
    assert not hasattr(rep, "action") and not hasattr(rep, "decision")


def test_gap_at_the_limit_does_not_warn() -> None:
    cases = _cases("High", 6, 14) + _cases("Low", 2, 18)  # 0.30 against 0.10
    rep = dimension_report("d", "D", cases, THRESHOLD, max_gap=MAX_GAP)
    assert rep.selection_gap == pytest.approx(MAX_GAP)
    assert not rep.review_needed  # strictly greater than the limit is needed


def test_recall_gap_alone_can_raise_the_warning() -> None:
    a = [Case("A", 0.9, 1) for _ in range(10)]  # recall 1.0
    b = [Case("B", 0.9, 1) for _ in range(5)] + [Case("B", 0.1, 1) for _ in range(5)]  # 0.5
    rep = dimension_report("d", "D", a + b, THRESHOLD, max_gap=0.6)
    assert rep.recall_gap == pytest.approx(0.5) and not rep.review_needed
    assert dimension_report("d", "D", a + b, THRESHOLD, max_gap=0.4).review_needed


def test_order_is_respected_and_the_rest_is_alphabetical() -> None:
    cases = [Case(g, 0.1, 0) for g in ("c", "b", "a", "z") for _ in range(5)]
    rep = dimension_report("d", "D", cases, THRESHOLD, order=["z", "missing"])
    assert [g.label for g in rep.groups] == ["z", "a", "b", "c"]


def test_whole_report_warns_when_any_dimension_does() -> None:
    quiet = _cases("X", 5, 15) + _cases("Y", 5, 15)
    loud = _cases("P", 15, 5) + _cases("Q", 1, 19)
    rep = fairness_report([("a", "A", quiet, ()), ("b", "B", loud, ())], THRESHOLD)
    assert [d.review_needed for d in rep.dimensions] == [False, True]
    assert rep.review_needed and rep.min_group_size == MIN_GROUP_SIZE and rep.max_gap == MAX_GAP
    assert rep.rows == 40
    assert not fairness_report([("a", "A", quiet, ())], THRESHOLD).review_needed


def test_tenure_bands_cover_every_tenure() -> None:
    assert tenure_band(None) is None
    assert tenure_band(0) == "Under 1 year" and tenure_band(11.9) == "Under 1 year"
    assert tenure_band(12) == "1 to under 3 years" and tenure_band(35) == "1 to under 3 years"
    assert tenure_band(36) == "3 to under 5 years" and tenure_band(59) == "3 to under 5 years"
    assert tenure_band(60) == "5 years or more" and tenure_band(400) == "5 years or more"
    assert TENURE_BANDS[-1][1] is None


# --- Model detail API -----------------------------------------------------------------


@pytest.fixture
def trained(
    ctx: Ctx,
    fp: FakePorts,  # noqa: F811
) -> Iterator[tuple[TestClient, dict[str, Any]]]:
    admin = ctx.as_role("hr_admin")
    r = ctx.post(admin, f"{API}/models")
    assert r.status_code == 201, r.text
    yield admin, r.json()


def test_model_detail_has_a_fairness_block_on_department_and_tenure(
    trained: tuple[TestClient, dict[str, Any]],
) -> None:
    admin, run = trained
    body = admin.get(f"{API}/models/{run['id']}").json()
    f = body["fairness"]
    assert [d["key"] for d in f["dimensions"]] == ["department", "tenure_band"]
    assert f["threshold"] == body["threshold"] and f["min_group_size"] == 5
    assert f["rows"] > 100 and "automatically" in f["notice"]
    order = [b for b, _ in TENURE_BANDS]
    labels = [g["label"] for g in f["dimensions"][1]["groups"]]
    assert labels == sorted(labels, key=order.index)
    shown = [g for d in f["dimensions"] for g in d["groups"] if not g["suppressed"]]
    assert shown, "a 240-person company has groups of five or more"
    for g in shown:
        assert g["n"] >= 5 and 0.0 <= g["selection_rate"] <= 1.0
        assert g["recall"] is None or 0.0 <= g["recall"] <= 1.0
    assert f["review_needed"] == any(d["review_needed"] for d in f["dimensions"])


def test_tiny_department_is_hidden_in_the_api(trained: tuple[TestClient, dict[str, Any]]) -> None:
    admin, run = trained
    f = admin.get(f"{API}/models/{run['id']}").json()["fairness"]
    legal = next(g for g in f["dimensions"][0]["groups"] if g["label"] == "Legal")
    assert legal["suppressed"] is True
    assert legal["n"] is None and legal["selection_rate"] is None and legal["recall"] is None


def test_groups_are_never_protected_attributes(trained: tuple[TestClient, dict[str, Any]]) -> None:
    admin, run = trained
    f = admin.get(f"{API}/models/{run['id']}").json()["fairness"]
    labels = " ".join(d["label"].lower() for d in f["dimensions"]).split()
    for word in ("age", "gender", "nationality", "ethnicity", "religion", "health"):
        assert word not in labels


def test_list_and_train_do_not_carry_the_block(ctx: Ctx, fp: FakePorts) -> None:  # noqa: F811
    admin = ctx.as_role("hr_admin")
    run = ctx.post(admin, f"{API}/models").json()
    assert "fairness" not in run
    assert all("fairness" not in r for r in admin.get(f"{API}/models").json())


@pytest.mark.parametrize("role", ["employee", "manager", "hr_specialist"])
def test_fairness_is_for_model_managers_only(
    ctx: Ctx,
    fp: FakePorts,  # noqa: F811
    role: str,
) -> None:
    run = ctx.post(ctx.as_role("hr_admin"), f"{API}/models").json()
    before = len(_events(ctx, "access.denied"))
    assert ctx.as_role(role).get(f"{API}/models/{run['id']}").status_code == 403
    assert len(_events(ctx, "access.denied")) == before + 1


# --- Protected-group audit by age band (FR-ATTR-009) ----------------------------------


def test_the_audit_is_a_separate_block_and_does_not_change_the_main_warning() -> None:
    quiet = _cases("X", 5, 15) + _cases("Y", 5, 15)
    loud = _cases("Young", 15, 5) + _cases("Old", 1, 19)
    rep = fairness_report(
        [("department", "Department", quiet, ())],
        THRESHOLD,
        audit=[("age_band", "Age band", loud, ("Young", "Old"), 3)],
    )
    assert [d.key for d in rep.dimensions] == ["department"]
    assert [d.key for d in rep.audit] == ["age_band"]
    assert rep.audit[0].review_needed and rep.audit[0].left_out_people == 3
    assert [g.label for g in rep.audit[0].groups] == ["Young", "Old"]  # the given order
    assert not rep.review_needed  # the main check has its own, unchanged warning


def test_an_age_band_below_five_people_is_hidden_and_leaves_no_gap() -> None:
    cases = _cases("Under 30", 4, 0, leavers_flagged=4) + _cases("30 to 44", 5, 15)
    rep = fairness_report(
        [], THRESHOLD, audit=[("age_band", "Age band", cases, ("Under 30", "30 to 44"), 0)]
    )
    young, mid = rep.audit[0].groups
    assert young.suppressed and young.n is None and young.selection_rate is None
    assert young.recall is None and young.leavers is None
    assert not mid.suppressed and mid.n == 20
    assert rep.audit[0].selection_gap is None and not rep.audit[0].review_needed


def test_age_gap_of_more_than_twenty_points_warns_and_only_warns() -> None:
    cases = _cases("Under 30", 10, 10) + _cases("45 or older", 2, 18)  # 0.50 against 0.10
    (d,) = fairness_report([], THRESHOLD, audit=[("age_band", "Age band", cases, (), 0)]).audit
    assert d.selection_gap == pytest.approx(0.40) and d.review_needed
    assert MAX_GAP == 0.20
    assert not hasattr(d, "action") and not hasattr(d, "decision")


def _audit(admin: TestClient, run: dict[str, Any]) -> dict[str, Any]:
    r = admin.get(f"{API}/models/{run['id']}")
    assert r.status_code == 200, r.text
    return r.json()["fairness"]["age_audit"]


def test_model_detail_has_an_age_audit_by_band(
    trained: tuple[TestClient, dict[str, Any]],
) -> None:
    admin, run = trained
    audit = _audit(admin, run)
    (dim,) = audit["dimensions"]
    assert dim["key"] == "age_band"
    labels = [g["label"] for g in dim["groups"]]
    assert labels == sorted(labels, key=AGE_BANDS.index) and set(labels) <= set(AGE_BANDS)
    shown = [g for g in dim["groups"] if not g["suppressed"]]
    assert shown, "a 240-person company has age bands of five or more"
    for g in shown:
        assert g["n"] >= 5 and 0.0 <= g["selection_rate"] <= 1.0
    for g in dim["groups"]:
        if g["suppressed"]:
            assert g["n"] is None and g["selection_rate"] is None and g["recall"] is None
    assert audit["review_needed"] == dim["review_needed"]
    # The reason for reading age at all is written out, and gender is named as unavailable.
    assert "cannot be measured without knowing" in audit["notice"]
    assert "never uses age" in audit["notice"] and "20 points" in audit["notice"]
    assert any("Gender" in line for line in audit["unavailable"])


def test_main_dimensions_stay_non_protected_and_the_audit_is_the_only_age_use(
    trained: tuple[TestClient, dict[str, Any]],
) -> None:
    admin, run = trained
    f = admin.get(f"{API}/models/{run['id']}").json()["fairness"]
    assert [d["key"] for d in f["dimensions"]] == ["department", "tenure_band"]
    assert "age" not in {d["key"] for d in f["dimensions"]}
    assert f["age_audit"]["dimensions"][0]["key"] == "age_band"


def test_people_without_a_usable_birth_date_are_left_out_and_counted(
    ctx: Ctx,
    fp: FakePorts,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    admin = ctx.as_role("hr_admin")
    run = ctx.post(admin, f"{API}/models").json()
    monkeypatch.setattr(fp.employment_history, "age_bands", lambda *, as_of: {})
    (dim,) = _audit(admin, run)["dimensions"]
    assert dim["groups"] == [] and dim["selection_gap"] is None and not dim["review_needed"]
    assert dim["left_out_people"] >= 40  # everyone in the test split


def test_changing_the_age_bands_changes_only_the_audit(
    ctx: Ctx,
    fp: FakePorts,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Leavers are the people the model flags most. Calling them the young band makes the
    audited selection rates differ. Scores, coefficients and the main check do not move.
    (The warning over 20 points is covered by the pure tests: this model flags few people.)"""
    admin = ctx.as_role("hr_admin")
    run = ctx.post(admin, f"{API}/models").json()
    before = admin.get(f"{API}/models/{run['id']}").json()
    wf = fp.wf

    def skewed(*, as_of: date) -> dict[int, str]:
        return {
            pid: AGE_BANDS[0] if p.termination_date is not None else AGE_BANDS[2]
            for pid, p in wf.people.items()
        }

    monkeypatch.setattr(fp.employment_history, "age_bands", skewed)
    after = admin.get(f"{API}/models/{run['id']}").json()
    audit = after["fairness"]["age_audit"]
    gap = audit["dimensions"][0]["selection_gap"]
    rates = {g["label"]: g["selection_rate"] for g in audit["dimensions"][0]["groups"]}
    assert gap > 0.10 and set(rates) == {AGE_BANDS[0], AGE_BANDS[2]}, (rates, gap)
    assert audit["review_needed"] == (gap > MAX_GAP)
    # Scores, coefficients and the main check do not move when the audit input changes.
    for key in ("coefficients", "threshold", "metrics", "model_card"):
        assert after[key] == before[key], key
    assert after["fairness"]["dimensions"] == before["fairness"]["dimensions"]
    assert after["fairness"]["review_needed"] == before["fairness"]["review_needed"]


def test_the_model_never_reads_age_training_activation_and_scoring(
    ctx: Ctx,
    fp: FakePorts,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Age is not a model input: the whole model path works while the age port is broken,
    and the age port is read only by the audit view."""

    def forbidden(*, as_of: date) -> dict[int, str]:
        raise AssertionError("the model path must not read age")

    monkeypatch.setattr(fp.employment_history, "age_bands", forbidden)
    admin = ctx.as_role("hr_admin")
    run = ctx.post(admin, f"{API}/models").json()
    assert ctx.post(admin, f"{API}/models/{run['id']}/activate").status_code == 200
    assert admin.get(f"{API}/scores").status_code == 200
    assert admin.get(f"{API}/summary").status_code == 200
    assert fp.employment_history.calls["age_bands"] == 0
    feature_keys = {f["key"] for f in run["model_card"]["features"]}
    assert feature_keys and not {"age", "age_band", "birth_date"} & feature_keys
    assert all("age" not in f.split("_") for f in FEATURES)
    monkeypatch.undo()
    assert admin.get(f"{API}/models/{run['id']}").status_code == 200
    assert fp.employment_history.calls["age_bands"] == 1  # only the audit view reads it


def test_the_age_audit_is_audited_without_any_personal_value(
    trained: tuple[TestClient, dict[str, Any]], ctx: Ctx
) -> None:
    admin, run = trained
    before = len(_events(ctx, "attrition.fairness_audited"))
    _audit(admin, run)
    events = _events(ctx, "attrition.fairness_audited")[before:]
    assert len(events) == 1
    (event,) = events
    assert event.target == f"attrition:model:{run['id']}"
    assert event.details == {
        "model_run_id": run["id"],
        "attribute": "age_band",
        "purpose": "fairness_audit",
    }
    text = repr(event.details) + event.target
    assert not any(band in text for band in AGE_BANDS)


@pytest.mark.parametrize("role", ["employee", "manager", "hr_specialist", "auditor"])
def test_a_refused_role_never_reaches_the_age_port(
    ctx: Ctx,
    fp: FakePorts,  # noqa: F811
    role: str,
) -> None:
    run = ctx.post(ctx.as_role("hr_admin"), f"{API}/models").json()
    events = len(_events(ctx, "attrition.fairness_audited"))
    assert ctx.as_role(role).get(f"{API}/models/{run['id']}").status_code == 403
    assert fp.employment_history.calls["age_bands"] == 0
    assert len(_events(ctx, "attrition.fairness_audited")) == events


def test_analytics_code_never_names_a_birth_date() -> None:
    """Only the band crosses the port: no analytics source touches a birth date."""
    root = Path(__file__).resolve().parents[2] / "app" / "modules" / "analytics"
    offenders = [
        str(p.relative_to(root))
        for p in root.rglob("*.py")
        if re.search(r"birth_?date|date_of_birth|\.dob\b", p.read_text(encoding="utf-8"))
        and p.name != "domain.py"  # the protected-name list itself
    ]
    assert offenders == []
