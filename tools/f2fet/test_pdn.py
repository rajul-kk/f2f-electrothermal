import numpy as np
from opentsense.thermal import electrothermal as et
from opentsense.thermal import runaway as rw

from f2fet import pdn

A_PER_K, R_KW, DYN, T_AMB = 0.04, 50.0, 0.05, 300.0
TEMPS = (25.0, 50.0, 75.0, 100.0, 125.0)


def _case(A, kappa=0.0):
    leak = np.exp(A_PER_K * np.array(TEMPS))[None, :].repeat(2, 0)
    R = np.diag([R_KW, R_KW])
    return lambda s: pdn.Coupled(R, A, np.full(2, DYN), et.LeakModel(TEMPS, leak, np.arange(2), 2, s), T_AMB, kappa)


def test_transfer_on_a_chain():
    # source 0 -- 2 ohm -- node 1 (tile 0) -- 3 ohm -- node 2 (tile 1)
    A, per_tile = pdn.transfer(3, (np.array([0, 1]), np.array([1, 2]), np.array([0.5, 1 / 3])), {0: 0.7},
                               np.array([1, 2]), np.array([0, 1]), np.array([1e-3, 2e-3]), 2)
    assert np.allclose(A, [[2.0, 2.0], [2.0, 5.0]])
    assert np.allclose(per_tile, [1e-3, 2e-3])


def test_no_grid_reproduces_the_one_tile_margin():
    exact = rw.critical_scale_1tile(R_KW, DYN, 1.0, A_PER_K, T_AMB)
    lo, top, s_hi = pdn.critical_scale(_case(np.zeros((2, 2))), lo=exact / 2, hi=exact * 2, rtol=1e-3)
    assert lo <= exact <= top <= lo * (1 + 1.001e-3) <= s_hi


def test_grid_lowers_the_margin_and_dibl_raises_it_back():
    exact = rw.critical_scale_1tile(R_KW, DYN, 1.0, A_PER_K, T_AMB)
    grid = np.full((2, 2), 0.2)
    lo, _, _ = pdn.critical_scale(_case(grid), lo=exact / 4, hi=exact * 2, rtol=1e-3)
    lo_dibl, top_dibl, s_hi = pdn.critical_scale(_case(grid, 3.0), lo=exact / 4, hi=exact * 8, rtol=1e-3)
    assert lo < exact * (1 - 2e-3) and lo_dibl > lo * (1 + 2e-3) and top_dibl <= s_hi
