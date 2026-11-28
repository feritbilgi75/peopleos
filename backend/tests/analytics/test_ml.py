"""Pure logistic regression for attrition (MODULE3_PLAN.md section 3.3): formulas and rules.

All data here is synthetic and planted by the test. The numbers say nothing about real
people. No database and no HTTP.
"""

from __future__ import annotations

import ast
import math
import random
import time
from pathlib import Path

import pytest

from app.modules.analytics.attrition import ml
from app.modules.analytics.attrition.features import FEATURES
from app.modules.analytics.attrition.ml import (
    AUC_FLOOR,
    ActivationRefused,
    NotEnoughLeavers,
    Standardiser,
    best_f1_threshold,
    calibration,
    check_activation,
    confusion,
    contributions,
    fit_model,
    logit,
    predict,
    roc_auc,
    sigmoid,
    split_groups,
    stratified_sample,
    top_factors,
    train_logistic,
)
from tests.analytics.test_attrition_data import PLANTED_SIGNS, clear_workforce, training_rows

PLANTED = (1.5, -1.0, 0.0, 0.8)  # true weights of the toy data
PLANTED_INTERCEPT = -2.2


def planted_data(
    n_people: int = 1500, rows_per_person: int = 3, seed: int = 7
) -> tuple[list[list[float | None]], list[int], list[int]]:
    """Rows from a known logistic rule. Several rows per person, like snapshots."""
    rng = random.Random(seed)
    rows: list[list[float | None]] = []
    labels: list[int] = []
    groups: list[int] = []
    for person in range(n_people):
        base = [rng.gauss(0, 1) for _ in PLANTED]
        for _ in range(rows_per_person):
            x = [b + rng.gauss(0, 0.3) for b in base]
            z = PLANTED_INTERCEPT + sum(w * v for w, v in zip(PLANTED, x, strict=True))
            rows.append([10 + 3 * x[0], x[1], 100 * x[2], x[3]])  # different scales
            labels.append(int(rng.random() < sigmoid(z)))
            groups.append(person)
    return rows, labels, groups


NAMES = ("a", "b", "c", "d")


# --- Building blocks ----------------------------------------------------------------------


def test_sigmoid_is_stable_for_large_inputs() -> None:
    assert sigmoid(0) == 0.5
    assert sigmoid(1000) == 1.0
    assert sigmoid(-1000) == 0.0  # no OverflowError
    assert sigmoid(-745.2) >= 0.0
    assert sigmoid(3) + sigmoid(-3) == pytest.approx(1.0)
    assert logit(sigmoid(1.7)) == pytest.approx(1.7)


def test_standardiser_uses_training_statistics_only() -> None:
    rows, labels, groups = planted_data()
    test = split_groups(groups)
    first_test = next(i for i, g in enumerate(groups) if g in test)
    rows[first_test][0] = 1e9  # an outlier in a test-set person must not move the means
    model = fit_model(NAMES, rows, labels, groups)
    train_rows = [rows[i] for i, g in enumerate(groups) if g not in test]
    expected = Standardiser.fit(train_rows)
    assert model.means == expected.means and model.stds == expected.stds
    assert model.means[0] < 100  # the outlier stayed out


def test_standardiser_imputes_missing_with_training_mean() -> None:
    s = Standardiser.fit([[1.0, None], [3.0, 4.0], [5.0, 8.0]])
    assert s.means == (3.0, 6.0)
    assert s.transform([None, None]) == [0.0, 0.0]
    assert Standardiser.fit([[2.0], [2.0]]).stds == (1.0,)  # constant column


def test_split_keeps_each_employee_in_one_set() -> None:
    _rows, _labels, groups = planted_data(n_people=400)
    test = split_groups(groups)
    assert len(test) == 100  # 25 % of 400 people
    train = {g for g in groups if g not in test}
    assert not train & test and train | test == set(groups)
    assert split_groups(groups) == test  # same seed, same split
    assert split_groups(groups, seed=1) != test


def test_stratified_sample_keeps_share_and_cap() -> None:
    labels = [1] * 100 + [0] * 900
    keep = stratified_sample(labels, 200)
    assert len(keep) == 200 and sum(labels[i] for i in keep) == 20
    assert keep == stratified_sample(labels, 200)
    assert stratified_sample(labels, 5000) == list(range(1000))


def test_gradient_descent_is_deterministic_with_seed() -> None:
    rows, labels, groups = planted_data()
    a = fit_model(NAMES, rows, labels, groups)
    b = fit_model(NAMES, rows, labels, groups)
    assert a.coefficients == b.coefficients
    assert a.intercept == b.intercept and a.threshold == b.threshold
    assert a.metrics == b.metrics


def test_gradient_descent_fits_separable_toy_data() -> None:
    x = [[-2.0], [-1.5], [-1.0], [-0.5], [0.5], [1.0], [1.5], [2.0]]
    y = [0, 0, 0, 0, 1, 1, 1, 1]
    fit = train_logistic(x, y, l2=0.0, learning_rate=1.0, max_epochs=500)
    assert fit.weights[0] > 2
    scores = [predict(fit, r) for r in x]
    c = confusion(scores, y, best_f1_threshold(scores, y))
    assert c.accuracy == 1.0
    assert roc_auc(scores, y) == 1.0


def test_l2_penalty_shrinks_weights() -> None:
    rows, labels, _groups = planted_data(n_people=300)
    std = Standardiser.fit(rows)
    x = [std.transform(r) for r in rows]
    loose = train_logistic(x, labels, l2=0.0)
    tight = train_logistic(x, labels, l2=1.0)
    assert sum(abs(w) for w in tight.weights) < sum(abs(w) for w in loose.weights)


def test_balanced_training_is_shifted_back_to_the_base_rate() -> None:
    rows, labels, _groups = planted_data()
    std = Standardiser.fit(rows)
    x = [std.transform(r) for r in rows]
    fit = train_logistic(x, labels)
    mean_p = sum(predict(fit, r) for r in x) / len(x)
    base = sum(labels) / len(labels)
    assert base < 0.3  # imbalanced on purpose
    assert mean_p == pytest.approx(base, abs=0.05)


def test_training_needs_both_classes() -> None:
    with pytest.raises(ValueError, match="both classes"):
        train_logistic([[1.0], [2.0]], [0, 0])


# --- Metrics ------------------------------------------------------------------------------


def test_auc_matches_hand_computed_value_with_ties() -> None:
    # Positives 0.35, 0.8, 0.4; negatives 0.1, 0.4.
    # Pairs won: 0.35 -> 1, 0.8 -> 2, 0.4 -> 1 + 0.5 (tie). 4.5 of 6 pairs.
    assert roc_auc([0.1, 0.4, 0.35, 0.8, 0.4], [0, 0, 1, 1, 1]) == pytest.approx(0.75)
    assert roc_auc([0.5, 0.5], [0, 1]) == 0.5
    assert roc_auc([0.1, 0.2], [1, 1]) is None


def test_precision_recall_at_threshold() -> None:
    scores = [0.9, 0.8, 0.6, 0.4, 0.3, 0.2]
    labels = [1, 0, 1, 1, 0, 0]
    c = confusion(scores, labels, 0.5)  # predicted leavers: 0.9, 0.8, 0.6
    assert (c.tp, c.fp, c.tn, c.fn) == (2, 1, 2, 1)
    assert c.precision == pytest.approx(2 / 3)
    assert c.recall == pytest.approx(2 / 3)
    assert c.accuracy == pytest.approx(4 / 6)
    assert c.f1 == pytest.approx(2 / 3)


def test_best_f1_threshold_on_hand_example() -> None:
    scores = [0.9, 0.8, 0.6, 0.4, 0.3, 0.2]
    labels = [1, 0, 1, 1, 0, 0]
    # Cut 0.4 flags four people with 3 leavers: F1 = 6 / 7, the best cut.
    assert best_f1_threshold(scores, labels) == 0.4


def test_calibration_bins_are_equal_count() -> None:
    bins = calibration([0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0], [0] * 5 + [1] * 5, 5)
    assert [b["n"] for b in bins] == [2, 2, 2, 2, 2]
    assert bins[0]["mean_predicted"] == pytest.approx(0.15)
    assert bins[-1]["observed_rate"] == 1.0


# --- Whole model --------------------------------------------------------------------------


def test_planted_data_gives_auc_above_0_6_and_right_signs() -> None:
    rows, labels, groups = planted_data()
    model = fit_model(NAMES, rows, labels, groups)
    assert model.auc is not None and model.auc > 0.6
    a, b, c, d = model.coefficients
    assert a > 0 and b < 0 and d > 0
    assert abs(c) < min(abs(a), abs(b), abs(d))  # the unused feature stays small
    m = model.metrics
    assert set(m) >= {"accuracy", "precision", "recall", "f1", "auc", "base_rate", "calibration"}
    assert m["rows"] == model.n_test and model.n_train + model.n_test == len(rows)
    test_people = split_groups(groups)
    assert model.n_test == sum(1 for g in groups if g in test_people)  # split by person


def test_model_recovers_signs_of_planted_coefficients() -> None:
    """The simulated company plants an exit rule; the model finds its direction."""
    rows = training_rows(clear_workforce(4))
    model = fit_model(
        FEATURES,
        [r.values for r in rows],
        [r.label or 0 for r in rows],
        [r.employee_id for r in rows],
    )
    for name, coef in zip(FEATURES, model.coefficients, strict=True):
        sign = PLANTED_SIGNS[name]
        if sign is not None:
            assert math.copysign(1, coef) == sign, (name, coef)
    assert model.auc is not None and model.auc > 0.6


def test_contributions_sum_to_logit_minus_intercept() -> None:
    rows, labels, groups = planted_data()
    model = fit_model(NAMES, rows, labels, groups)
    for row in rows[:20]:
        z = model.standardise(row)
        parts = contributions(model.coefficients, z)
        assert sum(parts) == pytest.approx(logit(model.probability(row)) - model.intercept)


def test_top_factors_rank_by_absolute_contribution() -> None:
    top = top_factors(["a", "b", "c", "d"], [0.1, -0.9, 0.5, 0.0])
    assert top == [("b", -0.9), ("c", 0.5), ("a", 0.1)]


def test_activation_refused_below_auc_floor() -> None:
    assert AUC_FLOOR == 0.60
    check_activation(0.60)
    check_activation(0.81)
    for weak in (0.59, 0.5, None):
        with pytest.raises(ActivationRefused):
            check_activation(weak)


def test_shuffled_labels_give_a_model_that_cannot_be_activated() -> None:
    rows, labels, groups = planted_data()
    random.Random(1).shuffle(labels)
    model = fit_model(NAMES, rows, labels, groups)
    assert model.auc is not None and model.auc < AUC_FLOOR
    with pytest.raises(ActivationRefused):
        check_activation(model.auc)


def test_fewer_than_50_positives_cannot_train() -> None:
    rows, labels, groups = planted_data(n_people=40)
    assert sum(labels) < 50
    with pytest.raises(NotEnoughLeavers):
        fit_model(NAMES, rows, labels, groups)


def test_training_time_on_5000_employees() -> None:
    """Time budget of section 9: under 20 s on about 5,000 people (5 snapshots each)."""
    wf = clear_workforce(20)
    rows = training_rows(wf)
    assert len(rows) > 20000
    start = time.perf_counter()
    model = fit_model(
        FEATURES,
        [r.values for r in rows],
        [r.label or 0 for r in rows],
        [r.employee_id for r in rows],
    )
    elapsed = time.perf_counter() - start
    assert elapsed < 20, f"training took {elapsed:.1f} s"
    assert model.n_train == ml.MAX_TRAIN_ROWS and model.metrics["sampled"] is True


def test_analytics_code_uses_no_compiled_ml_packages() -> None:
    """Windows Application Control may block numpy or scikit-learn (section 9)."""
    root = Path(ml.__file__).resolve().parents[1]
    banned = ("numpy", "scipy", "sklearn", "pandas")
    for path in root.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            assert not any(n.split(".")[0] in banned for n in names), path
