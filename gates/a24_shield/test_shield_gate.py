"""Unit tests for #4 G-superharmonic LP conformal shield gate."""
import numpy as np

from gates.a24_shield.shield_gate import conformal_quantile, solve_g_superharmonic_lp


def test_g_superharmonic_lp_dominates_heteroscedastic_bound():
    G = np.array([[4.0, -1.0, 0.0], [-1.0, 4.0, -1.0], [0.0, -1.0, 4.0]])
    R = np.linalg.inv(G)
    b = np.array([0.4, 1.5, 0.4])
    dT = solve_g_superharmonic_lp(R, b)
    assert np.all(dT >= b - 1e-9)
    assert np.all(G @ dT >= -1e-9)
    # Tighter than uniform max(b) = 1.5 on outer tiles
    assert float(np.mean(dT)) < float(np.max(b))


def test_conformal_quantile_finite_sample():
    q = conformal_quantile(np.arange(1.0, 11.0), alpha=0.10)
    assert q == 10.0
