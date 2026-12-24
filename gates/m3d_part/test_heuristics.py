import importlib.util
from pathlib import Path

import numpy as np

spec = importlib.util.spec_from_file_location("heuristics", Path(__file__).with_name("heuristics.py"))
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


def test_sink_order_puts_the_hot_upper_tile_over_the_cooler_one_first():
    r_diag = np.array([1.0, 1.0, 3.0, 2.0])  # bottom tiles 0-1, upper 2-3
    dyn = np.array([0.1, 0.1, 0.5, 0.5])
    order = h.sink_order(r_diag, dyn, np.zeros(4))
    assert list(order) == [0, 1]
