"""Module 3 attrition prediction: pure model training and scoring (standard library only).

Logistic regression, written by hand (MODULE3_PLAN.md section 3.3). No numpy, no
scikit-learn: Windows Application Control may block compiled packages (section 9).

Steps, all deterministic for a given seed:

1. Split by employee, not by row, so one person is never in train and test.
2. Missing values get the training mean. Features are standardised with training
   statistics only.
3. Full-batch gradient descent on weighted log loss plus an L2 penalty. Class weights
   balance leavers and stayers. The intercept is then shifted back to the training base
   rate, so probabilities stay on the real scale.
4. The decision threshold is the one with the best F1 on the training set.
5. Test metrics: accuracy, precision, recall, F1, ROC AUC (rank formula, ties count
   half), base rate and a calibration table.

The data is synthetic. These numbers say nothing about real people.
"""

from __future__ import annotations

import math
import operator
import random
from collections.abc import Hashable, Sequence
from dataclasses import dataclass

ALGORITHM = "logistic_regression_gd"
SEED = 411
TEST_SHARE = 0.25
L2 = 0.01
LEARNING_RATE = 0.1
MAX_EPOCHS = 300
TOLERANCE = 1e-6
MAX_TRAIN_ROWS = 8000  # time budget: a seeded stratified sample above this (section 9)
AUC_FLOOR = 0.60  # activation is refused below this test AUC
MIN_POSITIVES = 50  # fewer voluntary leavers than this: not enough to train
CALIBRATION_BINS = 5

Vector = list[float]


class ActivationRefused(Exception):
    """Domain rule: a model with test AUC below ``AUC_FLOOR`` may not become active."""


def sigmoid(z: float) -> float:
    """Logistic function that never overflows, also for very large ``|z|``."""
    if z >= 0:
        return 1.0 / (1.0 + math.exp(-z))
    e = math.exp(z)
    return e / (1.0 + e)


def logit(p: float) -> float:
    return math.log(p / (1.0 - p))


# --- Split and sample -----------------------------------------------------------------


def split_groups[G: Hashable](
    groups: Sequence[G], *, seed: int = SEED, test_share: float = TEST_SHARE
) -> frozenset[G]:
    """The groups (employees) that go to the test set. Each group lands in one set only."""
    unique = sorted(set(groups), key=repr)
    random.Random(seed).shuffle(unique)  # noqa: S311 - reproducible split, not security
    n_test = round(len(unique) * test_share)
    return frozenset(unique[:n_test])


def stratified_sample(labels: Sequence[int], cap: int, *, seed: int = SEED) -> list[int]:
    """Row indexes to keep. All rows when there are at most ``cap``; otherwise a seeded
    sample that keeps the share of positives."""
    n = len(labels)
    if n <= cap:
        return list(range(n))
    rng = random.Random(seed)  # noqa: S311 - reproducible sample, not security
    pos = [i for i, y in enumerate(labels) if y == 1]
    neg = [i for i, y in enumerate(labels) if y != 1]
    n_pos = max(1, round(cap * len(pos) / n)) if pos else 0
    keep = rng.sample(pos, min(n_pos, len(pos))) + rng.sample(neg, min(cap - n_pos, len(neg)))
    return sorted(keep)


# --- Standardisation ------------------------------------------------------------------


@dataclass(frozen=True)
class Standardiser:
    means: tuple[float, ...]
    stds: tuple[float, ...]

    @classmethod
    def fit(cls, rows: Sequence[Sequence[float | None]]) -> Standardiser:
        """Mean and population standard deviation per column. ``None`` values are left
        out. A constant column gets standard deviation 1, so it maps to zero."""
        width = len(rows[0])
        means: list[float] = []
        stds: list[float] = []
        for j in range(width):
            col = [float(v) for r in rows if (v := r[j]) is not None]
            mean = math.fsum(col) / len(col) if col else 0.0
            var = math.fsum((v - mean) ** 2 for v in col) / len(col) if col else 0.0
            means.append(mean)
            stds.append(math.sqrt(var) if var > 1e-12 else 1.0)
        return cls(tuple(means), tuple(stds))

    def transform(self, row: Sequence[float | None]) -> Vector:
        """Missing values take the training mean, which standardises to zero."""
        return [
            0.0 if v is None else (float(v) - m) / s
            for v, m, s in zip(row, self.means, self.stds, strict=True)
        ]


# --- Training -------------------------------------------------------------------------


@dataclass(frozen=True)
class Fit:
    weights: tuple[float, ...]  # one per standardised feature
    intercept: float  # on the base-rate scale
    epochs: int
    loss: float


def _weighted_loss(
    p: Vector, y: Sequence[int], sw: Vector, total_w: float, w: Vector, l2: float
) -> float:
    eps = 1e-12
    data = math.fsum(
        s * -(math.log(pi + eps) if yi == 1 else math.log(1.0 - pi + eps))
        for pi, yi, s in zip(p, y, sw, strict=True)
    )
    return data / total_w + 0.5 * l2 * math.fsum(wj * wj for wj in w)


def train_logistic(
    x: Sequence[Sequence[float]],
    y: Sequence[int],
    *,
    l2: float = L2,
    learning_rate: float = LEARNING_RATE,
    max_epochs: int = MAX_EPOCHS,
    tolerance: float = TOLERANCE,
    balance: bool = True,
) -> Fit:
    """Full-batch gradient descent on log loss plus ``l2 / 2 * |w|^2``. Weights start at
    zero, so the result depends only on the data. The intercept is not penalised.

    With ``balance`` each class carries half of the total weight. The fitted intercept
    is then moved by ``log(n_pos / n_neg)``: the usual prior correction, so the output
    is a probability on the training base rate, not on a 50/50 scale.
    """
    n = len(y)
    n_pos = sum(1 for v in y if v == 1)
    n_neg = n - n_pos
    if n == 0 or n_pos == 0 or n_neg == 0:
        raise ValueError("training needs both classes")
    width = len(x[0])
    cols = [[float(r[j]) for r in x] for j in range(width)]  # column-major: faster loops
    if balance:
        w_pos, w_neg = n / (2 * n_pos), n / (2 * n_neg)
    else:
        w_pos = w_neg = 1.0
    sw = [w_pos if v == 1 else w_neg for v in y]
    yf = [float(v) for v in y]
    total_w = math.fsum(sw)

    w = [0.0] * width
    b = 0.0
    previous = math.inf
    loss = math.inf
    epochs = 0
    for epochs in range(1, max_epochs + 1):  # noqa: B007 - the last value is returned
        z = [b] * n
        for j in range(width):
            wj = w[j]
            if wj:
                z = [zi + wj * xi for zi, xi in zip(z, cols[j], strict=True)]
        p = [sigmoid(zi) for zi in z]
        loss = _weighted_loss(p, y, sw, total_w, w, l2)
        if abs(previous - loss) < tolerance:
            break
        previous = loss
        r = [s * (pi - yi) for pi, yi, s in zip(p, yf, sw, strict=True)]
        b -= learning_rate * math.fsum(r) / total_w
        for j in range(width):
            g = math.fsum(map(operator.mul, r, cols[j])) / total_w + l2 * w[j]
            w[j] -= learning_rate * g
    if balance:
        b += math.log(n_pos / n_neg)
    return Fit(tuple(w), b, epochs, loss)


def predict(fit: Fit, row: Sequence[float]) -> float:
    return sigmoid(fit.intercept + math.fsum(w * v for w, v in zip(fit.weights, row, strict=True)))


# --- Metrics --------------------------------------------------------------------------


def roc_auc(scores: Sequence[float], labels: Sequence[int]) -> float | None:
    """Mann-Whitney form: the chance that a random positive outscores a random negative.
    Ties count as half (average ranks). ``None`` when a class is missing."""
    n_pos = sum(1 for v in labels if v == 1)
    n_neg = len(labels) - n_pos
    if n_pos == 0 or n_neg == 0:
        return None
    order = sorted(range(len(scores)), key=lambda i: scores[i])
    ranks = [0.0] * len(scores)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and scores[order[j + 1]] == scores[order[i]]:
            j += 1
        avg = (i + j) / 2 + 1  # ranks start at 1
        for t in range(i, j + 1):
            ranks[order[t]] = avg
        i = j + 1
    rank_sum = math.fsum(ranks[i] for i, v in enumerate(labels) if v == 1)
    return (rank_sum - n_pos * (n_pos + 1) / 2) / (n_pos * n_neg)


@dataclass(frozen=True)
class Confusion:
    tp: int
    fp: int
    tn: int
    fn: int

    @property
    def accuracy(self) -> float:
        total = self.tp + self.fp + self.tn + self.fn
        return (self.tp + self.tn) / total if total else 0.0

    @property
    def precision(self) -> float:
        return self.tp / (self.tp + self.fp) if self.tp + self.fp else 0.0

    @property
    def recall(self) -> float:
        return self.tp / (self.tp + self.fn) if self.tp + self.fn else 0.0

    @property
    def f1(self) -> float:
        p, r = self.precision, self.recall
        return 2 * p * r / (p + r) if p + r else 0.0


def confusion(scores: Sequence[float], labels: Sequence[int], threshold: float) -> Confusion:
    """A score at or above ``threshold`` counts as a predicted leaver."""
    tp = fp = tn = fn = 0
    for s, y in zip(scores, labels, strict=True):
        if s >= threshold:
            if y == 1:
                tp += 1
            else:
                fp += 1
        elif y == 1:
            fn += 1
        else:
            tn += 1
    return Confusion(tp, fp, tn, fn)


def best_f1_threshold(scores: Sequence[float], labels: Sequence[int]) -> float:
    """The score cut with the highest F1. Ties go to the higher cut (fewer flags)."""
    n_pos = sum(1 for v in labels if v == 1)
    pairs = sorted(zip(scores, labels, strict=True), key=lambda t: -t[0])
    best, best_cut = -1.0, 1.0
    tp = fp = 0
    for i, (s, y) in enumerate(pairs):
        if y == 1:
            tp += 1
        else:
            fp += 1
        if i + 1 < len(pairs) and pairs[i + 1][0] == s:
            continue  # cut only between different scores
        f1 = 2 * tp / (2 * tp + fp + (n_pos - tp)) if tp else 0.0
        if f1 > best:
            best, best_cut = f1, s
    return best_cut


def calibration(
    scores: Sequence[float], labels: Sequence[int], bins: int = CALIBRATION_BINS
) -> list[dict[str, float | int]]:
    """Equal-count bins by predicted probability: mean prediction against the observed
    leaver share. Close values mean the probabilities can be read as rates."""
    pairs = sorted(zip(scores, labels, strict=True))
    out: list[dict[str, float | int]] = []
    n = len(pairs)
    for b in range(bins):
        part = pairs[b * n // bins : (b + 1) * n // bins]
        if not part:
            continue
        out.append(
            {
                "n": len(part),
                "mean_predicted": round(math.fsum(s for s, _ in part) / len(part), 4),
                "observed_rate": round(sum(y for _, y in part) / len(part), 4),
            }
        )
    return out


def evaluate(scores: Sequence[float], labels: Sequence[int], threshold: float) -> dict[str, object]:
    c = confusion(scores, labels, threshold)
    auc = roc_auc(scores, labels)
    n_pos = sum(1 for v in labels if v == 1)
    return {
        "accuracy": round(c.accuracy, 4),
        "precision": round(c.precision, 4),
        "recall": round(c.recall, 4),
        "f1": round(c.f1, 4),
        "auc": None if auc is None else round(auc, 4),
        "base_rate": round(n_pos / len(labels), 4) if labels else 0.0,
        "rows": len(labels),
        "positives": n_pos,
        "confusion": {"tp": c.tp, "fp": c.fp, "tn": c.tn, "fn": c.fn},
        "calibration": calibration(scores, labels),
    }


# --- Whole run ------------------------------------------------------------------------


@dataclass(frozen=True)
class TrainedModel:
    features: tuple[str, ...]
    means: tuple[float, ...]
    stds: tuple[float, ...]
    coefficients: tuple[float, ...]  # per 1 standard deviation
    intercept: float
    threshold: float
    metrics: dict[str, object]
    n_train: int
    n_test: int
    seed: int

    @property
    def auc(self) -> float | None:
        auc = self.metrics.get("auc")
        return float(auc) if isinstance(auc, int | float) else None

    def standardise(self, row: Sequence[float | None]) -> Vector:
        return Standardiser(self.means, self.stds).transform(row)

    def probability(self, row: Sequence[float | None]) -> float:
        return predict(Fit(self.coefficients, self.intercept, 0, 0.0), self.standardise(row))


class NotEnoughLeavers(Exception):
    pass


def fit_model(
    features: Sequence[str],
    rows: Sequence[Sequence[float | None]],
    labels: Sequence[int],
    groups: Sequence[Hashable],
    *,
    seed: int = SEED,
    max_train_rows: int = MAX_TRAIN_ROWS,
    min_positives: int = MIN_POSITIVES,
) -> TrainedModel:
    """Split by group, standardise, train, pick the threshold, score the test set."""
    if sum(1 for v in labels if v == 1) < min_positives:
        raise NotEnoughLeavers(f"fewer than {min_positives} voluntary leavers")
    test_groups = split_groups(groups, seed=seed)
    train_idx = [i for i, g in enumerate(groups) if g not in test_groups]
    test_idx = [i for i, g in enumerate(groups) if g in test_groups]
    keep = stratified_sample([labels[i] for i in train_idx], max_train_rows, seed=seed)
    train_idx = [train_idx[i] for i in keep]

    std = Standardiser.fit([rows[i] for i in train_idx])
    x_train = [std.transform(rows[i]) for i in train_idx]
    y_train = [labels[i] for i in train_idx]
    fit = train_logistic(x_train, y_train)
    threshold = best_f1_threshold([predict(fit, r) for r in x_train], y_train)

    y_test = [labels[i] for i in test_idx]
    test_scores = [predict(fit, std.transform(rows[i])) for i in test_idx]
    metrics = evaluate(test_scores, y_test, threshold)
    metrics["train_rows"] = len(train_idx)
    metrics["train_positives"] = sum(y_train)
    metrics["train_base_rate"] = round(sum(y_train) / len(y_train), 4)
    metrics["epochs"] = fit.epochs
    metrics["sampled"] = len(train_idx) < len(groups) - len(test_idx)
    return TrainedModel(
        features=tuple(features),
        means=std.means,
        stds=std.stds,
        coefficients=fit.weights,
        intercept=fit.intercept,
        threshold=threshold,
        metrics=metrics,
        n_train=len(train_idx),
        n_test=len(test_idx),
        seed=seed,
    )


def check_activation(auc: float | None) -> None:
    """Domain rule (section 3.3): refuse activation when test AUC is missing or below
    ``AUC_FLOOR``. A weak model must not reach HR screens."""
    if auc is None or auc < AUC_FLOOR:
        raise ActivationRefused(f"test AUC below {AUC_FLOOR:.2f}")


# --- Explanation ----------------------------------------------------------------------


def contributions(coefficients: Sequence[float], standardised: Sequence[float]) -> list[float]:
    """Per-feature push on the log-odds. They sum to ``logit(p) - intercept``."""
    return [c * v for c, v in zip(coefficients, standardised, strict=True)]


def top_factors(
    features: Sequence[str], values: Sequence[float], n: int = 3
) -> list[tuple[str, float]]:
    """The ``n`` features with the largest absolute contribution, largest first."""
    ranked = sorted(zip(features, values, strict=True), key=lambda t: (-abs(t[1]), t[0]))
    return ranked[:n]


def odds_ratios(coefficients: Sequence[float]) -> list[float]:
    """Change in the odds of leaving for one standard deviation more of each feature."""
    return [math.exp(c) for c in coefficients]
