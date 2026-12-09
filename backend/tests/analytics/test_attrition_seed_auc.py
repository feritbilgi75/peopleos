"""The model the seed trains on its own ``--history`` data must pass the activation rule.

``seed --history`` adds 24 months of synthetic leavers. The seed trains one model on them
and activates it only when the test AUC reaches the floor (``check_activation``). This test
runs that same path on the 240-person seed and checks the stored run. The floor is read
from ``ml.AUC_FLOOR``; it is not copied here, so lowering it would not hide a weak model:
the test also pins the floor at 0.60.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.db import build_engine, build_session_factory
from app.models_registry import metadata
from app.modules.analytics.attrition.ml import AUC_FLOOR, check_activation
from app.modules.analytics.attrition.repository import ACTIVE
from app.modules.analytics.models import PaModelRun
from app.seed import seed_database


@pytest.fixture
def factory() -> Iterator[sessionmaker[Session]]:
    engine: Engine = build_engine("sqlite+pysqlite:///:memory:")
    metadata.create_all(engine)
    yield build_session_factory(engine)
    engine.dispose()


def test_activation_floor_is_still_0_60() -> None:
    assert AUC_FLOOR == 0.60


def test_seeded_history_model_passes_the_activation_threshold(
    factory: sessionmaker[Session],
) -> None:
    seed_database(factory, employees=240, history=True)
    with factory() as db:
        runs = list(db.execute(select(PaModelRun)).scalars())
    assert len(runs) == 1, "the seed trains exactly one model"
    run = runs[0]
    auc = run.metrics.get("auc")
    assert isinstance(auc, float)
    assert auc >= AUC_FLOOR, f"test AUC {auc} is below the activation floor {AUC_FLOOR}"
    check_activation(auc)  # the domain rule itself: must not raise
    assert run.status == ACTIVE, "a run that passes the floor is activated by the seed"
    assert run.data_label == "synthetic"
    assert run.n_test > 0 and run.metrics["positives"] >= 1  # AUC is on real held-out leavers
    print(f"seed --history test AUC = {auc}")  # visible with -s
