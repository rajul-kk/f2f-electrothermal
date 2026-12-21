import importlib.util
import sys
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("opentsense")
HERE = Path(__file__).parent
sys.path.insert(0, str(HERE))


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


am = _load("am", HERE / "array_map.py")
ev = _load("ev", HERE / "evaluate.py")
gc = _load("gc", HERE.parent / "rq6" / "gradient_check.py")


def test_slots_tile_both_dies_once():
    assert sorted(am.TILES.ravel().tolist()) == list(range(2 * am.N * am.N))
    assert am.slot_tiles(am.C + 1)[0] == am.K * am.N + am.K  # second row, second core: first tile


def test_core_map_keeps_power_and_scales():
    v = np.arange(256.0)
    c = am.core_map(v, 2.0)
    assert c.shape == (16,) and c.sum() == 2 * v.sum()
    assert c[0] == v.reshape(16, 16)[:4, :4].sum() * 2


def test_swap_gain_matches_first_order_prediction():
    rng = np.random.default_rng(0)
    cores = {j: (rng.random(16), rng.random(16)) for j in "abcd"}
    order = list("abcd") + ["d"] * (am.SLOTS - 4)
    z, L, c_T, s0 = rng.random(512), rng.random(512), rng.random(512), 3.0
    i, j, gain = am.swap_gains(z, L, c_T, s0, order, cores)
    k = int(np.flatnonzero((i == 0) & (j == 20))[0])
    new = list(order)
    new[0], new[20] = new[20], new[0]
    (d0, a0), (d1, a1) = am.assemble(order, cores), am.assemble(new, cores)
    assert gain[k] == pytest.approx(-gc.predict(z, L, c_T, s0, d1 - d0, a1 - a0))


def _stack_doc(guided, best, checker, n=118, failed=0, checker_ok=True):
    greedy = [{"s_last": guided, "certified": True}] * (4 - failed) + [{"s_last": None, "certified": False}] * failed
    return {"greedy": greedy, "random": {"n": n, "max": best}, "rules": {"checkerboard": checker},
            "rule_rows": {"checkerboard": {"certified": checker_ok}}}


def test_gate_cell_needs_both_gains_and_valid_counts():
    assert ev.cell(_stack_doc(37.7, 36.2, 34.4))["pass"] is True
    assert ev.cell(_stack_doc(36.5, 36.2, 34.4))["pass"] is False  # +0.8% over the best random
    assert ev.cell(_stack_doc(37.7, 36.2, 36.0))["pass"] is False  # +4.7% over the checkerboard
    assert ev.cell(_stack_doc(37.7, 36.2, 34.4, failed=3))["valid"] is False
    assert ev.cell(_stack_doc(37.7, 36.2, 34.4, n=99))["valid"] is False
    assert ev.cell(_stack_doc(37.7, 36.2, 34.4, failed=2))["valid"] is True
    assert ev.cell(_stack_doc(37.7, 36.2, 34.4, checker_ok=False))["valid"] is False
