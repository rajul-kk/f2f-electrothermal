import importlib.util
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("opentsense")
spec = importlib.util.spec_from_file_location("gc", Path(__file__).with_name("gradient_check.py"))
gc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gc)


def test_swap_exchanges_at_positions_and_keeps_each_column():
    dyn, an = np.arange(8.0), np.arange(8.0) * 10
    nd, na = gc.swap(dyn, an, np.array([1, 3]), 1.0)
    assert nd.tolist() == [0, 5, 2, 7, 4, 1, 6, 3]
    half, _ = gc.swap(dyn, an, np.array([0]), 0.5)
    assert half[0] == half[4] == 2.0 and half[:4].sum() + half[4:].sum() == dyn.sum()


def test_ranking_matches_prediction_of_each_single_swap():
    rng = np.random.default_rng(0)
    m = 6
    z, c_T, dyn, an = (rng.random(2 * m) for _ in range(4))
    per = [gc.predict(z, np.ones(2 * m), c_T, 2.0, *(a - b for a, b in zip(gc.swap(dyn, an, np.array([i]), 1.0), (dyn, an))))
           for i in range(m)]
    best = gc.rules(z, c_T, 2.0, dyn, an, np.zeros(2 * m), m, rng)["best"]
    assert best.tolist() == np.argsort(per, kind="stable").tolist()
